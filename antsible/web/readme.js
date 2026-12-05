// A playbook's readme, on its page in Projects and on its template's page on Launch: the Markdown
// beside it with its name (site.yml → site.md), or else its folder's README.md. Shown with the
// Guide's renderer, short until opened; changed in the editor where the project's files are a
// folder on the server (api/playbook gives it, with whether it may be written and why not).

// =============================================================================
// Imports
// =============================================================================

import { element } from "./dom.js";
import { openEditor } from "./editor.js";
import { renderMarkdown } from "./markdown.js";


// =============================================================================
// Constants
// =============================================================================

// What a new readme starts as.
const STARTER = "# What this playbook does\n\nWhat it changes, what it needs, and how to run it safely.\n";


// =============================================================================
// Helpers
// =============================================================================

// Links in a readme: to the web (https) or within it (#…); others (a path in the repository)
// would point into Antsible itself, so they lead nowhere.
export function readmeLink(address) {
  return /^https:\/\//i.test(address) || address.startsWith("#") ? address : "#";
}


// =============================================================================
// Core logic
// =============================================================================

// The readme's Markdown as nodes, in the Guide's renderer (links to the web or within the page).
export function readmeContent(text) {
  return renderMarkdown(text, { link: readmeLink });
}

// The readme ``found`` (api/playbook's ``readme``) as a block, or null when there is none and it
// cannot be written. ``edit()`` opens the editor.
export function readmeBlock(found, edit) {
  if (!found || (found.kind === "new" && !found.writable)) return null;
  const block = element("section", "playbook-readme");
  const head  = element("div", "playbook-readme-head");
  const title = element("h3", "section-title grow", found.kind === "folder" ? "Readme of its folder" : "Readme");
  const where = element("span", "small muted mono", found.kind === "new" ? "" : found.path);
  head.append(title, where);
  if (found.writable) {
    const button = element("button", "button small-button", found.kind === "new" ? "Add a readme" : "Edit readme");
    button.type  = "button";
    button.title = found.kind === "new" ? `Write ${found.path} beside the playbook` : `Change ${found.path}`;
    button.addEventListener("click", edit);
    head.append(button);
  } else if (found.why) {
    where.title = found.why;
  }
  block.append(head);
  if (found.kind === "new") return block;
  // Short until opened: a long readme does not push the page's own content away.
  const body = element("div", "playbook-readme-body folded");
  body.append(...renderMarkdown(found.text, { link: readmeLink }));
  const more = element("button", "button small-button playbook-readme-more", "Show all");
  more.type  = "button";
  more.addEventListener("click", () => {
    const folded = body.classList.toggle("folded");
    more.textContent = folded ? "Show all" : "Show less";
  });
  block.append(body, more);
  // Only offer Show all when there is more than the folded part shows.
  requestAnimationFrame(() => { more.hidden = body.scrollHeight <= body.clientHeight + 4; });
  return block;
}

// The readme in the editor, in ``container``; ``ask`` names the playbook ({project, repository,
// path}); ``done(saved)`` when it closes.
export function editReadme(container, organization, ask, found, done) {
  const file = { path: found.path, text: found.kind === "new" ? "" : found.text, base: found.base };
  openEditor(container, organization, file, done, found.kind === "new" ? STARTER : null, null, {
    endpoints: { check: "api/playbook/readme/check", save: "api/playbook/readme/save", extra: ask },
  });
}
