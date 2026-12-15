// The Inventory page: every inventory, and either all hosts across them (one row per host name)
// or one inventory with its groups and hosts. A host chosen in either shows, on the right, each
// inventory it is in with its groups and variables there.
//
// The address says what is shown: "#" for all hosts, "#i:<inventory>" for one, and "|<host>"
// after either for the chosen host.

// =============================================================================
// Imports
// =============================================================================

import { rowButton }                                         from "./actionrow.js";
import { drawBackdrops }                                     from "./backdrop.js";
import { dataTable }                                         from "./datatable.js";
import { element, setText, pageParts, linkTo, addFact, sayProblem, emptyState }      from "./dom.js";
import { listRow, markCurrent }                              from "./listrow.js";
import { drawTree, treeOf }                                  from "./tree.js";
import { drawHostTable, varsList }                           from "./hosttable.js";
import { openInventoryForm }                                 from "./inventoryform.js";
import { openHostsEditor }                                   from "./hostseditor.js";
import { editableSource, openHostForm }                     from "./hostform.js";
import { openGroupsEditor }                                  from "./groupseditor.js";
import { openEditor }                                        from "./editor.js";
import { backBar }                                           from "./forms.js";
import { drawNavbar }                                        from "./navbar.js";
import { chosenOrganization, inOrganization, readOrganizations } from "./orgs.js";
import { startPanels }                                       from "./panels.js";
import { reviewRemoval, removeMany, bulkOutcome }              from "./removal.js";
import { cloneMany }                                           from "./clone.js";
import { confirmAction }                                       from "./confirm.js";
import { fetchJson, send }                                   from "./session.js";
import { statusShape }                                       from "./shapes.js";
import { plural, dateText, timeNode }                        from "./format.js";
import { popup }                                             from "./popup.js";
import { freshness, STALE_DAYS }                             from "./homeview.js";


// =============================================================================
// Constants
// =============================================================================

const page = pageParts(["next-read", "count", "inventories", "new-inventory", "main-title", "main-sub", "sync", "edit-hosts", "edit-groups",
   "edit-inventory", "delete-inventory", "about", "facts", "status", "sources", "groups-part", "groups", "table", "inventory-form",
   "host-name", "host-detail", "read-output", "read-output-title", "read-output-state", "read-lines", "landing-views", "inventories-table"]);

const KINDS = { files: "Hosts and sources here", source: "From a project's file",
                filtered: "Filtered", combined: "Combined", several: "Several sources" };
// How an inventory's state is said, in the order the filter offers them; the mark is its shape.
const STATES = [["synced", "Read"], ["failed", "Could not be read"], ["syncing", "Reading…"], ["not synced", "Not read yet"]];
const STATE_MARKS = { synced: "ok", failed: "failed", syncing: "running", "not synced": null };
// The landing view's choice (Inventories or All hosts), kept in this browser.
const VIEW_STORAGE = "antsible-inventory-view";
const POLL_MS = 2500;
// How often a read being done now is asked for its new output.
const OUTPUT_MS = 1000;
// Up to this many hosts found are named after a read.
const FEW_HOSTS = 5;

let organization = "";
let listing      = null;
let allHosts     = null;
let shown        = null;
let poller       = null;
// The read whose output is shown: its run, the log version had, and its lines by group.
let followed     = { run: "", version: 0, order: [], groups: new Map() };
let outputTimer  = null;
// The organization's inventory reads, to show each inventory's next one.
let reads        = [];
// The landing view's table of inventories, kept so its filters and columns survive redraws.
let inventoryTable = null;
// The host whose form is open in the host panel ({ host, slug }), or null.
let editing        = null;


// =============================================================================
// Helpers
// =============================================================================

function address() {
  const [view, host = ""] = decodeURIComponent(location.hash.slice(1)).split("|");
  return { inventory: view.startsWith("i:") ? view.slice(2) : "", host };
}

function go(inventory, host = "") {
  const view = inventory ? `i:${inventory}` : "";
  history.replaceState(history.state, "", `#${encodeURIComponent(view)}${host ? `|${encodeURIComponent(host)}` : ""}`);
}

// The landing view: the saved choice; else the inventories table when there are several, since
// then the question is usually which inventory. A host in the address is the all-hosts view's.
function savedView() {
  try {
    const saved = localStorage.getItem(VIEW_STORAGE);
    return saved === "inventories" || saved === "all" ? saved : null;
  } catch {
    // No storage (private window): the default each time.
    return null;
  }
}

function landingView() {
  if (address().host) return "all";
  const saved = savedView();
  if (saved) return saved;
  return listing.inventories.length > 1 ? "inventories" : "all";
}

function keepView(view) {
  try {
    localStorage.setItem(VIEW_STORAGE, view);
  } catch {
    // Not kept; the choice holds for this visit only.
  }
}

