// The Inventory page: every inventory, and either all hosts across them (one row per host name)
// or one inventory with its groups and hosts. A host chosen in either shows, on the right, each
// inventory it is in with its groups and variables there.
//
// The address says what is shown: "#" for all hosts, "#i:<inventory>" for one, and "|<host>"
// after either for the chosen host.

// =============================================================================
// Imports
// =============================================================================

import { drawBackdrops }                                     from "./backdrop.js";
import { element, setText, pageParts, linkTo, addFact, sayProblem, emptyState }      from "./dom.js";
import { listRow, markCurrent }                              from "./listrow.js";
import { drawTree, treeOf }                                  from "./tree.js";
import { drawHostTable, varsList }                           from "./hosttable.js";
import { openInventoryForm }                                 from "./inventoryform.js";
import { openHostsEditor }                                   from "./hostseditor.js";
import { drawNavbar }                                        from "./navbar.js";
import { chosenOrganization, inOrganization, readOrganizations } from "./orgs.js";
import { startPanels }                                       from "./panels.js";
import { reviewRemoval }                                     from "./removal.js";
import { fetchJson, send }                                   from "./session.js";
import { statusShape }                                       from "./shapes.js";
import { plural, dateText }                                  from "./format.js";
import { freshness, STALE_DAYS }                             from "./homeview.js";


// =============================================================================
// Constants
// =============================================================================

const page = pageParts(["next-read", "count", "inventories", "new-inventory", "main-title", "main-sub", "sync", "edit-hosts",
   "edit-inventory", "delete-inventory", "about", "facts", "status", "groups-part", "groups", "table", "inventory-form",
   "host-name", "host-detail"]);

const KINDS = { files: "Hosts and sources here", source: "From a project's file",
                filtered: "Filtered", combined: "Combined" };
const POLL_MS = 2500;

let organization = "";
let listing      = null;
let allHosts     = null;
let shown        = null;
let poller       = null;
// The organization's inventory reads, to show each inventory's next one.
let reads        = [];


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

function drawList() {
  const count = listing.inventories.length;
  setText(page.count, `${count} inventor${count === 1 ? "y" : "ies"}`);
  page["new-inventory"].hidden = !listing.can_create;
  const all = listRow({ href: "#", data: { slug: "" }, name: "All hosts", detail: "Every inventory, one row per host",
                        mark: statusShape("ok"), title: "Every host in every inventory, one row per host name" });
  // Inventories by kind, as folders that fold.
  page.inventories.replaceChildren(all, ...drawTree(treeOf(listing.inventories, (item) => [KINDS[item.kind]]),
                                                     inventoryRow, { storage: "antsible-inventories-closed" }),
                                   ...(count ? [] : [emptyState("No inventories yet.", "inventories/kinds")]));
  markCurrent(page.inventories, "slug", address().inventory);
}

function drawHost() {
  const { host } = address();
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
    const groups = element("div", "chips");
    groups.append(...place.groups.map((name) => element("span", "chip", name)));
    block.append(head, place.groups.length ? groups : element("p", "small muted", "In no group."), varsList(place.vars));
    parts.push(block);
  }
  page["host-detail"].replaceChildren(...parts);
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
  return hosts.map((host) => ({ name: host.name, inventories: [inventoryName], groups: host.groups, vars: host.vars }));
}

