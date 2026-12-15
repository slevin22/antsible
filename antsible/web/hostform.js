// The host panel's form: one host's name, groups and own variables, in a folder of the
// inventory's own. It writes the same files as the hosts editor, through the same review, so a
// change made here and one made there never disagree.

// =============================================================================
// Imports
// =============================================================================

import { element, marchingAnt, setText }   from "./dom.js";
import { input, labelled }                  from "./forms.js";
import { reviewFiles }                      from "./filereview.js";
import { changedFiles, fitsGroup, GROUP, loadHostsModel, NAME, variableRows } from "./hostseditor.js";
import { inOrganization }                   from "./orgs.js";
import { pickMany }                         from "./pickmany.js";
import { toYaml }                           from "./yamlout.js";


// =============================================================================
// Constants
// =============================================================================

// A files source naming one file (groups.yml, say) holds hosts the Groups editor adds; only a
// folder of hosts is edited here.
const ONE_FILE = /\.(ya?ml|json|ini|toml)$/i;


// =============================================================================
// Helpers
// =============================================================================

// The source whose folder a host came from and which may be changed here, or null. ``place``
// is one of the host's entries from api/hosts; ``inventories`` the listing. Only an inventory's
// own folders qualify, and only for those who may edit that inventory. A host with no sources
// named is in an inventory of one source.
export function editableSource(place, inventories) {
  const inventory = inventories.find((item) => item.slug === place.slug);
  if (!inventory?.can_edit) return null;
  const named = place.sources ?? [];
  return inventory.sources.find((source) => source.kind === "files" && !ONE_FILE.test(source.files)
    && (!named.length || named.includes(source.name))) ?? null;
}

// Apply the form's answers to ``model`` for the host once called ``before``: its new name, its
// groups (a group not yet here is made, empty) and its own variables. Variables that were
// written inline in hosts.yml stay there; new ones go to host_vars/. Returns what stands in
// the way, or "" once applied.
export function applyHostChange(model, before, { name, groups, vars }) {
  const host = model.hosts.find((item) => item.name === before && item.listed);
  if (!host) return `${before} is not in hosts.yml any more. Close this and choose it again.`;
  if (!NAME.test(name)) return `“${name || "(empty)"}” is not a host name.`;
  if (name !== before && model.hosts.some((item) => item.name === name)) return `There is already a host called ${name} here.`;
  const unfit = groups.find((group) => !GROUP.test(group));
  if (unfit) return `“${unfit}” is not a group name: letters, digits and _, not starting with a digit.`;
  host.name   = name;
  host.groups = [...groups];
  host.vars   = { ...vars };
  for (const group of groups) {
    if (!model.groups.some((item) => item.name === group)) model.groups.push({ name: group, children: [], vars: {} });
  }
  return "";
}

// A host that only a dynamic source lists keeps its name and groups there; its own variables
// are all that can change, in host_vars/<name>.yml, which Ansible reads for any host.
export function hostVarsFiles(model, name, vars) {
  const path = `${model.files.folder}/host_vars/${name}.yml`;
  if (Object.keys(vars).length) return { wanted: new Map([[path, `${toYaml(vars)}\n`]]), removed: [] };
  return { wanted: new Map(), removed: name in model.files.host_vars ? [path] : [] };
}

function button(text, className = "button") {
  const made = element("button", className, text);
  made.type  = "button";
  return made;
}


// =============================================================================
// Core logic
// =============================================================================

// Draw the form for ``hostName`` in ``container``. ``inventory`` is the listing's entry and
// ``source`` the folder source the host came from (editableSource). ``done(saved, name)``
// follows Save or Cancel, with the host's name as saved.
export async function openHostForm(container, organization, inventory, source, hostName, done) {
  container.replaceChildren(marchingAnt("Reading its files"));
  const quit = button("Cancel");
  quit.addEventListener("click", () => done(false, hostName));
  const model = await loadHostsModel(organization, inventory, source.name);
  if (model.why) {
    const actions = element("div", "form-actions");
    actions.append(quit);
    container.replaceChildren(element("p", "small failed", model.why), actions);
    return;
  }

  const found  = model.hosts.find((host) => host.name === hostName);
  const listed = found?.listed ?? false;
  const vars   = { ...(found?.vars ?? {}) };
  let groups   = [...(found?.groups ?? [])];

  const nameBox = input(hostName, "web01");
  const groupBox = pickMany({
    options: model.groups.map((group) => group.name), chosen: groups, change: (list) => { groups = list; },
    label: `Groups of ${hostName}`, placeholder: "web, prod", unknown: "A new group, made when saved", free: fitsGroup,
  });
  const varsPart = element("div", "edit-vars");
  variableRows(varsPart, vars, () => {});

  const note = element("p", "small failed");
  note.hidden = true;
  const save = button("Save", "button-primary");
  const look = button("Review the change");
  const text = element("a", "button", "Edit as text");
  text.title = "Open hosts.yml in the code editor instead of the form";
  text.href  = `config.html${inOrganization("", organization)}#${encodeURIComponent(model.files.hosts_file)}`;
  const actions = element("div", "form-actions");
  actions.append(save, look, text, quit);

  // A dynamic source's host is named and grouped by that source, so only its variables are here.
  const fields = listed
    ? [labelled("Name", nameBox), labelled("Groups", groupBox, "Type a new name to make a group.")]
    : [element("p", "small muted", `${source.name} finds this host dynamically, so its name and groups come from there. Its own variables are kept in host_vars/.`)];
  container.replaceChildren(...fields, element("h4", "section-title", "Its own variables"),
                            element("p", "small muted", "Its groups' variables apply too; change those in Edit hosts."),
                            varsPart, note, actions);

  // ``direct`` saves at once when nothing stands in the way (Save); without it the change is shown first.
  async function review(direct) {
    note.hidden = true;
    const name = listed ? nameBox.value.trim() : hostName;
    // Each try starts from the files as read, so a refused save leaves nothing half applied.
    const working = structuredClone(model);
    const problem = listed ? applyHostChange(working, hostName, { name, groups, vars }) : "";
    if (problem) {
      note.hidden = false;
      setText(note, problem);
      return;
    }
    const { wanted, removed } = listed ? changedFiles(working) : hostVarsFiles(working, hostName, vars);
    await reviewFiles(container, organization, {
      wanted, removed, focus: listed ? model.files.hosts_file : [...wanted.keys(), ...removed][0],
      done: (saved) => done(saved, name), textAddress: text.href, direct,
      back: () => openHostForm(container, organization, inventory, source, hostName, done),
    });
  }

  save.addEventListener("click", () => review(true));
  look.addEventListener("click", () => review(false));
}
