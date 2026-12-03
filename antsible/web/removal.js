// Deleting a thing made in Antsible: its file, or the folder it lives in with everything in it,
// removed through the same review as any change. The review lists every file that goes and
// refuses while something else still uses the thing (a template naming an inventory, say).

// =============================================================================
// Imports
// =============================================================================

import { element }        from "./dom.js";
import { reviewFiles }    from "./filereview.js";
import { inOrganization } from "./orgs.js";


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

// The page's Delete… button for ``what`` ("the template Deploy web").
export function deleteButton(what) {
  const button = element("button", "button", "Delete…");
  button.type  = "button";
  button.title = `Delete ${what}: shows what would be removed first`;
  return button;
}

// Review deleting ``what`` in ``container``: ``file`` is its file (or give ``removed`` and
// ``wanted`` for a thing that shares a file). ``back()`` keeps it; ``done(true)`` follows.
// ``before()`` runs once the person confirms, before the files go; text it returns stops it.
export function reviewRemoval(container, organization, { what, file, removed, folders, wanted = [], back, done, note = "",
                                                         before = null }) {
  const parts = file ? removalOf(file) : { folders: folders ?? [], removed: removed ?? [] };
  return reviewFiles(container, organization, {
    wanted, ...parts, back, done, before, saveText: `Delete ${what}`,
    textAddress: `config.html${inOrganization("", organization)}#${encodeURIComponent(file ?? parts.removed[0] ?? "")}`,
    intro: `Deleting ${what} changes the config as shown below. ${note}With config history on, Git keeps the old versions.`,
  });
}
