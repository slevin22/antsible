// The roles a playbook loads, beside its editor on Launch and on its page in Projects: each role's
// files in the repository, how many of the project's playbooks load it, and a way to open a file
// and change it in the same editor (where the project's files are a folder on the server; only
// read otherwise). A role that is not in the repository (from a collection, or a name only known
// when it runs) is listed as such. api/playbook gives the list; api/playbook/role-file a file.

// =============================================================================
// Imports
// =============================================================================

import { element } from "./dom.js";
import { openEditor } from "./editor.js";
import { backBar } from "./forms.js";
import { plural } from "./format.js";
import { fetchJson } from "./session.js";
import { inOrganization } from "./orgs.js";


// =============================================================================
// Helpers
// =============================================================================

// How a role is used, in words: by how many playbooks, or that it is not in the project.
export function roleUse(role) {
  if (!role.path) return "not in this project";
  return `used by ${plural(role.used_by, "playbook")}`;
}

// A role's files as shown under it: the part after the role's folder (tasks/main.yml).
export function roleFileName(role, file) {
  return file.path.startsWith(`${role.path}/`) ? file.path.slice(role.path.length + 1) : file.path;
}


// =============================================================================
// Core logic
// =============================================================================

// ``roles`` (api/playbook's ``roles``) as a block, or null when the playbook loads none.
// ``open(path)`` opens one of a role's files.
export function rolesBlock(roles, open) {
  if (!roles?.length) return null;
  const block = element("section", "playbook-roles");
  block.append(element("h3", "section-title", "Roles it loads"));
  for (const role of roles) {
    const item = element("details", "playbook-role");
    const head = element("summary", "playbook-role-head");
    head.append(element("span", "mono", role.name), element("span", "small muted", roleUse(role)));
    item.append(head);
    if (!role.path) {
      head.title = "From a collection, named by a variable, or missing: its files are not in this repository";
      item.classList.add("outside");
    } else if (!role.files.length) {
      item.append(element("p", "small muted", "It has no files to show."));
    } else {
      const list = element("ul", "playbook-role-files");
      for (const file of role.files) {
        const row = element("li");
        if (file.editable) {
          const button = element("button", "link-button-plain mono", roleFileName(role, file));
          button.type  = "button";
          button.title = `Open ${file.path}`;
          button.addEventListener("click", () => open(file.path));
          row.append(button);
        } else {
          const name = element("span", "mono muted", roleFileName(role, file));
          name.title = "Not a text file, or too large to open here";
          row.append(name);
        }
        list.append(row);
      }
      item.append(list);
    }
    block.append(item);
  }
  return block;
}

// One role file in ``container``: in the editor when this person may change it, else its text
// with the reason. ``ask`` names the playbook ({project, repository, path}); ``done(saved)``.
export async function openRoleFile(container, organization, ask, path, done) {
  const query = new URLSearchParams({ ...ask, file: path });
  let found;
  try {
    found = await fetchJson(inOrganization(`api/playbook/role-file?${query}`, organization));
  } catch (error) {
    container.replaceChildren(backBar(() => done(false), "Back", "‹ Back"),
                              element("p", "small", error.message));
    return;
  }
  if (found.writable) {
    openEditor(container, organization, { path: found.file, text: found.text, base: found.base }, done, null, null, {
      endpoints: { check: "api/playbook/role-file/check", save: "api/playbook/role-file/save",
                   extra: { ...ask, file: found.file } },
    });
    return;
  }
  const text = element("pre", "code playbook-role-text");
  text.textContent = found.text;
  container.replaceChildren(backBar(() => done(false), "Back", "‹ Back"), element("h3", "mono", found.file),
                            element("p", "small muted", found.why || "This file cannot be changed here."), text);
}
