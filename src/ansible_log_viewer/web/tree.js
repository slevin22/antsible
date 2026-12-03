// Folders that fold, for any page's list: things are placed by a path of folder names, each
// folder shows how many things it holds, folding is remembered per page, and searching opens
// every folder that holds a match without changing what is remembered. Pages that move things
// between folders pass drag-and-drop handlers.

// =============================================================================
// Imports
// =============================================================================

import { element } from "./dom.js";


// =============================================================================
// Constants
// =============================================================================

const JOIN = "\u001f";


// =============================================================================
// Helpers
// =============================================================================

function readClosed(storage) {
  try {
    return new Set(JSON.parse(localStorage.getItem(storage) ?? "[]"));
  } catch {
    return new Set();
  }
}

function rememberClosed(storage, closed) {
  try {
    localStorage.setItem(storage, JSON.stringify([...closed]));
  } catch {
    // Folding is a convenience; without storage it is simply not remembered.
  }
}


// =============================================================================
// Core logic
// =============================================================================

// A tree of folders from things and the path each sits at. ``folderData(path)`` gives a new
// folder's own data (its project and groups, say); ``empty`` paths make folders with nothing in.
export function treeOf(items, pathOf, { folderData = () => ({}), empty = [] } = {}) {
  const root = { folders: new Map(), items: [], path: [] };
  const into = (path) => {
    let place = root;
    for (const [index, part] of path.entries()) {
      if (!place.folders.has(part)) {
        const inner = path.slice(0, index + 1);
        place.folders.set(part, { folders: new Map(), items: [], path: inner, ...folderData(inner) });
      }
      place = place.folders.get(part);
    }
    return place;
  };
  for (const path of empty) into(path);
  for (const item of items) {
    const paths = pathOf(item);
    for (const [path, placed] of Array.isArray(paths[0]) ? paths : [[paths, item]]) into(path).items.push(placed);
  }
  return root;
}

export function countIn(folder) {
  return folder.items.length + [...folder.folders.values()].reduce((sum, inner) => sum + countIn(inner), 0);
}

// Draw ``root``'s folders and things as nodes. ``row(item)`` draws a thing. Options: ``storage``
// (where folding is remembered), ``searching``, ``emptyText`` for a folder with nothing in it,
// ``drag`` ({start(item, event), end(), accepts(folder), drop(folder, event)}) to move things,
// and ``empty(folder)`` for more than the text in a folder with nothing in it.
export function drawTree(root, row, { storage = "", searching = false, emptyText = "Nothing here yet.", drag = null, empty = null } = {}) {
  const closed = storage ? readClosed(storage) : new Set();

  function dropTarget(node, folder) {
    node.addEventListener("dragover", (event) => {
      if (!drag.accepts(folder)) return;
      event.preventDefault();
      event.dataTransfer.dropEffect = event.ctrlKey || event.altKey ? "link" : "move";
      node.classList.add("drop-here");
    });
    node.addEventListener("dragleave", () => node.classList.remove("drop-here"));
    node.addEventListener("drop", (event) => {
      event.preventDefault();
      event.stopPropagation();
      node.classList.remove("drop-here");
      if (drag.accepts(folder)) drag.drop(folder, event);
    });
  }

  function draw(folder) {
    const nodes = [];
    for (const [name, inner] of folder.folders) {
      const key     = inner.path.join(JOIN);
      const details = element("details", "tree-group");
      details.open  = searching || !closed.has(key);
      const summary = element("summary");
      const count   = countIn(inner);
      summary.title = `${inner.path.join(" / ")}: ${count} inside`;
      summary.append(element("span", "tree-name", name), element("span", "small muted", String(count)));
      const body = element("div", "tree-body");
      body.append(...draw(inner));
      if (!body.childElementCount) {
        const note = element("p", "small muted tree-empty", emptyText);
        const more = empty?.(inner);
        if (more) note.append(" ", more);
        body.append(note);
      }
      details.append(summary, body);
      details.addEventListener("toggle", () => {
        if (searching || !storage) return;
        if (details.open) closed.delete(key);
        else closed.add(key);
        rememberClosed(storage, closed);
      });
      if (drag) {
        dropTarget(summary, inner);
        dropTarget(body, inner);
      }
      nodes.push(details);
    }
    return [...nodes, ...folder.items.map((item) => {
      const node = row(item);
      if (drag) {
        node.draggable = true;
        node.addEventListener("dragstart", (event) => {
          event.dataTransfer.effectAllowed = "linkMove";
          event.dataTransfer.setData("text/plain", node.textContent);
          drag.start(item, event);
        });
        node.addEventListener("dragend", () => drag.end());
      }
      return node;
    })];
  }
  return draw(root);
}
