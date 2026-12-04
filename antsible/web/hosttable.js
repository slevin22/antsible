// A table of hosts with filters: words to find (in names, groups and variable values), which
// inventory, which group, a variable that must be set (name, or name=value), and hosts in more
// than one inventory. Columns sort on a click. Choosing a row calls ``pick(name)``.

// =============================================================================
// Imports
// =============================================================================

import { dataTable }        from "./datatable.js";
import { element }          from "./dom.js";


// =============================================================================
// Constants
// =============================================================================



// =============================================================================
// Helpers
// =============================================================================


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

// ``rows`` are {name, inventories: [names], groups: [names], vars: {...}, sources: [names]}.
// ``several`` says whether hosts can be in several inventories (the all-hosts view); ``sources``
// whether to show which of one inventory's sources each host came from. The table engine draws it:
// any variable can be added as a column (Columns…); secrets stay hidden as they are listed.
export function drawHostTable(container, rows, { pick, chosen = "", several = false, sources = false, empty = "No hosts yet." } = {}) {
  const variables = (found) => [...new Set(found.flatMap((row) => Object.keys(row.vars)))].sort()
    .map((name) => ({ key: `var:${name}`, label: name, value: (row) => row.vars[name] ?? "", className: "small mono" }));
  return dataTable(container, rows, {
    id: several ? "hosts-all" : "hosts", search: "Find hosts, groups or values", sort: "name", noun: "host",
    rowKey: (row) => row.name, chosen, pick: (row) => pick?.(row.name),
    columns: [
      { key: "name", label: "Host", value: (row) => row.name, fixed: true, className: "mono" },
      ...(several ? [{ key: "inventories", label: "Inventories", value: (row) => row.inventories,
                       render: (row) => { const chips = element("div", "chips"); chips.append(...row.inventories.map((item) => Object.assign(element("span", "chip", item), { title: `In the ${item} inventory` }))); return chips; } }] : []),
      ...(sources ? [{ key: "sources", label: "Sources", value: (row) => row.sources ?? [],
                       render: (row) => { const chips = element("div", "chips"); chips.append(...(row.sources ?? []).map((item) => Object.assign(element("span", "chip", item), { title: `From the source ${item}` }))); return chips; } }] : []),
      { key: "groups", label: "Groups", value: (row) => row.groups, className: "small" },
      { key: "vars", label: "Variables", value: (row) => Object.entries(row.vars).map(([key, value]) => `${key}=${text(value)}`),
        sortValue: (row) => Object.keys(row.vars).length,
        render: (row) => Object.keys(row.vars).filter((key) => !key.startsWith("ansible_")).slice(0, 4).join(", "), className: "small muted" },
    ],
    more: variables, moreLabel: "Variables as columns",
    filters: [
      ...(several ? [{ key: "inventory", label: "Inventory", options: (found) => [...new Set(found.flatMap((row) => row.inventories))].sort().map((name) => [name, name]),
                       match: (row, value) => row.inventories.includes(value) }] : []),
      ...(sources ? [{ key: "source", label: "Source", options: (found) => [...new Set(found.flatMap((row) => row.sources ?? []))].sort().map((name) => [name, name]),
                       match: (row, value) => (row.sources ?? []).includes(value) }] : []),
      { key: "group", label: "Group", options: (found) => [...new Set(found.flatMap((row) => row.groups))].sort().map((name) => [name, name]),
        match: (row, value) => row.groups.includes(value) },
      { key: "variable", label: "Variable, or name=value", kind: "text", match: (row, value) => matchesVariable(row.vars, value) },
      ...(several ? [{ key: "many", label: "In more than one inventory", kind: "tick", match: (row) => row.inventories.length > 1 }] : []),
    ],
    // Hosts are data, not config: nothing is deleted here. Ticked rows can be copied (their names, say).
    // Launch takes no limit in its address, so there is no "Run on these" yet.
    select: {},
    empty, howTo: "inventories/hosts-groups-and-variables", noMatch: "No host matches these filters.",
  });
}