const stateOf = (item) => (STATES.some(([key]) => key === item.state) ? item.state : "not synced");

// The next scheduled read of an inventory, from the schedules fetched with the page.
const nextReadOf = (slug) => reads.filter((item) => item.target === slug && !item.paused && item.next.length)
  .map((item) => item.next[0]).sort()[0] ?? null;

const when = (iso) => dateText(iso, "short");
const link = linkTo;

const inventoryLink = (slug) => {
  const found = listing.inventories.find((item) => item.slug === slug);
  return link(found?.name ?? slug, `#${encodeURIComponent(`i:${slug}`)}`);
};


// =============================================================================
// Drawing
// =============================================================================

function inventoryRow(item) {
  const fresh = item.state === "synced" ? freshness(item.at) : null;
  const state = item.state === "synced" ? `${plural(item.host_count, "host")}${fresh ? ` · ${fresh.text}` : ""}`
    : item.state === "failed" ? "Could not be read" : item.state === "syncing" ? "Reading…" : "Not read yet";
  const mark  = item.state === "synced" ? "ok" : item.state === "failed" ? "failed" : item.state === "syncing" ? "running" : null;
  return listRow({ href: `#${encodeURIComponent(`i:${item.slug}`)}`, data: { slug: item.slug }, name: item.name,
                   detail: state, mark: statusShape(mark), className: fresh?.stale ? "stale" : "",
                   title: fresh?.stale ? `${item.name}: read more than ${STALE_DAYS} days ago, so its hosts may have changed`
                                       : item.description || `${item.name}: ${KINDS[item.kind]}` });
}

// The inventories as a table: the landing view's first choice. Choosing a row opens the
// inventory as the side list does (the address changes; Back returns here).
function buildInventoryTable(rows) {
  const names = (list) => list.map((item) => item.name);
  return dataTable(page["inventories-table"], rows, {
    id: "inventories", search: "Find inventories", sort: "name", noun: "inventory", nouns: "inventories",
    rowKey: (item) => item.slug, pick: (item) => { location.hash = `#${encodeURIComponent(`i:${item.slug}`)}`; },
    columns: [
      { key: "name", label: "Name", fixed: true, value: (item) => item.name,
        render: (item) => linkTo(item.name, `#${encodeURIComponent(`i:${item.slug}`)}`, item.description || `Open ${item.name}`) },
      { key: "kind", label: "Kind", value: (item) => KINDS[item.kind] ?? item.kind, className: "small" },
      { key: "state", label: "State", value: (item) => STATES.find(([key]) => key === stateOf(item))[1],
        render: (item) => {
          const cell = element("span", "run-status");
          cell.append(statusShape(STATE_MARKS[stateOf(item)]), element("span", `small${stateOf(item) === "failed" ? " failed" : ""}`,
                                                                       STATES.find(([key]) => key === stateOf(item))[1]));
          if (stateOf(item) === "failed" && item.message) cell.title = item.message;
          return cell;
        } },
      { key: "hosts", label: "Hosts", number: true, value: (item) => item.host_count ?? 0,
        render: (item) => (item.host_count === undefined || item.host_count === null ? "—" : String(item.host_count)) },
      // Older than STALE_DAYS is tinted, as in the side list and the status line.
      { key: "read", label: "Last read", value: (item) => item.at ?? "", searched: false,
        render: (item) => {
          const node  = timeNode(item.at);
          const fresh = item.at && stateOf(item) === "synced" ? freshness(item.at) : null;
          if (fresh?.stale) {
            node.classList.add("stale-text");
            node.title = `${node.title}: more than ${STALE_DAYS} days ago, so its hosts may have changed`;
          }
          return node;
        } },
      { key: "sources", label: "Sources", number: true, value: (item) => item.sources.length },
      { key: "credentials", label: "Credentials", value: (item) => item.credentials, className: "small" },
      { key: "used", label: "Used by", value: (item) => names(item.templates), sortValue: (item) => item.templates.length, className: "small",
        render: (item) => {
          const list = names(item.templates);
          const cell = element("span", "", list.length > 3 ? `${list.slice(0, 3).join(", ")} and ${list.length - 3} more` : list.join(", "));
          cell.title = list.join(", ");
          return cell;
        } },
      { key: "next", label: "Next read", value: (item) => nextReadOf(item.slug) ?? "", searched: false,
        render: (item) => timeNode(nextReadOf(item.slug), { style: "day", never: "Not scheduled" }) },
    ],
    // The names of each inventory's sources, for those who want them beside the count.
    more: () => [{ key: "source-names", label: "Source names", value: (item) => names(item.sources), className: "small" }],
    moreLabel: "More columns",
    filters: [
      { key: "kind", label: "Kind", options: (found) => [...new Set(found.map((item) => item.kind))].map((kind) => [kind, KINDS[kind] ?? kind]),
        match: (item, value) => item.kind === value },
      { key: "state", label: "State", options: (found) => STATES.filter(([key]) => found.some((item) => stateOf(item) === key)),
        match: (item, value) => stateOf(item) === value },
    ],
    // For those who may: the same read the main area's button does, for this inventory.
    actions: (item) => {
      if (!item.can_sync) return [];
      const read = rowButton(stateOf(item) === "not synced" ? "Read hosts" : "Read again", `Read all of ${item.name}'s sources again now`);
      read.disabled = stateOf(item) === "syncing";
      read.addEventListener("click", () => sync("", item.slug).catch(() => {}));
      return [read];
    },
    // Several at once: read again, copy, delete. Each acts only on those the person may.
    select: {
      noun: "inventory", nouns: "inventories", label: (item) => item.name,
      actions: [
        { text: "Read again", title: "Read every source of the ticked inventories again now",
          allowed: (item) => item.can_sync && stateOf(item) !== "syncing", run: readInventories },
        { text: "Clone", title: "Copy the ticked inventories, with their hosts, groups and sources",
          allowed: (item) => item.can_edit, run: cloneInventories },
        { text: "Delete", title: "Delete the ticked inventories", danger: true,
          allowed: (item) => item.can_edit, run: deleteInventories },
      ],
    },
    empty: "No inventories yet. An inventory is the list of hosts a template runs on. Make one with New inventory.",
    howTo: "inventories/sources", noMatch: "No inventory matches these filters.",
  });
}

