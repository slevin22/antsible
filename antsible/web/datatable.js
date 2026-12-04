// The table engine every list of records uses: columns that sort on a click and can be chosen
// (Columns…, remembered per person in their preferences), a search box, filters, a count, rows
// chosen with a click or the keyboard, and long tables shown a part at a time.
//
//   dataTable(holder, rows, {
//     id:      "hosts",                       // remembers the chosen columns
//     columns: [{ key, label, value(row), render(row), shown: true, fixed: false, className,
//                 number: true }],            // an amount: right-aligned, in even figures
//     more:    (rows) => [column, …],         // columns that may be added (a host's variables)
//     search:  "Find hosts",                  // placeholder; text searched is every column's value
//     filters: [{ key, label, kind: "select"|"text"|"tick", options(rows), match(row, value) }],
//     rowKey:  (row) => row.name, chosen, pick(row), actions(row) => [buttons],
//     sort:    "name", empty: "No hosts yet.", howTo: "inventories", noMatch: "No host matches these filters.",
//     noun:    "host",                        // the count says "3 of 41 hosts"
//     down:    true,                          // the first sort is newest or largest first
//     tools:   [buttons],                     // more buttons on the bar
//     select:  { actions: [{ text, title, danger, allowed(row), run(rows, skipped) }],
//                selectable(row), label(row), noun },
//   A filter may start with a ``value``; kind "toggles" shows its options as buttons.
//   })
//
// With ``select``, each row has a tick box first, and the header's box ticks or unticks every
// row the search and filters leave. While anything is ticked a bar above the table says how
// many, with the actions, Copy (the ticked rows' shown columns as text) and Clear selection;
// Escape clears too. Ticks are kept by ``rowKey`` across new rows, and a row that goes drops
// out. ``selectable(row)`` is true, or why the row cannot be ticked (its box is then off, with
// that as its title). An action's ``allowed(row)`` says which ticked rows it may act on: it is
// off while none may, and ``run`` gets those, with how many were left out. ``run`` returns
// true when it acted, which clears the ticks; it is awaited, its button off meanwhile.
// ``label(row)`` names a row for its box (the first column's value by default); ``noun`` and
// ``nouns`` count them (the table's own by default).
//
// ``rows`` may be null while they are being fetched: the table then shows a marching ant, and
// draws them when ``draw(rows)`` brings them. Each filter's choices follow the rows drawn, and
// Clear filters appears whenever a search or filter is narrowing the table.
//
// Returns { draw(rows) } to draw new rows with the same choices, and { shown() }: the rows the
// search and filters leave, in order (to tick every one shown, say).

// =============================================================================
// Imports
// =============================================================================

import { element, setText, emptyState, marchingAnt } from "./dom.js";
import { placeUnder }       from "./newmenu.js";
import { plural }           from "./format.js";
import { pickMany }         from "./pickmany.js";
import { matcher, regexToggle } from "./search.js";


// =============================================================================
// Constants
// =============================================================================

const SHOWN_AT_ONCE = 300;
let preferences = null;


// =============================================================================
// Helpers
// =============================================================================

export const plainText = (value) => (value === null || value === undefined ? ""
  : Array.isArray(value) ? value.join(", ") : typeof value === "object" ? JSON.stringify(value) : String(value));

// Two values in order: numbers as numbers, the rest as text with numbers inside (web2 < web10).
export function compare(left, right) {
  if (typeof left === "number" && typeof right === "number") return left - right;
  return plainText(left).localeCompare(plainText(right), undefined, { numeric: true, sensitivity: "base" });
}

// Rows whose columns' values match what was searched for (search.js: words and wildcards, or a
// regular expression with ``regex``).
export function searched(rows, columns, words, { regex = false } = {}) {
  const test = matcher(words, { regex });
  if (test.empty) return rows;
  return rows.filter((row) => test(columns.map((column) => plainText(column.value(row))).join(" ")));
}

async function chosenColumns(id) {
  preferences ??= fetch("api/preferences").then((reply) => (reply.ok ? reply.json() : {}))
    .then((found) => found.options?.tables ?? {}).catch(() => ({}));
  return (await preferences)[id] ?? null;
}

