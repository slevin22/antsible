// Changing an inventory's own hosts in the GUI: hosts and the groups they are in, groups made
// of other groups, and variables for each. Hosts and groups are written to hosts.yml; each
// group's and host's variables to group_vars/<group>.yml and host_vars/<host>.yml, as Ansible
// recommends. Every changed file is shown, checked and saved together. Dynamic sources (other
// files in hosts/) are edited as text; this form can start one from an example.

// =============================================================================
// Imports
// =============================================================================

import { element, setText }                 from "./dom.js";
import { input, backBar }                            from "./forms.js";
import { pickMany }                      from "./pickmany.js";
import { openEditor }                       from "./editor.js";
import { readExample }                      from "./examples.js";
import { reviewFiles }                      from "./filereview.js";
import { inOrganization }                   from "./orgs.js";
import { reviewRemoval }                    from "./removal.js";
import { readValue, showValue }             from "./templateform.js";
import { EMPTY_MAP, toYaml }                from "./yamlout.js";
import { plural }                           from "./format.js";


// =============================================================================
// Constants
// =============================================================================

export const NAME   = /^[A-Za-z0-9_][A-Za-z0-9_.:[\]-]{0,120}$/;
export const GROUP  = /^[A-Za-z_][A-Za-z0-9_]{0,120}$/;
const SOURCE = /^[a-z0-9][a-z0-9_-]{0,62}$/;


// =============================================================================
// Helpers
// =============================================================================

// What a typed group name must look like to be added as a chip.
export const fitsGroup = (text) => GROUP.test(text) || "Letters, digits and _, not starting with a digit";

// hosts.yml as plain data → every group with its hosts, children and inline variables, and
// every host with its inline variables. Groups nested under children are flattened.
export function readHosts(data) {
  const groups = new Map();
  const hosts  = new Map();
  const visit = (name, body) => {
    const group = groups.get(name) ?? { hosts: [], children: [], vars: {} };
    groups.set(name, group);
    if (!body || typeof body !== "object") return;
    for (const [host, vars] of Object.entries(body.hosts ?? {})) {
      if (!group.hosts.includes(host)) group.hosts.push(host);
      const known = hosts.get(host) ?? {};
      hosts.set(host, { ...known, ...(vars ?? {}) });
    }
    Object.assign(group.vars, body.vars ?? {});
    for (const [child, inner] of Object.entries(body.children ?? {})) {
      if (!group.children.includes(child)) group.children.push(child);
      visit(child, inner);
    }
  };
  for (const [name, body] of Object.entries(data ?? {})) visit(name, body);
  return { groups, hosts };
}

// The hosts and groups as hosts.yml: every group under all's children, flat.
// Variables a host or group had written in hosts.yml stay there; ``inline(item)`` gives them.
// ``header`` is the comment lines the file started with.
export function hostsYaml(hosts, groups, header = [], inline = () => ({})) {
  const names = (list) => Object.fromEntries(list.map((name) => [name, EMPTY_MAP]));
  const entry = (host) => {
    const vars = inline(host);
    return Object.keys(vars).length ? vars : EMPTY_MAP;
  };
  const listed = new Set();
  const children = {};
  for (const group of groups) {
    // A host's own inline variables are written where it is first listed.
    const members = hosts.filter((host) => host.groups.includes(group.name));
    const vars = inline(group);
    const body = {
      hosts: members.length ? Object.fromEntries(members.map((host) => {
        const first = !listed.has(host.name);
        listed.add(host.name);
        return [host.name, first ? entry(host) : EMPTY_MAP];
      })) : undefined,
      vars: Object.keys(vars).length ? vars : undefined,
      children: group.children.length ? names(group.children) : undefined,
    };
    children[group.name] = members.length || group.children.length || body.vars ? body : EMPTY_MAP;
  }
  const loose = hosts.filter((host) => !host.groups.length);
  const all = { hosts: loose.length ? Object.fromEntries(loose.map((host) => [host.name, entry(host)])) : undefined, children };
  const top = header.length ? `${header.join("\n")}\n` : "";
  return `${top}${toYaml({ all })}\n`;
}

