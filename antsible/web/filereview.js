// Reviewing changes to several config files at once: each file's difference, checked together
// against the whole config, then saved together. Used for things split into .d folders.

// =============================================================================
// Imports
// =============================================================================

import { element, sayProblem, setText } from "./dom.js";
import { diffFold, opensDiff, summaryList } from "./changesummary.js";
import { colourLines, lineDiff }   from "./editor.js";
import { inOrganization }          from "./orgs.js";
import { send }                    from "./session.js";
import { plural }                  from "./format.js";
import { usedByProblems }          from "./usedby.js";


// =============================================================================
// Helpers
// =============================================================================

export async function readFile(organization, path) {
  const response = await fetch(inOrganization(`api/config/file?path=${encodeURIComponent(path)}`, organization));
  return response.ok ? response.json() : null;
}

// The files directly inside ``folder``/``part``/ in the config listing.
export async function piecesIn(organization, folder, part) {
  const listing = await fetch(inOrganization("api/config", organization)).then((reply) => reply.json());
  return listing.files.map((item) => item.path)
    .filter((path) => path.startsWith(`${folder}${part}/`) && !path.slice(folder.length + part.length + 1).includes("/"));
}

export const pieceName = (path) => path.split("/").pop().replace(/\.ya?ml$/, "").replace(/^\d+[-_ ]/, "");


// =============================================================================
// Core logic
// =============================================================================

