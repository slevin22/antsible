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
import { element, setText }                                  from "./dom.js";
import { drawHostTable }                                     from "./hosttable.js";
import { openInventoryForm }                                 from "./inventoryform.js";
import { openHostsEditor }                                   from "./hostseditor.js";
import { drawNavbar }                                        from "./navbar.js";
import { chosenOrganization, inOrganization, readOrganizations } from "./orgs.js";
import { startPanels }                                       from "./panels.js";
import { goToLogin, send }                                   from "./session.js";
import { statusShape }                                       from "./shapes.js";


// =============================================================================
// Constants
// =============================================================================

const page = Object.fromEntries(
  ["count", "inventories", "new-inventory", "main-title", "main-sub", "sync", "edit-hosts",
   "edit-inventory", "about", "facts", "status", "groups-part", "groups", "table", "inventory-form",
   "host-name", "host-detail"].map((id) => [id, document.getElementById(id)]));

const KINDS = { files: "Hosts and sources here", source: "From a project's file",
                filtered: "Filtered", combined: "Combined" };
const POLL_MS = 2500;

let organization = "";
let listing      = null;
let allHosts     = null;
let shown        = null;
let poller       = null;


// =============================================================================
// Helpers
// =============================================================================

async function fetchJson(path) {
  const response = await fetch(path);
  if (response.status === 401) goToLogin(`inventory.html${location.search}`);
  if (!response.ok) throw new Error(String(response.status));
  return response.json();
}

function address() {
  const [view, host = ""] = decodeURIComponent(location.hash.slice(1)).split("|");
  return { inventory: view.startsWith("i:") ? view.slice(2) : "", host };
}

function go(inventory, host = "") {
  const view = inventory ? `i:${inventory}` : "";
  history.replaceState(history.state, "", `#${encodeURIComponent(view)}${host ? `|${encodeURIComponent(host)}` : ""}`);
}