// Rows of name and value for ``vars``, changed in place; ``changed()`` follows every edit.
export function variableRows(container, vars, changed) {
  const rows = Object.entries(vars).map(([name, value]) => ({ name, value: showValue(value) }));
  const list = element("div", "var-rows");
  const add  = element("button", "button small-button", "Add a variable");
  add.type   = "button";
  const sync = () => {
    for (const key of Object.keys(vars)) delete vars[key];
    for (const row of rows) if (row.name) vars[row.name] = readValue(row.value);
    changed();
  };
  const draw = () => list.replaceChildren(...rows.map((row, index) => {
    const line  = element("div", "var-row-line");
    const name  = input(row.name, "http_port", { label: "Variable name" });
    name.addEventListener("input", () => { row.name = name.value.trim(); sync(); });
    const value = input(row.value, "8080", { label: `Value of ${row.name || "the variable"}` });
    value.addEventListener("input", () => { row.value = value.value; sync(); });
    const remove = element("button", "button small-button", "Remove");
    remove.type = "button";
    remove.addEventListener("click", () => { rows.splice(index, 1); sync(); draw(); });
    line.append(name, value, remove);
    return line;
  }));
  add.addEventListener("click", () => { rows.push({ name: "", value: "" }); draw(); });
  draw();
  container.replaceChildren(list, add);
}


// =============================================================================
// Core logic
// =============================================================================

// ``inventory`` is the inventory's view (an inventory of its own files).
// ``folderSource`` names another folder of the inventory's own to edit; by default its hosts/.
// The hosts, groups and variables of one folder, as the editors change them, from the files API's
// answer. Variables stay where they were written: ``inline`` names those in hosts.yml, and the
// rest live in group_vars/ and host_vars/. ``listed`` says a host is in hosts.yml, not only in
// host_vars/ (a dynamic source's host, say).
export function hostsModel(files) {
  const parsed = readHosts(files.hosts);
  const groups = [...parsed.groups].filter(([name]) => name !== "all" && name !== "ungrouped").map(([name, group]) => ({
    name, children: group.children.filter((child) => child !== "ungrouped"),
    vars: { ...group.vars, ...(files.group_vars[name] ?? {}) }, inline: new Set(Object.keys(group.vars)),
  }));
  const allVars = { ...(parsed.groups.get("all")?.vars ?? {}), ...(files.group_vars.all ?? {}) };
  const hosts = [...parsed.hosts].map(([name, vars]) => ({
    name, vars: { ...vars, ...(files.host_vars[name] ?? {}) }, inline: new Set(Object.keys(vars)), listed: true,
    groups: groups.filter((group) => parsed.groups.get(group.name)?.hosts.includes(name)).map((group) => group.name),
  }));
  for (const name of Object.keys(files.host_vars)) {
    if (!hosts.some((host) => host.name === name)) hosts.push({ name, vars: { ...files.host_vars[name] }, groups: [], listed: false });
  }
  return { files, hosts, groups, allVars };
}

// Fetch one folder of an inventory's own (its hosts/ unless ``folderSource`` names another) and
// return its model, or ``{ why }`` saying why it cannot be edited in a form.
export async function loadHostsModel(organization, inventory, folderSource = "") {
  const which = folderSource ? `&source=${encodeURIComponent(folderSource)}` : "";
  const response = await fetch(inOrganization(`api/inventory/files?slug=${encodeURIComponent(inventory.slug)}${which}`, organization));
  if (!response.ok) return { why: "This inventory's files could not be read." };
  const files = await response.json();
  if (!files.readable) return { why: "hosts.yml could not be read as YAML. Fix it as text first." };
  return hostsModel(files);
}