// Show the changes from ``wanted`` (path → new text) and ``removed`` (paths) in ``container``.
// ``back()`` returns to the form; ``done(true)`` follows a save. ``textAddress`` opens the files.
// ``folders`` are removed whole, with every file in them; ``intro`` says what the change is.
//
// ``usedBy`` ([{ name, file, keys }], when deleting): problems naming those things are shown as
// what still uses each, linked to its page (usedby.js).
//
// With ``direct`` (a form's Save), the change is checked and, when it has no problem, saved at
// once: nothing is shown, and ``done(true)`` follows. Only a change with a problem (or one
// that could not be saved) opens this review, which then says why. Reviewing first stays one
// click away on every form (Review the change), which calls this without ``direct``.
export async function reviewFiles(container, organization, { wanted, removed = [], folders = [], focus, back, done,
                                                             textAddress, intro = "", saveText = "", before = null,
                                                             edit = null, direct = false, usedBy = null }) {
  const files = [], remove = [], shown = [];
  for (const [path, text] of wanted) {
    const current = await readFile(organization, path);
    if (current?.text === text) continue;
    files.push({ path, text, base: current?.base ?? "" });
    shown.push({ path, before: current?.text ?? "", after: text });
  }
  for (const path of removed) {
    const current = await readFile(organization, path);
    remove.push({ path, base: current?.base ?? "" });
    shown.push({ path, before: current?.text ?? "", after: "" });
  }
  const remove_folders = folders.map((path) => ({ path }));
  if (direct) {
    if (!files.length && !remove.length && !folders.length) {
      done(true);
      return;
    }
    const checked = await send("api/config/check-many", { org: organization, files, remove, remove_folders, focus });
    if (checked.ok && !checked.body.problems.length && !(before && await before())) {
      const saved = await send("api/config/save-many", { org: organization, files, remove, remove_folders });
      if (saved.ok) {
        done(true);
        return;
      }
    }
    // Something stands in the way: the review below shows the change and says what.
  }
  const status = element("p", "small muted", "Checking…");
  const list   = element("div", "split-review");
  for (const item of shown) {
    const block = element("section", "split-file");
    const kind  = item.after ? (item.before ? "changes" : "new") : "removed";
    const head  = element("h3");
    head.append(element("span", `tag ${kind}`, { changes: "Changes", new: "New", removed: "Removed" }[kind]),
                element("span", "", item.path.replace(/^orgs\/[^/]+\/projects\//, "")));
    head.title = item.path;
    const lines = lineDiff(item.before, item.after).filter((line) => line.text !== "" || line.kind !== "same");
    const rows = lines.map((line) => {
      const row = element("div", `diff-line ${line.kind}`, { added: "+ ", removed: "- ", same: "  ", note: "" }[line.kind]);
      row.append(...(line.kind === "note" ? [line.text] : colourLines(line.text)));
      return row;
    });
    block.dataset.path = item.path;
    block.append(head, ...rows);
    list.append(block);
  }
  const confirm = element("button", "button-primary", saveText || "Save");
  const backButton = element("button", "button", "Back to the form");
  // Edit as text: in this panel's editor when there is one file to edit, else on Configurations.
  const text    = element(edit ? "button" : "a", "button", "Edit as text");
  if (edit) {
    text.type = "button";
    text.addEventListener("click", edit);
  } else {
    text.href  = textAddress;
    text.title = "Open the files in the code editor instead of the form";
  }
  const actions = element("div", "form-actions");
  actions.append(confirm, backButton, text);
  const problems = element("div", "editor-problems");
  // The actions sit directly under what they confirm, above the files' lines.
  container.replaceChildren(...(intro ? [element("p", "", intro)] : []), status, problems, actions, list);
  setText(backButton, intro ? "Keep it" : "Back to the form");
  backButton.addEventListener("click", back);
  if (!files.length && !remove.length && !folders.length) {
    status.textContent = "Nothing has changed.";
    confirm.disabled = true;
    return;
  }
  const checked = await send("api/config/check-many", { org: organization, files, remove, remove_folders, focus });
  // A folder removed whole lists its files, by name only.
  if (checked.ok && checked.body.removing?.length) {
    const block = element("section", "split-file");
    const head  = element("h3");
    head.append(element("span", "tag removed", "Removed"), element("span", "", folders.join(", ")));
    const names = element("ul", "small mono removed-files");
    names.append(...checked.body.removing.map((path) => element("li", "", path.replace(/^orgs\/[^/]+\//, ""))));
    block.append(head, names);
    list.append(block);
    shown.push(...checked.body.removing);
  }
  // Each file's change in words first, its lines folded under it.
  const open = await opensDiff();
  for (const block of list.querySelectorAll(".split-file[data-path]")) {
    const words = summaryList(checked.ok ? checked.body.summaries?.[block.dataset.path] : null);
    if (!words) continue;
    const rows = [...block.querySelectorAll(":scope > .diff-line")];
    block.append(words, diffFold(rows, open));
  }
  const found = checked.ok ? checked.body.problems : [{ file: "", line: 0, message: checked.body.error ?? "It could not be checked." }];
  status.textContent = intro
    ? (found.length ? `It is still in use, so it would not be deleted. Change these first (${plural(found.length, "problem")}):`
                    : [remove.length + (checked.body.removing?.length ?? 0) ? `${plural(remove.length + (checked.body.removing?.length ?? 0), "file")} would be removed` : "",
                       files.length ? `${plural(files.length, "file")} would change` : ""].filter(Boolean).join("; ") + ".")
    : found.length ? `${plural(found.length, "problem")}; it would not be saved.`
                   : `${plural(shown.length, "file")} change. Antsible would load this.`;
  status.className = `small ${found.length ? "failed" : "muted"}`;
  // Deleting: what still uses the thing, each linked to its page.
  problems.replaceChildren(...(usedBy && found.length ? [usedByProblems(found, usedBy, organization)]
    : found.map((item) => element("div", "code-problem", `${item.file}, line ${item.line}: ${item.message}`))));
  confirm.disabled = Boolean(found.length);
  confirm.addEventListener("click", async () => {
    confirm.disabled = true;
    // Something to do first (a credential's secret removed while the credential still exists); it says
    // why when it cannot.
    const refused = before ? await before() : "";
    if (refused) {
      confirm.disabled = false;
      status.textContent = refused;
      status.className = "small failed";
      return;
    }
    const saved = await send("api/config/save-many", { org: organization, files, remove, remove_folders });
    if (saved.ok) {
      done(true);
      return;
    }
    confirm.disabled = false;
    sayProblem(status, saved.body, `The server said ${saved.status}.`);
    status.className = "small failed";
  });
}