async function keepColumns(id, keys) {
  const tables = { ...(await preferences ?? {}), [id]: keys };
  preferences = Promise.resolve(tables);
  try {
    await fetch("api/preferences/options", { method: "POST", headers: { "Content-Type": "application/json", "X-Antsible": "1" },
                                              body: JSON.stringify({ options: { tables } }) });
  } catch {
    // Kept for this page only.
  }
}

function select(label, options, value) {
  const box = element("select", "field");
  box.setAttribute("aria-label", label);
  for (const [key, text] of options) box.append(new Option(text, key));
  box.value = value;
  return box;
}


// Ticking rows, kept apart from the page so it can be tested. ``ticked`` maps each row's key to
// the row; ``canTick(row)`` is true for a row that may be ticked.

// The ticks still meaning something in ``rows``: on the rows' new versions, without rows that
// went or can no longer be ticked.
export function keepTicked(ticked, rows, rowKey, canTick) {
  const kept = new Map();
  for (const row of rows) {
    const key = rowKey(row);
    if (ticked.has(key) && canTick(row)) kept.set(key, row);
  }
  return kept;
}

// The header's box over ``shown``: "all", "some" or "none" of the rows that may be ticked.
export function tickState(ticked, shown, rowKey, canTick) {
  const able = shown.filter(canTick);
  const on   = able.filter((row) => ticked.has(rowKey(row))).length;
  return !on ? "none" : on === able.length ? "all" : "some";
}

// The header's box clicked: every row shown ticked, or, when they all were, none of them.
// Ticks on rows the search and filters hide stay as they are.
export function tickShown(ticked, shown, rowKey, canTick) {
  const next  = new Map(ticked);
  const every = tickState(ticked, shown, rowKey, canTick) === "all";
  for (const row of shown.filter(canTick)) {
    if (every) next.delete(rowKey(row));
    else next.set(rowKey(row), row);
  }
  return next;
}

// The ticked rows as text, a line each with tabs between the columns, under the columns' names.
export function rowsAsText(rows, columns) {
  return [columns.map((column) => column.label), ...rows.map((row) => columns.map((column) => plainText(column.value(row))))]
    .map((cells) => cells.map((cell) => cell.replace(/[\t\n]+/g, " ")).join("\t")).join("\n");
}

async function copyText(text) {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    // Not on a secure page: the older way, through a text box.
    const box = element("textarea");
    box.value = text;
    box.style.position = "fixed";
    box.style.opacity = "0";
    document.body.append(box);
    box.select();
    const copied = document.execCommand("copy");
    box.remove();
    return copied;
  }
}


// =============================================================================
// Core logic
// =============================================================================