// What saving a model writes: ``wanted`` (path → text) and ``removed`` (variable files left
// empty, or whose host or group is gone), as reviewFiles takes them.
export function changedFiles({ files, hosts, groups, allVars }) {
  const folder = files.folder;
  const split = (item, inFile) => Object.fromEntries(Object.entries(item.vars)
    .filter(([name]) => (item.inline?.has(name) ?? false) !== inFile));
  // A host known only from host_vars/ (a dynamic source's) stays out of hosts.yml unless it is
  // given groups: listing it there would make a static copy of a host the source already finds.
  const written = hosts.filter((host) => host.listed !== false || host.groups.length);
  const wanted = new Map([[files.hosts_file, hostsYaml(written, groups, files.header, (item) => split(item, false))]]);
  const varsFile = (kind, name, vars) => {
    const path = `${folder}/${kind}/${name}.yml`;
    const existed = name in files[kind];
    if (Object.keys(vars).length) wanted.set(path, `${toYaml(vars)}\n`);
    return existed && !Object.keys(vars).length ? path : null;
  };
  const removed = [
    ...groups.map((group) => varsFile("group_vars", group.name, split(group, true))),
    varsFile("group_vars", "all", allVars),
    ...hosts.map((host) => varsFile("host_vars", host.name, split(host, true))),
    ...Object.keys(files.group_vars).filter((name) => name !== "all" && !groups.some((group) => group.name === name)).map((name) => `${folder}/group_vars/${name}.yml`),
    ...Object.keys(files.host_vars).filter((name) => !hosts.some((host) => host.name === name)).map((name) => `${folder}/host_vars/${name}.yml`),
  ].filter(Boolean);
  return { wanted, removed };
}

