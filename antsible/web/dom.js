// Building and updating page elements without disturbing what is already there.

// =============================================================================
// Constants
// =============================================================================

const FLASH_CLASS = "flash";


// =============================================================================
// Building
// =============================================================================

// Task output is untrusted, so text only ever reaches the page through textContent.
export function element(tag, className = "", text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

export function hostButton(host, className = "host") {
  const button = element("button", className, host);
  button.dataset.host = host;
  button.title        = `Show only ${host}`;
  return button;
}

// Numbers and units are joined by a space that does not break.
export function formatSeconds(seconds) {
  const unit = (value, name) => `${value}\u00a0${name}`;
  if (seconds < 0.1)  return unit("<0.1", "s");
  if (seconds < 60)   return unit(seconds.toFixed(1), "s");
  if (seconds < 3600) return `${unit(Math.floor(seconds / 60), "min")} ${unit(Math.floor(seconds % 60), "s")}`;
  return `${unit(Math.floor(seconds / 3600), "h")} ${unit(Math.floor((seconds % 3600) / 60), "min")}`;
}


// =============================================================================
// Updating
// =============================================================================

export function setText(node, text) {
  if (node.textContent !== text) node.textContent = text;
}

export function setClass(node, className) {
  if (node.className !== className) node.className = className;
}

// Make a parent's children match a list of keys, reusing the element for each key. Elements
// that stay are never rebuilt, so focus, scrolling, and animations are left alone. Children
// marked ``data-fixed`` belong to someone else and are left where they are.
export function syncChildren(parent, keys, create, update) {
  const existing = new Map([...parent.children].filter((node) => !("fixed" in node.dataset))
                                                .map((node) => [node.dataset.key, node]));
  const wanted   = new Set(keys);
  for (const [key, node] of existing) {
    if (!wanted.has(key)) node.remove();
  }

  let position = parent.firstElementChild;
  for (const key of keys) {
    const node = existing.get(key) ?? create(key);
    node.dataset.key = key;
    if (node === position) position = position.nextElementSibling;
    else                   parent.insertBefore(node, position);
    update(node, key);
  }
}

export function flash(node) {
  node.classList.remove(FLASH_CLASS);
  requestAnimationFrame(() => node.classList.add(FLASH_CLASS));
}


// =============================================================================
// Page parts
// =============================================================================

// A page's elements by id, as an object: ``parts(["count", "list"]).count``.
export function pageParts(ids) {
  return Object.fromEntries(ids.map((id) => [id, document.getElementById(id)]));
}

// A term and its value in a ``dl`` list; nothing when every value is empty. Values are text or
// nodes.
export function addFact(list, term, ...values) {
  if (!values.length || values.every((value) => value === undefined || value === null || value === "")) return;
  const holder = element("dd");
  holder.append(...values.filter((value) => value !== undefined && value !== null));
  list.append(element("dt", "", term), holder);
}

// Fill a select with options: each a value, or a [value, label] pair.
export function fillOptions(select, choices) {
  select.replaceChildren(...choices.map((choice) => {
    const [value, label] = Array.isArray(choice) ? choice : [choice, choice];
    const option = element("option", "", label);
    option.value = value;
    return option;
  }));
  return select;
}

// A line that says something, shown only while it has something to say.
export function say(node, text) {
  node.hidden = !text;
  setText(node, text ?? "");
}

// A link with its text, address and, when given, a tooltip.
export function linkTo(text, address, title = "") {
  const node = element("a", "", text);
  node.href  = address;
  if (title) node.title = title;
  return node;
}

// A small "Help" link to the Guide section that explains what to do.
export function helpLink(address, title = "What to do, in the Guide") {
  const link = element("a", "help-link", "Help");
  link.href  = address.startsWith("guide.html") ? address : `guide.html#${address}`;
  link.title = title;
  return link;
}

// A refusal from the server: its message, and a Help link when the Guide explains what to do.
export function sayProblem(node, body, fallback = "That did not work.") {
  node.hidden = false;
  const text = body?.error ?? fallback;
  node.replaceChildren(text, ...(body?.help ? [" ", helpLink(body.help)] : []),
                       ...(body?.sign_in_again ? [" ", signInAgainLink()] : []));
}

// Sign in again in a new tab, so what is being changed here stays; then try again here.
export function signInAgainLink() {
  const link  = element("a", "", "Sign in again");
  link.href   = "login.html";
  link.target = "_blank";
  link.rel    = "noopener";
  link.title  = "Opens in a new tab, so your changes here stay. Then try again here.";
  return link;
}

// An empty state: what is missing, and a Help link to the Guide section on making one.
export function emptyState(text, guide, className = "empty") {
  const note = element("p", className, text);
  if (guide) note.append(" ", helpLink(guide, "How to make one, in the Guide"));
  return note;
}

// Pop-ups and menus that close on a click outside them or on Escape. One pair of listeners
// serves them all, and one whose part has left the page is forgotten, so lists redrawn every
// What stands where something is being fetched: a small ant marching on the spot. Never the
// word "Loading"; the ant is the product's own sign that work is under way. Its words are for
// screen readers.
export function marchingAnt(words = "Fetching") {
  const holder = element("span", "marching walking");
  holder.setAttribute("role", "status");
  holder.setAttribute("aria-label", words);
  holder.append(element("span", "ant"));
  return holder;
}

// few seconds never pile listeners up.
const closers = new Set();

function closeOutside(event) {
  for (const entry of [...closers]) {
    if (!entry.inside.isConnected) closers.delete(entry);
    else if (event.type === "click" ? !entry.inside.contains(event.target) : event.key === "Escape") entry.close();
  }
}

export function closeOnOutside(inside, close) {
  if (typeof document === "undefined") return;
  if (!closers.size) {
    document.addEventListener("click", closeOutside);
    document.addEventListener("keydown", closeOutside);
  }
  closers.add({ inside, close });
}


// =============================================================================
// Trimming
// =============================================================================

// Spaces at either end of a one-line text box are taken off when it is left, on every page: in
// a name, a path, an address or a pattern they are never meant, and some (a repository's name,
// a file name) would be refused for them. The box's own listeners hear an input and a change
// event, so a form's copy of the value is trimmed too. Passwords, and boxes marked
// data-keep-spaces (a survey's answers), are left exactly as typed.
const TRIMMED_TYPES = new Set(["", "text", "search", "url", "email"]);

export function trimBox(box) {
  const trimmed = box.value.trim();
  if (trimmed === box.value) return;
  box.value = trimmed;
  box.dispatchEvent(new Event("input", { bubbles: true }));
  box.dispatchEvent(new Event("change", { bubbles: true }));
}

if (typeof document !== "undefined" && document.addEventListener) {
  document.addEventListener("focusout", (event) => {
    const box = event.target;
    if (box instanceof HTMLInputElement && TRIMMED_TYPES.has(box.getAttribute("type") ?? "")
        && !("keepSpaces" in box.dataset)) trimBox(box);
  }, true);
}