// The status line after a bulk action on the table.
function say(text) {
  page.status.className = "small";
  setText(page.status, text);
}

// The names of ticked inventories in a confirmation, up to twenty.
function nameList(rows) {
  const list = element("ul", "small removal-list");
  list.append(...rows.slice(0, 20).map((item) => element("li", "", item.name)));
  if (rows.length > 20) list.append(element("li", "muted", `and ${rows.length - 20} more`));
  return list;
}

async function readInventories(rows, skipped) {
  const detail = element("div");
  detail.append(nameList(rows), element("p", "small muted", "Every source of each is read again, which may take a while."));
  if (!await confirmAction(`Read ${plural(rows.length, "inventory", "inventories")} again?`, detail, "Read again", "Cancel", false)) return false;
  const refused = [];
  let done = 0;
  for (const item of rows) {
    const reply = await send("api/inventories/sync", { org: organization, inventory: item.slug });
    if (reply.ok) done += 1;
    else refused.push(`${item.name}: ${reply.body?.error ?? `the server said ${reply.status}`}`);
  }
  await refresh();
  say(bulkOutcome(`Reading ${plural(done, "inventory", "inventories")}.`, "inventory",
                  [[skipped, "already being read, or not yours to read"], [refused.length, `refused (${refused.join("; ")})`]]));
  return true;
}

async function cloneInventories(rows, skipped) {
  const result = await cloneMany(organization, { items: rows.map((item) => ({ name: item.name, file: item.file })),
                                                 noun: "inventory", nouns: "inventories" });
  if (!result.made.length && !result.refused) return false;
  const text = bulkOutcome(result.made.length ? `Copied ${plural(result.made.length, "inventory", "inventories")}.` : result.refused, "inventory",
                           [[skipped, "not yours to edit"]]);
  await refresh();
  // One copy is opened, as choosing an inventory does, so it can be edited.
  const made = result.made.length === 1 ? listing.inventories.find((item) => item.name === result.made[0].copy) : null;
  if (made) {
    go(made.slug);
    await drawMain();
  }
  say(text);
  return true;
}

async function deleteInventories(rows, skipped) {
  const result = await removeMany(organization, { items: rows.map((item) => ({ name: item.name, file: item.file })),
                                                  noun: "inventory", nouns: "inventories" });
  if (!result.deleted && !result.refused) return false;
  await refresh();
  say(bulkOutcome(result.deleted ? `Deleted ${plural(result.deleted, "inventory", "inventories")}.` : result.refused, "inventory",
                  [[skipped, "not yours to delete"]]));
  return result.deleted > 0;
}

function drawInventoryTable() {
  inventoryTable.draw(listing.inventories);
}

function drawList() {
  const count = listing.inventories.length;
  setText(page.count, `${count} inventor${count === 1 ? "y" : "ies"}`);
  page["new-inventory"].hidden = !listing.can_create;
  const all = listRow({ href: "#", data: { slug: "" }, name: "All hosts", detail: "Every inventory, one row per host",
                        mark: statusShape("ok"), title: "Every host in every inventory, one row per host name" });
  // Inventories by kind, as folders that fold.
  page.inventories.replaceChildren(all, ...drawTree(treeOf(listing.inventories, (item) => [KINDS[item.kind]]),
                                                     inventoryRow, { storage: "antsible-inventories-closed" }),
                                   ...(count ? [] : [emptyState("No inventories yet.", "inventories/sources")]));
  markCurrent(page.inventories, "slug", address().inventory);
}

