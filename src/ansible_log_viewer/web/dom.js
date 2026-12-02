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

export function formatSeconds(seconds) {
  if (seconds < 60)   return `${seconds.toFixed(1)}s`;
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m ${Math.floor(seconds % 60)}s`;
  return `${Math.floor(seconds / 3600)}h ${Math.floor((seconds % 3600) / 60)}m`;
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
// that stay are never rebuilt, so focus, scrolling, and animations are left alone.
export function syncChildren(parent, keys, create, update) {
  const existing = new Map([...parent.children].map((node) => [node.dataset.key, node]));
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
