// A table of hosts with filters: words to find (in names, groups and variable values), which
// inventory, which group, a variable that must be set (name, or name=value), and hosts in more
// than one inventory. Columns sort on a click. Choosing a row calls ``pick(name)``.

// =============================================================================
// Imports
// =============================================================================

import { element, setText } from "./dom.js";
import { plural }           from "./format.js";


// =============================================================================
// Constants
// =============================================================================

const SHOWN_AT_ONCE = 300;


// =============================================================================
// Helpers
// =============================================================================

function choice(label, options, value) {
  const box = element("select", "field");
  box.setAttribute("aria-label", label);
  for (const [key, text] of options) {
    const option = element("option", "", text);
    option.value = key;
    box.append(option);
  }
  box.value = value;
  return box;
}

const text = (value) => (value !== null && typeof value === "object" ? JSON.stringify(value) : String(value));

// Whether a host matches a variable filter: "name" (set at all) or "name=value" (text match).
function valueText(value) {
  return value !== null && typeof value === "object" ? JSON.stringify(value) : String(value);
}

export function varsList(vars) {
  const entries = Object.entries(vars);
  if (!entries.length) return element("p", "small muted", "No variables.");
  const list = element("dl", "facts mono var-list");
  for (const [name, value] of entries.sort(([a], [b]) => a.localeCompare(b))) {
    list.append(element("dt", "", name), element("dd", value === "(hidden)" ? "muted" : "", valueText(value)));
  }
  return list;
}

export function matchesVariable(vars, wanted) {
  if (!wanted) return true;
  const [name, ...rest] = wanted.split("=");
  const key = name.trim();
  if (!(key in vars)) return false;
  if (!rest.length) return true;
  return text(vars[key]).toLowerCase().includes(rest.join("=").trim().toLowerCase());
}


// =============================================================================
// Core logic
// =============================================================================

// ``rows`` are {name, inventories: [names], groups: [names], vars: {...}}. ``several`` says
// whether hosts can be in several inventories (the all-hosts view).
export function drawHostTable(container, rows, { pick, chosen = "", several = false } = {}) {
  const state  = { find: "", inventory: "", group: "", variable: "", many: false, sort: "name", down: false, more: false };
  const bar    = element("div", "host-filters");
  const find   = element("input", "field");
  find.type    = "search";
  find.placeholder = "Find hosts, groups or values";
  find.setAttribute("aria-label", "Find hosts");
  const inventories = [...new Set(rows.flatMap((row) => row.inventories))].sort();
  const groups      = [...new Set(rows.flatMap((row) => row.groups))].sort();
  const inventory   = choice("Inventory", [["", "Every inventory"], ...inventories.map((name) => [name, name])], "");
  const group       = choice("Group", [["", "Every group"], ...groups.map((name) => [name, name])], "");
  const variable    = element("input", "field");
  variable.placeholder = "Variable, or name=value";
  variable.setAttribute("aria-label", "Variable filter");
  variable.spellcheck = false;
  const many   = element("label", "tick");
  const manyBox = element("input");
  manyBox.type = "checkbox";
  many.append(manyBox, element("span", "", "In more than one inventory"));
  bar.append(find, ...(several && inventories.length > 1 ? [inventory] : []), group, variable,
             ...(several ? [many] : []));
  const count = element("p", "small muted");
  count.setAttribute("role", "status");
  const holder = element("div", "host-table-scroll");
  container.replaceChildren(bar, count, holder);

  const columns = [["name", "Host"], ...(several ? [["inventories", "Inventories"]] : []), ["groups", "Groups"], ["vars", "Variables"]];

  function filtered() {
    const words = state.find.toLowerCase().split(/\s+/).filter(Boolean);
    return rows.filter((row) => {
      if (state.inventory && !row.inventories.includes(state.inventory)) return false;
      if (state.group && !row.groups.includes(state.group)) return false;
      if (state.many && row.inventories.length < 2) return false;
      if (!matchesVariable(row.vars, state.variable)) return false;
      const haystack = [row.name, ...row.groups, ...row.inventories, ...Object.entries(row.vars).map(([key, value]) => `${key}=${text(value)}`)].join(" ").toLowerCase();
      return words.every((word) => haystack.includes(word));
    }).sort((a, b) => {
      const key = (row) => (state.sort === "vars" ? Object.keys(row.vars).length
        : Array.isArray(row[state.sort]) ? row[state.sort].join(", ") : row[state.sort]);
      const [left, right] = [key(a), key(b)];
      const order = typeof left === "number" ? left - right : String(left).localeCompare(String(right), undefined, { numeric: true });
      return state.down ? -order : order;
    });
  }

  function draw() {
    const found = filtered();
    setText(count, `${found.length} of ${plural(rows.length, "host")}`);
    const table = element("table", "host-table");
    const head  = element("tr");
    for (const [key, title] of columns) {
      const cell = element("th");
      const sort = element("button", "sort-button", title);
      sort.type = "button";
      cell.setAttribute("aria-sort", state.sort === key ? (state.down ? "descending" : "ascending") : "none");
      sort.addEventListener("click", () => {
        state.down = state.sort === key ? !state.down : false;
        state.sort = key;
        draw();
      });
      cell.append(sort);
      head.append(cell);
    }
    const thead = element("thead");
    thead.append(head);
    const body = element("tbody");
    for (const row of state.more ? found : found.slice(0, SHOWN_AT_ONCE)) {
      const line = element("tr");
      line.tabIndex = 0;
      line.dataset.host = row.name;
      line.setAttribute("aria-selected", String(row.name === chosen));
      const name = element("td", "mono", row.name);
      const cells = [name];
      if (several) {
        const chips = element("td");
        chips.append(...row.inventories.map((item) => element("span", "chip", item)));
        cells.push(chips);
      }
      cells.push(element("td", "small", row.groups.join(", ")),
                 element("td", "small muted", Object.keys(row.vars).filter((key) => !key.startsWith("ansible_")).slice(0, 4).join(", ")));
      line.append(...cells);
      const choose = () => {
        chosen = row.name;
        for (const other of body.querySelectorAll("tr")) other.setAttribute("aria-selected", String(other === line));
        pick?.(row.name);
      };
      line.addEventListener("click", choose);
      line.addEventListener("keydown", (event) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          choose();
        }
      });
      body.append(line);
    }
    table.append(thead, body);
    const parts = [table];
    if (!state.more && found.length > SHOWN_AT_ONCE) {
      const more = element("button", "button", `Show all ${found.length}`);
      more.type = "button";
      more.addEventListener("click", () => { state.more = true; draw(); });
      parts.push(more);
    }
    if (!found.length) parts.push(element("p", "empty", rows.length ? "No host matches these filters." : "No hosts yet."));
    holder.replaceChildren(...parts);
  }

  find.addEventListener("input", () => { state.find = find.value; draw(); });
  inventory.addEventListener("change", () => { state.inventory = inventory.value; draw(); });
  group.addEventListener("change", () => { state.group = group.value; draw(); });
  variable.addEventListener("input", () => { state.variable = variable.value; draw(); });
  manyBox.addEventListener("change", () => { state.many = manyBox.checked; draw(); });
  draw();
}