function drawHost() {
  const { host } = address();
  // An open form is kept while the page redraws; choosing another host leaves it.
  if (editing?.host === host) return;
  editing = null;
  if (!host) {
    setText(page["host-name"], "Choose a host");
    page["host-detail"].replaceChildren(element("p", "small muted", "Choose a host in the table to see its groups and variables in each inventory."));
    return;
  }
  setText(page["host-name"], host);
  const entry = allHosts?.hosts.find((item) => item.name === host);
  if (!entry) {
    page["host-detail"].replaceChildren(element("p", "small muted", "This host is not in any inventory as last read."));
    return;
  }
  const parts = [element("p", "small")];
  parts[0].append(linkTo("Open its page", `host.html${inOrganization("", organization)}#${encodeURIComponent(host)}`,
                         "Its runs, latest results, gathered facts and inventories"));
  if (entry.in.length > 1) {
    parts.push(element("p", "note small", `In ${entry.in.length} inventories. Each gives it its own groups and variables.`));
  }
  for (const place of entry.in) {
    const block = element("section", "host-in");
    const head  = element("h3", "small");
    head.append(inventoryLink(place.slug));
    const top    = element("div", "host-in-head");
    const source = editableSource(place, listing.inventories);
    top.append(head);
    if (source) top.append(editHostButton(block, place, source, host));
    const groups = element("div", "chips");
    groups.append(...place.groups.map((name) => element("span", "chip", name)));
    const from = (place.sources ?? []).length && (listing.inventories.find((item) => item.slug === place.slug)?.sources ?? []).length > 1
      ? [element("p", "small muted", `From ${place.sources.join(", ")}.`)] : [];
    block.append(top, ...from, place.groups.length ? groups : element("p", "small muted", "In no group."), varsList(place.vars));
    parts.push(block);
  }
  page["host-detail"].replaceChildren(...parts);
}

function editHostButton(block, place, source, host) {
  const inventory = listing.inventories.find((item) => item.slug === place.slug);
  const edit = element("button", "button small-button host-edit", "Edit");
  edit.type  = "button";
  edit.title = `Change ${host}'s name, groups and variables in ${inventory.name}`;
  edit.addEventListener("click", () => editHost(block, inventory, source, host));
  return edit;
}

// The host's form in place of what its block shows for one inventory. Saving reads that source
// again at once, as the Groups editor does, so the panel shows the host as changed.
function editHost(block, inventory, source, host) {
  editing = { host, slug: inventory.slug };
  for (const other of page["host-detail"].querySelectorAll(".host-edit")) other.disabled = true;
  const form = element("div", "host-form");
  block.replaceChildren(element("h3", "small", `${host} in ${inventory.name}`), form);
  openHostForm(form, organization, inventory, source, host, async (saved, name) => {
    editing = null;
    if (saved) {
      go(address().inventory, name);
      if (inventory.can_sync) await send("api/inventories/sync", { org: organization, inventory: inventory.slug, source: source.name });
    }
    await refresh();
  }).catch((error) => {
    editing = null;
    sayProblem(page.status, { error: error.message }, "The host's files could not be read.");
    drawHost();
  });
}

function drawGroups(groups) {
  const names = Object.keys(groups).filter((name) => name !== "ungrouped");
  page["groups-part"].hidden = !names.length;
  page.groups.replaceChildren(...names.sort().map((name) => {
    const group = groups[name];
    const item  = element("details", "group-item");
    const head  = element("summary");
    head.append(element("span", "mono", name),
                element("span", "small muted", [group.hosts.length ? `${plural(group.hosts.length, "host")}` : "",
                                                 group.children.length ? `groups: ${group.children.join(", ")}` : ""].filter(Boolean).join(" · ")));
    item.append(head, varsList(group.vars));
    return item;
  }));
}

function rowsOf(hosts, inventoryName) {
  return hosts.map((host) => ({ name: host.name, inventories: [inventoryName], groups: host.groups, vars: host.vars,
                                sources: host.sources ?? [] }));
}

// Where one source reads from, as words and links.
function sourceWhere(source, inventory) {
  const config = `config.html${inOrganization("", organization)}`;
  if (source.kind === "files") return [link(`${source.files}${source.files.includes(".") ? "" : "/"}`, `${config}#${encodeURIComponent(inventory.file)}`)];
  if (source.kind === "rules") return [link(source.rules, `${config}#${encodeURIComponent(`${inventory.folder}/${source.rules}`)}`), " (rules)"];
  if (source.kind === "project") {
    return [`${source.path} from `, link(source.project, `projects.html${inOrganization("", organization)}#${encodeURIComponent(source.project)}`)];
  }
  return [inventoryLink(source.inventory), ...(source.limit ? [` matching ${source.limit}`] : [])];
}

