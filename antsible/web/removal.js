// Deleting a thing made in Antsible: its file, or the folder it lives in with everything in it,
// removed through the same review as any change. The review lists every file that goes and
// refuses while something else still uses the thing (a template naming an inventory, say).

// =============================================================================
// Imports
// =============================================================================

import { confirmAction }  from "./confirm.js";
import { element }        from "./dom.js";
import { readFile, reviewFiles } from "./filereview.js";
import { plural }         from "./format.js";
import { inOrganization } from "./orgs.js";
import { send }           from "./session.js";
import { usedByProblems } from "./usedby.js";


// =============================================================================
// Constants
// =============================================================================

// A thing whose file has one of these names lives in a folder of its own, removed whole.
const OWN_FOLDER = /\/(?:project|template|workflow|schedule|inventory)\.ya?ml$/;


// =============================================================================
// Core logic
// =============================================================================

// What deleting the thing in ``file`` removes: its folder, or the file alone.
export function removalOf(file) {
  return OWN_FOLDER.test(file) ? { folders: [file.replace(/[^/]+$/, "")], removed: [] } : { folders: [], removed: [file] };
}

// The page's Delete button for ``what`` ("the template Deploy web").
export function deleteButton(what) {
  const button = element("button", "button", "Delete");
  button.type  = "button";
  button.title = `Delete ${what}: shows what would be removed first`;
  return button;
}

// Review deleting ``what`` in ``container``: ``file`` is its file (or give ``removed`` and
// ``wanted`` for a thing that shares a file). ``back()`` keeps it; ``done(true)`` follows.
// ``before()`` runs once the person confirms, before the files go; text it returns stops it.
// ``name`` is the thing's own name where its file does not give it (a credential in
// credentials.yml): what a check says still uses it is listed under it, with links.
export function reviewRemoval(container, organization, { what, file, removed, folders, wanted = [], back, done, note = "",
                                                         before = null, name = "" }) {
  const parts = file ? removalOf(file) : { folders: folders ?? [], removed: removed ?? [] };
  const usedBy = [{ name: what.charAt(0).toUpperCase() + what.slice(1), file, keys: name ? [name] : [] }];
  return reviewFiles(container, organization, {
    wanted, ...parts, back, done, before, usedBy, saveText: `Delete ${what}`,
    textAddress: `config.html${inOrganization("", organization)}#${encodeURIComponent(file ?? parts.removed[0] ?? "")}`,
    intro: `Deleting ${what} changes the config as shown below. ${note}With config history on, Git keeps the old versions.`,
  });
}

// Deleting several things at once, from a table's ticked rows: ``items`` are
// [{ name, file }] (or ``removed``, ``folders`` and ``wanted`` for a thing that shares a file;
// entries changing one shared file are given as a function of its text, applied in turn).
// The whole change is checked first: while anything still uses one of them, that is shown and
// nothing is saved. Otherwise one confirmation lists each with the files that go with it.
// ``before()`` runs once the person confirms; text it returns stops it. Resolves
// { deleted, refused } for the page's status line: ``deleted`` how many went, ``refused`` why
// none did (empty when the person kept them).
export async function removeMany(organization, { items, noun, nouns, note = "", before = null }) {
  const folders = [], removed = [], edits = new Map();
  const parts = items.map((item) => {
    const own = item.file ? removalOf(item.file) : { folders: item.folders ?? [], removed: item.removed ?? [] };
    folders.push(...own.folders);
    removed.push(...own.removed);
    for (const [path, change] of item.wanted ?? []) edits.set(path, [...(edits.get(path) ?? []), change]);
    return { ...own, shared: [...(item.wanted ?? [])].map(([path]) => path) };
  });
  const remove = [];
  for (const path of new Set(removed)) remove.push({ path, base: (await readFile(organization, path))?.base ?? "" });
  const files = [];
  for (const [path, changes] of edits) {
    const current = await readFile(organization, path);
    files.push({ path, base: current?.base ?? "", text: changes.reduce((text, change) => change(text), current?.text ?? "") });
  }
  const remove_folders = [...new Set(folders)].map((path) => ({ path }));
  const body = { org: organization, files, remove, remove_folders };
  const checked = await send("api/config/check-many", body);
  const many = plural(items.length, noun, nouns);
  if (!checked.ok || checked.body.problems.length) {
    const found = checked.ok ? checked.body.problems : [{ file: "", line: 0, message: checked.body.error ?? "It could not be checked." }];
    const detail = element("div");
    detail.append(element("p", "small muted", `Nothing was deleted. ${checked.ok ? "Something still uses them; change these first (each opens its page), or untick what they name:" : ""}`),
                  usedByProblems(found, items, organization));
    await confirmAction(`The ${many} could not be deleted`, detail, null, "Close", false);
    return { deleted: 0, refused: checked.ok ? `Nothing was deleted: ${plural(found.length, "problem")} (still in use).` : found[0].message };
  }
  const going = checked.body.removing ?? [];
  const list = element("ul", "small removal-list");
  items.forEach((item, index) => {
    const line = element("li");
    const own  = parts[index];
    const inside = going.filter((path) => own.folders.some((folder) => path.startsWith(folder)));
    const with_ = [...inside, ...own.removed].map((path) => path.replace(/^orgs\/[^/]+\//, ""));
    line.append(element("strong", "", item.name));
    if (with_.length) line.append(element("span", "muted", ` with ${plural(with_.length, "file")}: `), element("span", "mono", with_.join(", ")));
    if (own.shared.length) line.append(element("span", "muted", ` (its entry in ${own.shared.map((path) => path.replace(/^orgs\/[^/]+\//, "")).join(", ")})`));
    list.append(line);
  });
  const detail = element("div");
  detail.append(list, element("p", "small muted", `${note}With config history on, Git keeps the old versions; otherwise this cannot be undone.`));
  if (!await confirmAction(`Delete ${many}?`, detail, `Delete ${many}`, "Keep them")) return { deleted: 0, refused: "" };
  const stopped = before ? await before() : "";
  if (stopped) return { deleted: 0, refused: stopped };
  const saved = await send("api/config/save-many", body);
  if (saved.ok) return { deleted: items.length, refused: "" };
  return { deleted: 0, refused: saved.body.error ?? `The server said ${saved.status}.` };
}

// A bulk action's outcome in words: what went, and what was left out and why.
export function bulkOutcome(done, word, skipped = []) {
  const left = skipped.filter(([count]) => count).map(([count, why]) => `${count} ${why}`);
  return [done, left.length ? `Left out: ${left.join("; ")}.` : ""].filter(Boolean).join(" ") || `No ${word} changed.`;
}