export function dataTable(holder, given, options) {
  // Not fetched yet: nothing to count or filter, and the ant says so.
  let loading = given === null || given === undefined;
  let rows    = given ?? [];
  const { id, search = null, filters = [], rowKey = (row) => row.id, pick = null, actions = null,
          empty = "Nothing here yet.", howTo = "", noMatch = "Nothing matches these filters.", more = null } = options;
  const state = { words: "", values: Object.fromEntries(filters.filter((filter) => filter.value).map((filter) => [filter.key, filter.value])),
                  sort: options.sort ?? options.columns[0].key, down: Boolean(options.down), all: false,
                  chosen: options.chosen ?? null, keys: null };
  const bar   = element("div", "table-bar");
  const count = element("p", "small muted table-count");
  count.setAttribute("role", "status");
  const scroll = element("div", "table-scroll");
  const ticking = selection(options.select);
  // The count, and in its place while rows are ticked, the bar acting on them: one line of a
  // set height, so the table does not move as the first box is ticked.
  const status = element("div", ticking ? "table-status with-ticks" : "table-status");
  status.append(count, ...(ticking ? [ticking.bar] : []));
  holder.replaceChildren(bar, status, scroll);

  // Every column there could be: the table's own, then those it offers (variables, say).
  const everyColumn = () => [...options.columns, ...(more ? more(rows) : [])];
  const shownColumns = () => {
    const all = everyColumn();
    const keys = state.keys ?? options.columns.filter((column) => column.shown !== false).map((column) => column.key);
    return all.filter((column) => column.fixed || keys.includes(column.key));
  };

  // Select filters, whose choices are worked out again from each set of rows drawn; and what
  // puts each search box and filter back to nothing, for Clear filters.
  const following = [];
  const clearers  = [];
  // A group of toggles always has one pressed; its first means every row, so that value is
  // the filter at rest, not a filter in use.
  const atRest    = {};
  // The bar: search, filters, and Columns….
  if (search) {
    const box = element("input", "field");
    box.type = "search";
    box.placeholder = search;
    box.setAttribute("aria-label", search);
    box.title = "Words, or wildcards such as web* (the .* button: a regular expression)";
    box.dataset.title = box.title;
    const holder = element("span", "search-with-toggle");
    holder.append(box);
    bar.append(holder);
    const mode = regexToggle(box, () => { state.regex = mode.regex(); mode.test(); draw(); });
    box.addEventListener("input", () => { state.words = box.value; mode.test(); draw(); });
    clearers.push(() => { box.value = ""; });
  }
  for (const filter of filters) {
    if (filter.kind === "tick") {
      const tick = element("label", "tick");
      const box = element("input");
      box.type = "checkbox";
      box.addEventListener("change", () => { state.values[filter.key] = box.checked; draw(); });
      clearers.push(() => { box.checked = false; });
      tick.append(box, element("span", "", filter.label));
      if (filter.when?.(rows) !== false) bar.append(tick);
    } else if (filter.kind === "toggles") {
      // A few states as buttons, one pressed: the first means every one.
      const group = element("div", "group toggles");
      group.setAttribute("role", "group");
      group.setAttribute("aria-label", filter.label);
      const choices = filter.options(rows);
      atRest[filter.key] = choices[0]?.[0] ?? "";
      const buttons = choices.map(([value, text]) => {
        const button = element("button", "", text);
        button.type  = "button";
        button.title = value ? `Show only: ${text.toLowerCase()}` : "Show every one";
        button.addEventListener("click", () => {
          state.values[filter.key] = value;
          for (const other of buttons) other.setAttribute("aria-pressed", String(other === button));
          draw();
        });
        button.setAttribute("aria-pressed", String(value === (filter.value ?? "")));
        return button;
      });
      clearers.push(() => buttons.forEach((button, index) => button.setAttribute("aria-pressed", String(index === 0))));
      group.append(...buttons);
      bar.append(group);
    } else if (filter.kind === "text") {
      const box = element("input", "field");
      box.placeholder = filter.label;
      box.setAttribute("aria-label", filter.label);
      box.spellcheck = false;
      box.addEventListener("input", () => { state.values[filter.key] = box.value; draw(); });
      clearers.push(() => { box.value = ""; });
      bar.append(box);
    } else {
      const box = select(filter.label, [], "");
      box.addEventListener("change", () => { state.values[filter.key] = box.value; draw(); });
      bar.append(box);
      following.push({ filter, box, drawn: "" });
    }
  }
  const columnsHolder = element("div", "table-columns");
  const opener = element("button", "button", "Columns…");
  opener.type = "button";
  opener.title = "Choose the columns this table shows; kept for you";
  // A popover in the page's top layer, placed under its button, so no panel or narrow screen
  // clips it; the browser closes it on Escape or a click elsewhere.
  const menu = element("div", "columns-menu");
  menu.popover = "auto";
  opener.popoverTargetElement = menu;
  menu.addEventListener("toggle", (event) => {
    if (event.newState !== "open") return;
    drawMenu();
    placeUnder(menu, opener);
  });
  columnsHolder.append(opener, menu);
  // One button undoes every search and filter; shown only while something is narrowing.
  const clear = element("button", "button", "Clear filters");
  clear.type   = "button";
  clear.title  = "Show every row again";
  clear.hidden = true;
  clear.addEventListener("click", () => {
    state.words  = "";
    state.values = { ...atRest };
    for (const reset of clearers) reset();
    for (const item of following) item.box.value = "";
    draw();
  });
  bar.append(clear, columnsHolder, ...(options.tools ?? []));

  // Each select filter offers what the rows now hold; a choice no longer among them is kept
  // while it is the one chosen, so the table does not jump.
  function followRows() {
    for (const item of following) {
      const value   = state.values[item.filter.key] ?? item.filter.value ?? "";
      const choices = item.filter.options(rows);
      if (value && !choices.some(([key]) => key === value)) choices.push([value, value]);
      const key = JSON.stringify(choices);
      if (key !== item.drawn) {
        item.drawn = key;
        item.box.replaceChildren(...[["", item.filter.all ?? `Every ${item.filter.label.toLowerCase()}`], ...choices]
          .map(([option, text]) => new Option(text, option)));
        item.box.value = value;
      }
      item.box.hidden = !(choices.length > 1 || item.filter.always || value);
    }
  }

  function setKeys(keys) {
    state.keys = keys;
    if (id) keepColumns(id, keys);
    draw();
  }

  function drawMenu() {
    const keys = shownColumns().map((column) => column.key);
    const own = options.columns.filter((column) => !column.fixed).map((column) => {
      const tick = element("label", "tick");
      const box = element("input");
      box.type = "checkbox";
      box.checked = keys.includes(column.key);
      box.addEventListener("change", () => setKeys(box.checked ? [...keys, column.key] : keys.filter((key) => key !== column.key)));
      tick.append(box, element("span", "", column.label));
      return tick;
    });
    const parts = [...own];
    const offered = more ? more(rows) : [];
    if (offered.length) {
      parts.push(element("p", "small muted", options.moreLabel ?? "More columns"), pickMany({
        options: offered.map((column) => column.key), chosen: keys.filter((key) => offered.some((column) => column.key === key)),
        labels: Object.fromEntries(offered.map((column) => [column.key, column.label])),
        change: (list) => setKeys([...keys.filter((key) => !offered.some((column) => column.key === key)), ...list]),
        placeholder: "Search", label: options.moreLabel ?? "Add a column",
      }));
    }
    menu.replaceChildren(...parts);
  }

  function filtered() {
    const columns = everyColumn();
    let found = searched(rows, columns.filter((column) => column.searched !== false), state.words,
                         { regex: Boolean(state.regex) });
    for (const filter of filters) {
      const value = state.values[filter.key];
      if (value) found = found.filter((row) => filter.match(row, value));
    }
    const sorting = columns.find((column) => column.key === state.sort) ?? columns[0];
    return [...found].sort((a, b) => (state.down ? -1 : 1) * compare(sorting.sortValue?.(a) ?? sorting.value(a),
                                                                     sorting.sortValue?.(b) ?? sorting.value(b)));
  }

  function draw() {
    if (loading) {
      bar.hidden = count.hidden = true;
      scroll.replaceChildren(marchingAnt());
      return;
    }
    followRows();
    clear.hidden = !(state.words || Object.entries(state.values).some(([key, value]) => value && value !== atRest[key]));
    const found = filtered();
    const columns = shownColumns();
    const total = options.noun ? plural(rows.length, options.noun, options.nouns) : String(rows.length);
    setText(count, found.length === rows.length ? total : `${found.length} of ${total}`);
    count.hidden = !rows.length;
    bar.hidden = !rows.length && !options.tools?.length;
    const table = element("table", "data-table");
    const head = element("tr");
    if (ticking) head.append(ticking.headCell(found));
    for (const column of columns) {
      const cell = element("th", column.number ? "num" : "");
      const sort = element("button", "sort-button", column.label);
      sort.type = "button";
      sort.title = `Sort by ${column.label.toLowerCase()}`;
      cell.setAttribute("aria-sort", state.sort === column.key ? (state.down ? "descending" : "ascending") : "none");
      sort.addEventListener("click", () => {
        state.down = state.sort === column.key ? !state.down : false;
        state.sort = column.key;
        draw();
      });
      cell.append(sort);
      head.append(cell);
    }
    if (actions) head.append(element("th", "table-actions-head"));
    const thead = element("thead");
    thead.append(head);
    const body = element("tbody");
    for (const row of state.all ? found : found.slice(0, SHOWN_AT_ONCE)) {
      const line = element("tr", options.rowClass?.(row) ?? "");
      const key = rowKey(row);
      line.dataset.key = key;
      if (ticking) line.append(ticking.cell(row, key));
      line.append(...columns.map((column) => {
        const cell = element("td", [column.className, column.number ? "num" : ""].filter(Boolean).join(" "));
        const shown = column.render ? column.render(row) : plainText(column.value(row));
        if (Array.isArray(shown)) cell.append(...shown);
        else if (shown instanceof Node) cell.append(shown);
        else cell.textContent = shown;
        return cell;
      }));
      if (actions) {
        const cell = element("td", "table-actions");
        cell.append(...actions(row));
        line.append(cell);
      }
      if (pick) {
        line.tabIndex = 0;
        line.setAttribute("aria-selected", String(key === state.chosen));
        const choose = (event) => {
          if (event.target.closest("button, a, input, select, .table-tick-cell")) return;
          state.chosen = key;
          for (const other of body.querySelectorAll("tr")) other.setAttribute("aria-selected", String(other === line));
          pick(row);
          // Phone mode opens the next panel for it (phone.js).
          line.dispatchEvent(new CustomEvent("item-chosen", { bubbles: true }));
        };
        line.addEventListener("click", choose);
        line.addEventListener("keydown", (event) => {
          if ((event.key === "Enter" || event.key === " ") && event.target === line) {
            event.preventDefault();
            choose(event);
          }
        });
      }
      body.append(line);
    }
    table.append(thead, body);
    const parts = found.length ? [table] : [rows.length ? element("p", "empty", noMatch) : emptyState(empty, howTo)];
    if (!state.all && found.length > SHOWN_AT_ONCE) {
      const all = element("button", "button", `Show all ${found.length}`);
      all.type = "button";
      all.addEventListener("click", () => { state.all = true; draw(); });
      parts.push(all);
    }
    // A tick box that had the focus keeps it, though the table was drawn again.
    const focused = ticking?.focused(scroll);
    scroll.replaceChildren(...parts);
    ticking?.refocus(scroll, focused);
    ticking?.drawBar();
  }

  // The tick boxes, the header's box and the bar that acts on the ticked rows.
  function selection(select) {
    if (!select) return null;
    const ticked  = { rows: new Map() };
    const verdict = (row) => (select.selectable ? select.selectable(row) : true);
    const canTick = (row) => verdict(row) === true;
    const labelOf = select.label ?? ((row) => plainText(options.columns[0].value(row)));
    const noun    = select.noun ?? options.noun ?? "row";
    const nouns   = select.nouns ?? (select.noun ? undefined : options.nouns);
    const picked  = element("div", "table-selection");
    picked.hidden = true;
    const said    = element("span", "table-selection-count");
    // Read out as the count changes, though the bar itself appears and goes.
    const live    = element("span", "unseen");
    live.setAttribute("aria-live", "polite");
    const button = (text, title, className, act) => {
      const made = element("button", className, text);
      made.type  = "button";
      made.title = title;
      made.addEventListener("click", act);
      return made;
    };
    const acting = (select.actions ?? []).map((action) => {
      const item = { action, busy: false };
      item.made = button(action.text, action.title ?? "", action.danger ? "button-danger" : "button", async () => {
        const all  = [...ticked.rows.values()];
        const some = action.allowed ? all.filter(action.allowed) : all;
        item.busy = true;
        item.made.disabled = true;
        try {
          if (await action.run(some, all.length - some.length)) clearTicks();
        } finally {
          item.busy = false;
          drawBar();
        }
      });
      return item;
    });
    const copy = button("Copy", "Copy the ticked rows' shown columns as text, to paste into a spreadsheet or a message", "button", async () => {
      const rows = filtered().filter((row) => ticked.rows.has(rowKey(row)));
      const done = await copyText(rowsAsText(rows, shownColumns()));
      setText(live, done ? `Copied ${plural(rows.length, noun, nouns)}.` : "They could not be copied.");
    });
    const clearing = button("Clear selection", "Untick every row (Escape)", "button", () => clearTicks());
    picked.append(said, ...acting.map((item) => item.made), copy, clearing, live);
    // Escape clears, from within the table or from nowhere in particular (the page itself), but
    // not from a box being typed in, a menu or a dialog, which Escape closes instead.
    document.addEventListener("keydown", (event) => {
      if (event.key !== "Escape" || !ticked.rows.size || !picked.isConnected || document.querySelector("dialog[open]")) return;
      if (event.target !== document.body && !holder.contains(event.target)) return;
      if (event.target.closest(".columns-menu, input:not([type=checkbox]), select, textarea")) return;
      clearTicks();
    });

    function clearTicks() {
      ticked.rows = new Map();
      drawTicks();
    }

    // Boxes and bar after a change of ticks, without drawing the table again.
    function drawTicks() {
      for (const box of scroll.querySelectorAll("input.table-tick[data-key]")) box.checked = ticked.rows.has(box.tickKey);
      const head = scroll.querySelector("input.table-tick-all");
      if (head) showHead(head, filtered());
      drawBar();
    }

    function showHead(box, found) {
      const state = tickState(ticked.rows, found, rowKey, canTick);
      box.checked       = state === "all";
      box.indeterminate = state === "some";
      box.disabled      = !found.some(canTick);
      box.title = state === "all" ? "Untick every row shown" : "Tick every row shown";
    }

    function drawBar() {
      ticked.rows = keepTicked(ticked.rows, rows, rowKey, canTick);
      const size   = ticked.rows.size;
      const hidden = size - filtered().filter((row) => ticked.rows.has(rowKey(row))).length;
      const text   = size ? `${size} selected${hidden ? ` (${hidden} hidden by the filters)` : ""}` : "";
      picked.hidden = !size;
      count.classList.toggle("unseen", Boolean(size));
      setText(said, text);
      setText(live, text || "Nothing selected.");
      for (const { action, made, busy } of acting) {
        const may = action.allowed ? [...ticked.rows.values()].filter(action.allowed).length : size;
        made.disabled = busy || !may;
        made.title = may < size && may ? `${action.title ?? action.text} (${may} of the ${size} ticked)` : (action.title ?? "");
      }
    }

    return {
      bar: picked, drawBar,
      headCell(found) {
        const cell = element("th", "table-tick-head");
        const box  = element("input", "table-tick-all");
        box.type   = "checkbox";
        box.setAttribute("aria-label", "Tick every row shown");
        showHead(box, found);
        box.addEventListener("change", () => {
          ticked.rows = tickShown(ticked.rows, filtered(), rowKey, canTick);
          drawTicks();
        });
        cell.append(box);
        return cell;
      },
      cell(row, key) {
        const cell = element("td", "table-tick-cell");
        const box  = element("input", "table-tick");
        box.type   = "checkbox";
        box.dataset.key = key;
        box.tickKey = key;
        const why  = verdict(row);
        box.disabled = why !== true;
        box.checked  = ticked.rows.has(key);
        box.setAttribute("aria-label", `Tick ${labelOf(row)}`);
        if (why !== true) box.title = typeof why === "string" ? why : "This one cannot be ticked";
        box.addEventListener("change", () => {
          if (box.checked) ticked.rows.set(key, row);
          else ticked.rows.delete(key);
          drawTicks();
        });
        // The cell around the box ticks it too, and never opens the row.
        cell.addEventListener("click", (event) => {
          if (event.target === cell && !box.disabled) box.click();
        });
        cell.append(box);
        return cell;
      },
      focused(inside) {
        const active = document.activeElement;
        if (!active || !inside.contains(active) || !active.matches("input.table-tick, input.table-tick-all")) return null;
        return active.classList.contains("table-tick-all") ? { all: true } : { key: active.tickKey };
      },
      refocus(inside, was) {
        if (!was) return;
        const box = [...inside.querySelectorAll("input.table-tick, input.table-tick-all")]
          .find((item) => (was.all ? item.classList.contains("table-tick-all") : item.tickKey === was.key));
        box?.focus();
      },
    };
  }

  draw();
  if (id) chosenColumns(id).then((keys) => { if (keys) { state.keys = keys; draw(); } });
  return {
    draw(next) {
      loading = next === null || next === undefined;
      rows    = next ?? [];
      draw();
    },
    shown: () => filtered(),
  };
}