// The hosts a read found, in words, named when there are few.
function foundText(hosts) {
  const names = hosts.map((item) => item.name);
  return `${plural(names.length, "host")} found${names.length && names.length <= FEW_HOSTS ? `: ${names.join(", ")}` : ""}.`;
}

// How a source's last read went, in words.
function sourceState(source) {
  if (source.state === "syncing") return "Reading…";
  if (source.state === "failed") return `Could not be read ${when(source.at)}: ${source.message}`;
  if (source.state === "synced" && source.kind === "rules") return `${plural(source.host_count, "host")} grouped or changed, read ${when(source.at)}`;
  if (source.state === "synced") return `${plural(source.host_count, "host")}, read ${when(source.at)}`;
  return "Not read yet";
}

// Each source with how its last read went and, for those who may, a button to read it alone.
function drawSources(inventory) {
  page.sources.hidden = false;
  const rows = inventory.sources.map((source) => {
    const row  = element("div", `source-row${source.state === "failed" ? " failed" : ""}`);
    const mark = statusShape(source.state === "synced" ? "ok" : source.state === "failed" ? "failed" : source.state === "syncing" ? "running" : null);
    const what = element("span", "source-what");
    what.append(element("strong", "", source.name), " · ", ...sourceWhere(source, inventory));
    const state = element("span", `small ${source.state === "failed" ? "failed" : "muted"}`, sourceState(source));
    const actions = element("span", "source-actions");
    if (source.run) {
      // The last read is a run of its own: what was read, what was found, Ansible's warnings.
      actions.append(Object.assign(linkTo("Output", `run.html${inOrganization("", organization)}#${encodeURIComponent(source.run)}`,
                                          `What the last read of ${source.name} said`), { className: "button" }));
    }
    if (inventory.can_edit && source.kind !== "inventory") {
      const change = element("button", "button", "Edit file");
      change.type = "button";
      change.title = source.kind === "project" ? `Change ${source.path} in ${source.project}` : `Change ${source.files}`;
      change.addEventListener("click", () => openForm("source", source).catch(() => {}));
      actions.append(change);
    }
    if (inventory.can_sync && inventory.sources.length > 1) {
      const read = element("button", "button", source.state === "not synced" ? "Read hosts" : "Read again");
      read.type = "button";
      read.title = `Read only ${source.name} now`;
      read.disabled = source.state === "syncing";
      read.addEventListener("click", () => sync(source.name).catch(() => {}));
      actions.append(read);
    }
    row.append(mark, what, state, actions);
    return row;
  });
  page.sources.replaceChildren(element("h3", "section-title", inventory.sources.length > 1 ? "Sources, merged in this order" : "Source"), ...rows);
}