async function drawMain() {
  closeForm();
  const { inventory, host } = address();
  drawList();
  clearTimeout(poller);
  if (!inventory) {
    shown = null;
    setText(page["main-title"], "All hosts");
    setText(page["main-sub"], "");
    for (const id of ["sync", "edit-hosts", "edit-inventory", "delete-inventory", "next-read"]) page[id].hidden = true;
    setText(page.about, "Hosts from every inventory, once per name. A host in several inventories says so when chosen.");
    page.facts.replaceChildren();
    const unread = listing.inventories.filter((item) => item.state !== "synced" && item.kind !== "combined" && item.kind !== "filtered");
    setText(page.status, unread.length ? `Not read yet: ${unread.map((item) => item.name).join(", ")}.` : "");
    page["groups-part"].hidden = true;
    const rows = allHosts.hosts.map((entry) => ({
      name: entry.name, inventories: entry.in.map((place) => place.name),
      groups: [...new Set(entry.in.flatMap((place) => place.groups))],
      vars: Object.assign({}, ...entry.in.map((place) => place.vars)),
    }));
    drawHostTable(page.table, rows, { several: true, chosen: host, pick: (name) => { go("", name); drawHost(); } });
    drawHost();
    return;
  }
  shown = await fetchJson(inOrganization(`api/inventory?slug=${encodeURIComponent(inventory)}`, organization));
  setText(page["main-title"], shown.name);
  setText(page["main-sub"], KINDS[shown.kind]);
  page.sync.hidden = !shown.can_sync;
  page.sync.disabled = shown.state === "syncing";
  page["edit-inventory"].hidden = page["delete-inventory"].hidden = !shown.can_edit;
  page["edit-hosts"].hidden = !shown.can_edit || shown.kind !== "files";
  setText(page.about, shown.description);
  drawNextRead(shown);
  drawFacts(shown);
  setText(page.status, shown.state === "syncing" ? "Reading…"
    : shown.state === "failed" ? `Could not be read ${when(shown.at)}: ${shown.message}`
    : shown.state === "synced" ? `Read ${when(shown.at)} (${freshness(shown.at)?.text.replace(/^read /, "") ?? ""}).`
      + (freshness(shown.at)?.stale ? ` That is more than ${STALE_DAYS} days; read it again to be sure of its hosts.` : "")
    : "Not read yet. Read it to see its hosts.");
  page.status.className = `small ${shown.state === "failed" ? "failed" : freshness(shown.at)?.stale ? "stale-text" : "muted"}`;
  drawGroups(shown.groups ?? {});
  drawHostTable(page.table, rowsOf(shown.hosts, shown.name), { chosen: host, pick: (name) => { go(inventory, name); drawHost(); } });
  drawHost();
  if (shown.state === "syncing") poller = setTimeout(() => refresh().catch(() => {}), POLL_MS);
}

function drawFacts(item) {
  const facts = page.facts;
  facts.replaceChildren();
  const add = (term, ...value) => addFact(facts, term, ...value);
  const joined = (nodes) => nodes.flatMap((node, index) => (index ? [", ", node] : [node]));
  if (item.kind === "files") add("Files", link(`${item.folder}/hosts/`, `config.html${inOrganization("", organization)}#${encodeURIComponent(item.file)}`));
  if (item.kind === "source") {
    add("Reads", `${item.source.path} from `, link(item.source.project, `projects.html${inOrganization("", organization)}#${encodeURIComponent(item.source.project)}`));
  }
  if (item.kind === "filtered") add("Hosts of", inventoryLink(item.from), ` matching ${item.limit}`);
  if (item.kind === "combined") add("Combines", ...joined(item.combine.map(inventoryLink)));
  if (item.credentials.length) add("Credentials", ...joined(item.credentials.map((name) => link(name, `credentials.html${inOrganization("", organization)}#${encodeURIComponent(name)}`))));
  if (item.templates.length) {
    add("Used by", ...joined(item.templates.map((template) => link(template.name,
      `launch.html${inOrganization("", organization)}#${encodeURIComponent(template.project)}/${encodeURIComponent(template.slug)}`))));
  }
}


// =============================================================================
// Actions
// =============================================================================

async function sync() {
  page.sync.disabled = true;
  const reply = await send("api/inventories/sync", { org: organization, inventory: shown.slug });
  if (!reply.ok) sayProblem(page.status, reply.body, `The server said ${reply.status}.`);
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
  const add = linkTo("Schedule reads…", `${schedules}#${encodeURIComponent(`read:${inventory.slug}`)}`,
                     "Read this inventory again by itself, on a schedule");
  add.className = "button";
  page["next-read"].replaceChildren("Not read on a schedule. ", add);
}

function closeForm() {
  page["inventory-form"].hidden = true;
  page["inventory-form"].replaceChildren();
  for (const id of ["about", "facts", "status", "table"]) page[id].hidden = false;
}

function openForm(kind) {
  for (const id of ["about", "facts", "status", "table", "groups-part"]) page[id].hidden = true;
  for (const id of ["sync", "edit-hosts", "edit-inventory", "delete-inventory", "next-read"]) page[id].hidden = true;
  page["inventory-form"].hidden = false;
  const done = async (saved, slug) => {
    if (saved && slug) go(slug);
    await refresh();
  };
  if (kind === "hosts") {
    openHostsEditor(page["inventory-form"], organization, shown, done);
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
  if (!item) {
    setText(page["main-title"], "New inventory");
    setText(page["main-sub"], "");
  }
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
  page.sync.addEventListener("click", () => sync().catch(() => {}));
  page["new-inventory"].addEventListener("click", () => openForm("new"));
  page["edit-inventory"].addEventListener("click", () => openForm("edit"));
  page["edit-hosts"].addEventListener("click", () => openForm("hosts"));
  page["delete-inventory"].addEventListener("click", () => openForm("delete"));
  addEventListener("hashchange", () => drawMain().catch(() => {}));
  await refresh();
}

start().catch((error) => setText(page.count, `Inventories could not be read: ${error.message}`));