function when(iso) {
  return iso ? new Date(iso).toLocaleString([], { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "never";
}

function link(text, href) {
  const node = element("a", "", text);
  node.href  = href;
  return node;
}

const inventoryLink = (slug) => {
  const found = listing.inventories.find((item) => item.slug === slug);
  return link(found?.name ?? slug, `#${encodeURIComponent(`i:${slug}`)}`);
};

function valueText(value) {
  return value !== null && typeof value === "object" ? JSON.stringify(value) : String(value);
}

function varsList(vars) {
  const entries = Object.entries(vars);
  if (!entries.length) return element("p", "small muted", "No variables.");
  const list = element("dl", "facts mono var-list");
  for (const [name, value] of entries.sort(([a], [b]) => a.localeCompare(b))) {
    list.append(element("dt", "", name), element("dd", value === "(hidden)" ? "muted" : "", valueText(value)));
  }
  return list;
}


// =============================================================================
// Drawing
// =============================================================================

function inventoryRow(item) {
  const row = element("a", "home-run file-row");
  row.href  = `#${encodeURIComponent(`i:${item.slug}`)}`;
  row.dataset.slug = item.slug;
  const text = element("span", "home-run-text");
  const state = item.state === "synced" ? `${item.host_count} host${item.host_count === 1 ? "" : "s"}`
    : item.state === "failed" ? "Could not be read" : item.state === "syncing" ? "Reading…" : "Not read yet";
  text.append(element("span", "home-run-name", item.name), element("span", "small muted", `${KINDS[item.kind]} · ${state}`));
  row.append(statusShape(item.state === "synced" ? "ok" : item.state === "failed" ? "failed" : item.state === "syncing" ? "running" : null),
             text, element("span"));
  return row;
}

function drawList() {
  const count = listing.inventories.length;
  setText(page.count, `${count} inventor${count === 1 ? "y" : "ies"}`);
  page["new-inventory"].hidden = !listing.can_create;
  const all = element("a", "home-run file-row");
  all.href  = "#";
  all.dataset.slug = "";
  const text = element("span", "home-run-text");
  text.append(element("span", "home-run-name", "All hosts"), element("span", "small muted", "Every inventory, one row per host"));
  all.append(statusShape("ok"), text, element("span"));
  page.inventories.replaceChildren(all, ...listing.inventories.map(inventoryRow));
  const { inventory } = address();
  for (const row of page.inventories.children) row.setAttribute("aria-current", String(row.dataset.slug === inventory));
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
  const parts = [];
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
                element("span", "small muted", [group.hosts.length ? `${group.hosts.length} host${group.hosts.length === 1 ? "" : "s"}` : "",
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
    for (const id of ["sync", "edit-hosts", "edit-inventory"]) page[id].hidden = true;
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
  page["edit-inventory"].hidden = !shown.can_edit;
  page["edit-hosts"].hidden = !shown.can_edit || shown.kind !== "files";
  setText(page.about, shown.description);
  drawFacts(shown);
  setText(page.status, shown.state === "syncing" ? "Reading…"
    : shown.state === "failed" ? `Could not be read ${when(shown.at)}: ${shown.message}`
    : shown.state === "synced" ? `Read ${when(shown.at)}.` : "Not read yet. Read it to see its hosts.");
  page.status.className = `small ${shown.state === "failed" ? "failed" : "muted"}`;
  drawGroups(shown.groups ?? {});
  drawHostTable(page.table, rowsOf(shown.hosts, shown.name), { chosen: host, pick: (name) => { go(inventory, name); drawHost(); } });
  drawHost();
  if (shown.state === "syncing") poller = setTimeout(() => refresh().catch(() => {}), POLL_MS);
}

function drawFacts(item) {
  const facts = page.facts;
  facts.replaceChildren();
  const add = (term, ...value) => {
    if (!value.length || value.every((part) => !part)) return;
    const holder = element("dd");
    holder.append(...value);
    facts.append(element("dt", "", term), holder);
  };
  const joined = (nodes) => nodes.flatMap((node, index) => (index ? [", ", node] : [node]));
  if (item.kind === "files") add("Files", link(`${item.folder}/hosts/`, `config.html${inOrganization("", organization)}#${encodeURIComponent(item.file)}`));
  if (item.kind === "source") {
    add("Reads", `${item.source.path} from `, link(item.source.project, `projects.html${inOrganization("", organization)}#${encodeURIComponent(item.source.project)}`));
  }
  if (item.kind === "filtered") add("Hosts of", inventoryLink(item.from), ` matching ${item.limit}`);
  if (item.kind === "combined") add("Combines", ...joined(item.combine.map(inventoryLink)));
  if (item.keys.length) add("Keys", ...joined(item.keys.map((name) => link(name, `keys.html${inOrganization("", organization)}#${encodeURIComponent(name)}`))));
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
  if (!reply.ok) setText(page.status, reply.body.error ?? `The server said ${reply.status}.`);
  await refresh();
}

function closeForm() {
  page["inventory-form"].hidden = true;
  page["inventory-form"].replaceChildren();
  for (const id of ["about", "facts", "status", "table"]) page[id].hidden = false;
}

function openForm(kind) {
  for (const id of ["about", "facts", "status", "table", "groups-part"]) page[id].hidden = true;
  for (const id of ["sync", "edit-hosts", "edit-inventory"]) page[id].hidden = true;
  page["inventory-form"].hidden = false;
  const done = async (saved, slug) => {
    if (saved && slug) go(slug);
    await refresh();
  };
  if (kind === "hosts") {
    openHostsEditor(page["inventory-form"], organization, shown, done);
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
  [listing, allHosts] = await Promise.all([
    fetchJson(inOrganization("api/inventories", organization)),
    fetchJson(inOrganization("api/hosts", organization)),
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
  addEventListener("hashchange", () => drawMain().catch(() => {}));
  await refresh();
}

start().catch((error) => setText(page.count, `Inventories could not be read: ${error.message}`));