async function drawMain() {
  closeForm();
  const { inventory, host } = address();
  drawList();
  clearTimeout(poller);
  if (!inventory) {
    shown = null;
    const view = landingView();
    for (const button of page["landing-views"].querySelectorAll("button")) button.setAttribute("aria-pressed", String(button.dataset.view === view));
    page["landing-views"].hidden = false;
    page["inventories-table"].hidden = view !== "inventories";
    page.table.hidden = view === "inventories";
    // The table of inventories has the room the host panel would take: no host is chosen there.
    document.body.classList.toggle("listing-inventories", view === "inventories");
    setText(page["main-title"], view === "inventories" ? "Inventories" : "All hosts");
    setText(page["main-sub"], "");
    for (const id of ["sync", "edit-hosts", "edit-groups", "edit-inventory", "delete-inventory", "next-read", "sources", "read-output"]) page[id].hidden = true;
    clearTimeout(outputTimer);
    page["groups-part"].hidden = true;
    page.facts.replaceChildren();
    if (view === "inventories") {
      setText(page.about, "Every inventory and when it was last read. Choose one to open its sources, groups and hosts.");
      setText(page.status, "");
      drawInventoryTable();
      if (listing.inventories.some((item) => item.state === "syncing")) poller = setTimeout(pollRead, POLL_MS);
      drawHost();
      return;
    }
    setText(page.about, "Hosts from every inventory, once per name. A host in several inventories says so when chosen.");
    const unread = listing.inventories.filter((item) => item.state !== "synced" && item.kind !== "combined" && item.kind !== "filtered");
    setText(page.status, unread.length ? `Not read yet: ${unread.map((item) => item.name).join(", ")}.` : "");
    const rows = allHosts.hosts.map((entry) => ({
      name: entry.name, inventories: entry.in.map((place) => place.name),
      groups: [...new Set(entry.in.flatMap((place) => place.groups))],
      vars: Object.assign({}, ...entry.in.map((place) => place.vars)),
    }));
    drawHostTable(page.table, rows, { several: true, chosen: host, pick: (name) => { go("", name); drawHost(); } });
    drawHost();
    return;
  }
  page["landing-views"].hidden = page["inventories-table"].hidden = true;
  // The landing views hide this table for the table of inventories; one inventory always shows its hosts.
  page.table.hidden = false;
  document.body.classList.remove("listing-inventories");
  shown = await fetchJson(inOrganization(`api/inventory?slug=${encodeURIComponent(inventory)}`, organization));
  setText(page["main-title"], shown.name);
  setText(page["main-sub"], KINDS[shown.kind]);
  page.sync.hidden = !shown.can_sync;
  page.sync.disabled = shown.sources.every((source) => source.state === "syncing");
  const unread = shown.sources.every((source) => source.state === "not synced");
  setText(page.sync, unread ? "Read hosts" : shown.sources.length > 1 ? "Read all again" : "Read again");
  page["edit-inventory"].hidden = page["delete-inventory"].hidden = page["edit-groups"].hidden = !shown.can_edit;
  page["edit-hosts"].hidden = !shown.can_edit || !shown.sources.some((source) => source.kind === "files" && source.files === "hosts");
  setText(page.about, shown.description);
  drawNextRead(shown);
  drawFacts(shown);
  setText(page.status, shown.state === "syncing" ? "Reading…"
    : shown.state === "failed" ? `Could not be read ${when(shown.at)}: ${shown.message}`
    : shown.state === "synced" ? `${foundText(shown.hosts)} Read ${when(shown.at)} (${freshness(shown.at)?.text.replace(/^read /, "") ?? ""}).`
      + (freshness(shown.at)?.stale ? ` That is more than ${STALE_DAYS} days; read it again to be sure of its hosts.` : "")
    : shown.sources.some((source) => source.state === "synced")
      ? `Not every source has been read yet: ${shown.sources.filter((source) => source.state !== "synced").map((source) => source.name).join(", ")}.`
    : "Not read yet. Read hosts reads them.");
  page.status.className = `small ${shown.state === "failed" ? "failed" : freshness(shown.at)?.stale ? "stale-text" : "muted"}`;
  drawSources(shown);
  followRead(shown).catch(() => {});
  drawGroups(shown.groups ?? {});
  drawHostTable(page.table, rowsOf(shown.hosts, shown.name), { chosen: host, sources: shown.sources.length > 1,
                                                               empty: shown.state === "syncing" ? "Reading its hosts…"
                                                                 : shown.state === "not synced" && !shown.hosts.length ? "Not read yet." : "No hosts yet.",
                                                               pick: (name) => { go(inventory, name); drawHost(); } });
  drawHost();
  if (shown.state === "syncing") poller = setTimeout(pollRead, POLL_MS);
}

// Ask again while a read goes on; never while a form is open, which a redraw would close.
function pollRead() {
  if (!formBox?.isOpen() && !editing) refresh().catch(() => {});
  else poller = setTimeout(pollRead, POLL_MS);
}

// The read to show the output of: one going on now, else the latest finished.
function readToShow(inventory) {
  const going = inventory.sources.find((source) => source.state === "syncing" && source.run);
  if (going) return { source: going, live: true };
  const done = inventory.sources.filter((source) => source.run && source.at).sort((a, b) => (a.at < b.at ? 1 : -1))[0];
  return done ? { source: done, live: false } : null;
}

function lineKind(text, kind) {
  if (/^\[WARNING\]|Failed to parse|Unable to parse/.test(text)) return "warn";
  return kind === "error" || /^Could not be read/.test(text) ? "failed" : "";
}

function drawOutput() {
  const lines = followed.order.flatMap((id) => followed.groups.get(id) ?? []);
  const atEnd = page["read-lines"].scrollTop + page["read-lines"].clientHeight >= page["read-lines"].scrollHeight - 8;
  page["read-lines"].replaceChildren(...lines.map(([text, kind]) => element("div", lineKind(text, kind), text)));
  // Kept at the end while it grows, unless scrolled up to read.
  if (atEnd) page["read-lines"].scrollTop = page["read-lines"].scrollHeight;
}

// Show a read's output below the hosts, asking again while it goes on.
async function followRead(inventory) {
  clearTimeout(outputTimer);
  const chosen = readToShow(inventory);
  page["read-output"].hidden = !chosen;
  if (!chosen) return;
  const { source, live } = chosen;
  if (followed.run !== source.run) followed = { run: source.run, version: 0, order: [], groups: new Map() };
  setText(page["read-output-title"], `Read output: ${source.name}`);
  setText(page["read-output-state"], live ? "· reading now" : `· ${dateText(source.at)}`);
  try {
    const found = await fetchJson(inOrganization(`api/runs/${encodeURIComponent(source.run)}/lines?order=playbook&since=${followed.version}`, organization));
    if (followed.run !== source.run) return;
    followed.version = found.version;
    followed.order   = found.order;
    for (const group of found.groups) followed.groups.set(group.id, group.lines);
    drawOutput();
  } catch {
    // A read's run may be gone (retention); the panel says nothing more.
  }
  if (live) outputTimer = setTimeout(() => followRead(inventory).catch(() => {}), OUTPUT_MS);
}