export async function openHostsEditor(container, organization, inventory, done, folderSource = "") {
  const model = await loadHostsModel(organization, inventory, folderSource);
  if (model.why) {
    container.replaceChildren(element("p", "failed", model.why));
    return;
  }
  const { files, hosts, groups, allVars } = model;

  const hostList  = element("div", "edit-hosts");
  const groupList = element("div", "edit-groups");
  const allPart   = element("div");
  // The groups' names as they are now, shared by every chip box as its options (changed in place).
  const groupNames = [];
  // The chip boxes drawn for hosts and for groups, to be drawn again when a group is renamed
  // (a chip box keeps its own copy of what it holds).
  let hostChips  = [];
  let groupChips = [];
  const note = element("p", "small failed");
  note.hidden = true;
  const addHost  = element("button", "button", "Add a host");
  const addMany  = element("button", "button", "Add several");
  const addGroup = element("button", "button", "Add a group");
  const save   = element("button", "button-primary", "Save");
  const look   = element("button", "button", "Review the change");
  const source = element("button", "button", "Add a dynamic source");
  const text   = element("a", "button", "Edit as text");
  text.title   = "Open hosts.yml in the code editor instead of the form";
  text.href    = `config.html${inOrganization("", organization)}#${encodeURIComponent(files.hosts_file)}`;
  const quit   = element("button", "button", "Cancel");
  for (const button of [addHost, addMany, addGroup, save, look, source, quit]) button.type = "button";
  const hostActions = element("div", "form-actions");
  hostActions.append(addHost, addMany);
  const actions = element("div", "form-actions");
  actions.append(save, look, source, text, quit);
  const sources = files.sources.length ? element("p", "small muted") : null;
  if (sources) {
    sources.append("Dynamic sources and other files: ", ...files.sources.flatMap((path, index) => {
      const name = path.slice(files.folder.length + 1);
      const link = element("a", "mono", name);
      link.href = `config.html${inOrganization("", organization)}#${encodeURIComponent(path)}`;
      const parts = index ? [", ", link] : [link];
      // A source file (YAML) can be removed here, through the review.
      if (/\.ya?ml$/.test(path)) {
        const remove = element("button", "chip", "×");
        remove.type  = "button";
        remove.title = `Delete the source ${name}: shows what would be removed first`;
        remove.setAttribute("aria-label", remove.title);
        remove.addEventListener("click", () => reviewRemoval(container, organization, {
          what: `the source ${name}`, removed: [path],
          back: () => openHostsEditor(container, organization, inventory, done, folderSource),
          done: (saved) => done(saved, inventory.slug),
        }));
        parts.push(" ", remove);
      }
      return parts;
    }));
  }
  container.replaceChildren(backBar(() => done(false), "Leave without saving", `‹ ${inventory.name ?? inventory.slug}`), element("h3", "section-title", `Hosts (${hosts.length})`), hostList, hostActions,
                            element("h3", "section-title", "Groups"), groupList, addGroup,
                            element("h3", "section-title", "Variables for every host"), allPart,
                            ...(sources ? [sources] : []), note, actions);
  const changed = () => {};

  function drawNames() {
    groupNames.splice(0, groupNames.length, ...groups.map((group) => group.name).filter(Boolean));
  }

  // Chips for the groups of ``owner[key]`` (a host's groups, a group's children), picked from
  // the groups here or typed: a typed one must still be added under Groups before saving.
  // ``again`` lists the chip boxes to draw afresh on a rename.
  function groupChoice(owner, key, label, placeholder, again) {
    const holder = element("span", "group-chips");
    const build  = () => holder.replaceChildren(pickMany({
      options: groupNames, chosen: owner[key], change: (list) => { owner[key] = list; }, label, placeholder,
      unknown: "Not a group here; add it under Groups", free: fitsGroup,
    }));
    build();
    again.push(build);
    return holder;
  }

  function drawHosts() {
    hostChips = [];
    hostList.replaceChildren(...hosts.map((host, index) => {
      const row  = element("details", "edit-host");
      const head = element("summary");
      const name = input(host.name, "web01", { label: "Host name" });
      name.addEventListener("input", () => { host.name = name.value.trim(); });
      name.addEventListener("click", (event) => event.preventDefault());
      const groupsBox = groupChoice(host, "groups", `Groups of ${host.name}`, "web, prod", hostChips);
      // The row opens and closes by its caret; clicks and typing in the chips are not for it.
      groupsBox.addEventListener("click", (event) => event.preventDefault());
      groupsBox.addEventListener("keydown", (event) => { if (event.key === " ") event.stopPropagation(); });
      const count  = element("span", "small muted", `${plural(Object.keys(host.vars).length, "variable")}`);
      const remove = element("button", "button small-button", "Remove");
      remove.type  = "button";
      remove.addEventListener("click", (event) => { event.preventDefault(); hosts.splice(index, 1); drawHosts(); });
      head.prepend(element("span", "fold-caret", ""));
      head.append(name, groupsBox, count, remove);
      const vars = element("div", "edit-vars");
      variableRows(vars, host.vars, () => setText(count, `${plural(Object.keys(host.vars).length, "variable")}`));
      row.append(head, vars);
      return row;
    }));
  }

  function drawGroups() {
    groupChips = [];
    groupList.replaceChildren(...groups.map((group, index) => {
      const card = element("div", "survey-card");
      const line = element("div", "edit-group-head");
      const name = input(group.name, "web", { label: "Group name" });
      name.addEventListener("input", () => {
        const before = group.name;
        group.name = name.value.trim();
        for (const host of hosts) host.groups = host.groups.map((item) => (item === before ? group.name : item));
        for (const other of groups) other.children = other.children.map((item) => (item === before ? group.name : item));
        drawNames();
        for (const build of [...hostChips, ...groupChips]) build();
      });
      const children = groupChoice(group, "children", `Groups inside ${group.name}`, "Groups inside it", groupChips);
      const members = element("span", "small muted", `${hosts.filter((host) => host.groups.includes(group.name)).length} hosts`);
      const remove = element("button", "button small-button", "Remove");
      remove.type = "button";
      remove.addEventListener("click", () => {
        groups.splice(index, 1);
        for (const host of hosts) host.groups = host.groups.filter((item) => item !== group.name);
        for (const other of groups) other.children = other.children.filter((item) => item !== group.name);
        drawGroups();
        drawHosts();
        drawNames();
      });
      line.append(name, children, members, remove);
      const vars = element("div", "edit-vars");
      variableRows(vars, group.vars, changed);
      card.append(line, vars);
      return card;
    }));
  }

  function problem() {
    const seen = new Set();
    for (const host of hosts) {
      if (!NAME.test(host.name)) return `“${host.name || "(empty)"}” is not a host name.`;
      if (seen.has(host.name)) return `${host.name} is listed twice.`;
      seen.add(host.name);
    }
    const known = new Set();
    for (const group of groups) {
      if (!GROUP.test(group.name)) return `“${group.name || "(empty)"}” is not a group name: letters, digits and _.`;
      if (known.has(group.name)) return `There are two groups called ${group.name}.`;
      known.add(group.name);
    }
    for (const host of hosts) {
      const unknown = host.groups.find((name) => !known.has(name));
      if (unknown) return `${host.name} is in ${unknown}, which is not a group here; add it under Groups.`;
    }
    for (const group of groups) {
      if (group.children.includes(group.name)) return `${group.name} cannot hold itself.`;
      const unknown = group.children.find((name) => !known.has(name));
      if (unknown) return `${group.name} holds ${unknown}, which is not a group here.`;
    }
    return "";
  }

  // `direct` saves at once when nothing stands in the way (Save); without it the change is shown first.
  async function review(direct = false) {
    note.hidden = true;
    const found = problem();
    if (found) {
      note.hidden = false;
      setText(note, found);
      return;
    }
    const { wanted, removed } = changedFiles(model);
    await reviewFiles(container, organization, {
      wanted, removed, focus: files.hosts_file, done: (saved) => done(saved, inventory.slug),
      back: () => openHostsEditor(container, organization, inventory, done, folderSource),
      textAddress: text.href, direct,
    });
  }

  addHost.addEventListener("click", () => {
    hosts.push({ name: "", vars: {}, groups: [] });
    drawHosts();
    hostList.lastElementChild?.querySelector("input")?.focus();
  });
  addMany.addEventListener("click", () => {
    const box = element("textarea", "field");
    box.rows = 5;
    box.placeholder = "One host per line, or a range such as web[01:20]";
    // Groups for every host added; chips, as on a host's own row.
    const together = [];
    const groupsBox = pickMany({
      options: groupNames, chosen: [], change: (list) => { together.splice(0, together.length, ...list); },
      label: "Groups for all of them", placeholder: "Groups for all of them: web, prod",
      unknown: "Not a group here; add it under Groups", free: fitsGroup,
    });
    const done2 = element("button", "button", "Add them");
    done2.type = "button";
    const part = element("div", "add-many");
    part.append(box, groupsBox, done2);
    hostActions.after(part);
    box.focus();
    done2.addEventListener("click", () => {
      for (const line of box.value.split("\n").map((item) => item.trim()).filter(Boolean)) {
        const range = line.match(/^(.*)\[(\d+):(\d+)\](.*)$/);
        const made = range ? Array.from({ length: Number(range[3]) - Number(range[2]) + 1 }, (_, index) =>
          `${range[1]}${String(Number(range[2]) + index).padStart(range[2].length, "0")}${range[4]}`) : [line];
        for (const name of made) if (!hosts.some((host) => host.name === name)) hosts.push({ name, vars: {}, groups: [...together] });
      }
      part.remove();
      drawHosts();
    });
  });
  addGroup.addEventListener("click", () => {
    groups.push({ name: "", children: [], vars: {} });
    drawGroups();
    groupList.lastElementChild?.querySelector("input")?.focus();
  });
  save.addEventListener("click", () => review(true));
  look.addEventListener("click", () => review());
  source.addEventListener("click", () => {
    const name = input("", "constructed", { label: "Source file name" });
    const open = element("button", "button", "Start it");
    open.type = "button";
    const part = element("div", "add-many");
    part.append(element("span", "small", "A name for the file:"), name, open);
    actions.before(part);
    name.focus();
    open.addEventListener("click", async () => {
      // Nothing typed: the example's own name.
      const chosen = name.value.trim() || name.placeholder;
      if (!SOURCE.test(chosen) || files.sources.some((path) => path.endsWith(`/${chosen}.yml`))) {
        note.hidden = false;
        setText(note, "Name it with lowercase letters, digits, - and _, and not like another file here.");
        return;
      }
      const path = `${files.folder}/${chosen}.yml`;
      const example = await readExample("inventory-plugin").catch(() => "plugin: ansible.builtin.constructed\n");
      openEditor(container, organization, { text: "", base: "", path }, (saved) => done(saved, inventory.slug), example);
    });
  });
  quit.addEventListener("click", () => done(false));

  variableRows(allPart, allVars, changed);
  drawNames();
  drawHosts();
  drawGroups();
}