function drawFacts(item) {
  const facts = page.facts;
  facts.replaceChildren();
  const add = (term, ...value) => addFact(facts, term, ...value);
  const joined = (nodes) => nodes.flatMap((node, index) => (index ? [", ", node] : [node]));
  add("Folder", link(`${item.folder}/`, `config.html${inOrganization("", organization)}#${encodeURIComponent(item.file)}`));
  add("Runs use", item.cache_minutes === null || item.cache_minutes === undefined
    ? "The hosts as last read; read them again with Read again"
    : item.cache_minutes === 0 ? "The hosts read afresh before each run"
    : `The hosts as last read, read again first when older than ${plural(item.cache_minutes, "minute")}`);
  if (item.credentials.length) add("Credentials", ...joined(item.credentials.map((name) => link(name, `credentials.html${inOrganization("", organization)}#${encodeURIComponent(name)}`))));
  if (item.templates.length) {
    add("Used by", ...joined(item.templates.map((template) => link(template.name,
      `launch.html${inOrganization("", organization)}#${encodeURIComponent(template.project)}/${encodeURIComponent(template.slug)}`))));
  }
}


// =============================================================================
// Actions
// =============================================================================

// Read all the inventory's sources again, or just the one named.
// From the inventories table, ``slug`` names the inventory (none is open then).
async function sync(source = "", slug = shown?.slug) {
  page.sync.disabled = true;
  const reply = await send("api/inventories/sync", { org: organization, inventory: slug, ...(source ? { source } : {}) });
  if (!reply.ok) {
    // The refusal stays on the page; a refresh would draw the last read's state over it.
    sayProblem(page.status, reply.body, `The server said ${reply.status}.`);
    page.status.className = "small failed";
    page.sync.disabled = false;
    return;
  }
  await refresh();
}

// When the inventory is next read by a schedule, linked to it; or, for those who may add one,
// a button to the Schedules page with a read of it filled in.
function drawNextRead(inventory) {
  const mine = reads.filter((item) => item.target === inventory.slug && !item.paused && item.next.length)
    .sort((a, b) => a.next[0].localeCompare(b.next[0]));
  const schedules = `schedules.html${inOrganization("", organization)}`;
  page["next-read"].hidden = !mine.length && !inventory.can_edit;
  if (mine.length) {
    page["next-read"].replaceChildren("Next read ", linkTo(dateText(mine[0].next[0], "day"),
      `${schedules}#${encodeURIComponent(`/${mine[0].slug}`)}`, `Open the schedule ${mine[0].name}`), ` (${mine[0].words}).`);
    return;
  }
  const add = linkTo("Schedule reads", `${schedules}#${encodeURIComponent(`read:${inventory.slug}`)}`,
                     "Read this inventory again by itself, on a schedule");
  add.className = "button";
  page["next-read"].replaceChildren("Not read on a schedule. ", add);
}

// Forms open in a pop-up over the page, so the inventory or table stays in view beneath.
let formBox   = null;
let formTitle = null;
// Closed by the page itself (a redraw after saving), not by the person: nothing to refresh.
let quietClose = false;

function closeForm() {
  if (formBox?.isOpen()) {
    quietClose = true;
    formBox.close();
  }
  page["inventory-form"].replaceChildren();
}

function openBox(title) {
  setText(formTitle, title);
  page["inventory-form"].hidden = false;
  formBox.open();
}

// After a change is saved, nothing is read: runs keep using the hosts as last read (or read
// them first, past the cache timeout), and the page says how to read them with the change.
async function afterSaving() {
  await refresh();
  if (!shown) return;
  setText(page.status, shown.sources.every((source) => source.state === "not synced")
    ? "Saved. Read hosts reads it; a run reads it first if it was never read."
    : "Saved. Its hosts are as last read; Read again reads them with this change.");
  page.status.className = "small muted";
}

// The file a source reads, in the editor that suits it: the config editor for a file of the
// inventory's own, the hosts editor for a folder, and a project's file through the inventory
// routes, which say why when it cannot be written here.
async function editSource(container, source, done) {
  const reply = await fetchJson(inOrganization(`api/inventory/source-file?slug=${encodeURIComponent(shown.slug)}&source=${encodeURIComponent(source.name)}`, organization))
    .catch((error) => ({ where: "refused", why: error.message }));
  if (reply.where === "folder") {
    openHostsEditor(container, organization, shown, done, source.name);
  } else if (reply.where === "config") {
    const response = await fetch(inOrganization(`api/config/file?path=${encodeURIComponent(reply.path)}`, organization));
    const file = response.ok ? await response.json() : { text: "", base: "" };
    openEditor(container, organization, { ...file, path: reply.path }, done);
  } else if (reply.where === "project" && reply.writable) {
    openEditor(container, organization, { path: reply.path, text: reply.text, base: reply.base }, done, null, null, {
      endpoints: { check: "api/inventory/source-file/check", save: "api/inventory/source-file/save",
                   extra: { inventory: shown.slug, source: source.name } },
    });
  } else if (reply.where === "inventory") {
    go(reply.inventory);
    await drawMain();
  } else {
    const project = element("p", "small");
    if (source.project) project.append(linkTo(`Open ${source.project}`, `projects.html${inOrganization("", organization)}#${encodeURIComponent(source.project)}`));
    container.replaceChildren(backBar(() => done(false)), element("h3", "section-title", `${source.name}: ${reply.shown ?? "its file"}`),
                              element("p", "small", reply.why || "This file cannot be changed here."), project);
  }
}

async function openForm(kind, source = null) {
  openBox(kind === "new" ? "New inventory" : kind === "hosts" ? `Hosts of ${shown.name}` : kind === "groups" ? `Groups of ${shown.name}` : kind === "delete" ? `Delete ${shown.name}`
    : kind === "source" ? `${source.name}: the file it reads` : `Edit ${shown.name}`);
  const done = async (saved, slug) => {
    if (saved && slug) go(slug);
    if (saved) await afterSaving();
    else await refresh();
  };
  if (kind === "source") {
    await editSource(page["inventory-form"], source, (saved) => done(saved, shown.slug));
    return;
  }
  // Saved groups or rules are read at once (the source named), so the page shows them.
  if (kind === "groups") {
    await openGroupsEditor(page["inventory-form"], organization, shown, async (saved, slug, source) => {
      if (saved && source && shown.can_sync) {
        await send("api/inventories/sync", { org: organization, inventory: slug, source });
        await refresh();
        return;
      }
      await done(saved, slug);
    });
    return;
  }
  if (kind === "hosts") {
    openHostsEditor(page["inventory-form"], organization, shown, done, shown.sources.find((item) => item.kind === "files" && item.files === "hosts")?.name ?? "");
    return;
  }
  // Deleting an inventory removes its folder, host files included. Templates or combined
  // inventories that still name it stop the review until they are changed.
  if (kind === "delete") {
    reviewRemoval(page["inventory-form"], organization, {
      what: `the inventory ${shown.name}`, file: shown.file,
      back: async () => { await refresh(); },
      done: async () => { go(""); await refresh(); },
    });
    return;
  }
  const item = kind === "new" ? null : shown;
  openInventoryForm(page["inventory-form"], organization, item, listing, done);
}


// =============================================================================
// Loading
// =============================================================================

async function refresh() {
  [listing, allHosts, reads] = await Promise.all([
    fetchJson(inOrganization("api/inventories", organization)),
    fetchJson(inOrganization("api/hosts", organization)),
    fetchJson(inOrganization("api/schedules", organization)).then((all) => all.filter((item) => item.kind === "read")).catch(() => []),
  ]);
  await drawMain();
}

async function start() {
  drawNavbar("inventory");
  startPanels("inventory");
  drawBackdrops();
  organization = chosenOrganization((await readOrganizations()).organizations);
  // The pop-up the forms open in. Closed with its ×, Escape or a form's own Cancel; closing it
  // by hand drops a form half filled in, and the page is drawn again as it was.
  formTitle = element("h2", "", "");
  const holder = element("div", "popup-content");
  holder.append(formTitle, page["inventory-form"]);
  formBox = popup(holder, { label: "Inventory", closed: () => {
    page["inventory-form"].replaceChildren();
    if (!quietClose) refresh().catch(() => {});
    quietClose = false;
  } });
  page.sync.addEventListener("click", () => sync().catch(() => {}));
  page["new-inventory"].addEventListener("click", () => openForm("new"));
  // The landing view's pair of buttons: Inventories leaves any chosen host, All hosts keeps it.
  for (const button of page["landing-views"].querySelectorAll("button")) {
    button.addEventListener("click", () => {
      keepView(button.dataset.view);
      if (button.dataset.view === "inventories") go("");
      drawMain().catch(() => {});
    });
  }
  // The table waits with its ant while the first answers come.
  inventoryTable = buildInventoryTable(null);
  page["inventories-table"].hidden = Boolean(address().inventory) || address().host !== "" || savedView() === "all";
  page["edit-inventory"].addEventListener("click", () => openForm("edit"));
  page["edit-hosts"].addEventListener("click", () => openForm("hosts"));
  page["edit-groups"].addEventListener("click", () => openForm("groups").catch((error) => setText(page.status, error.message)));
  page["delete-inventory"].addEventListener("click", () => openForm("delete"));
  addEventListener("hashchange", () => drawMain().catch(() => {}));
  await refresh();
}

start().catch((error) => setText(page.count, `Inventories could not be read: ${error.message}`));
