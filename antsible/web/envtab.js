// The Environments page's Environments tab: each environment (what a project's runs have installed),
// how its build stands, building it, working out its Python packages before building (with
// what to do about each conflict), testing a built image, and a form for its file.

// =============================================================================
// Imports
// =============================================================================

import { actionRow, rowButton }                                               from "./actionrow.js";
import { addFact, element, fillOptions, linkTo, say, sayProblem, emptyState } from "./dom.js";
import { openEditor }                                                         from "./editor.js";
import { openExample }                                                        from "./examples.js";
import { reviewFiles }                                                        from "./filereview.js";
import { plural, dateText }                                                   from "./format.js";
import { folderFollows, folderName, input, labelled }                                        from "./forms.js";
import { listRow, markCurrent }                                               from "./listrow.js";
import { inOrganization }                                                     from "./orgs.js";
import { pickMany }                                                           from "./pickmany.js";
import { reviewRemoval }                                                      from "./removal.js";
import { fetchJson, send }                                                    from "./session.js";
import { statusShape }                                                        from "./shapes.js";
import { toYaml }                                                             from "./yamlout.js";


// =============================================================================
// Constants
// =============================================================================

const RELEASES = ["2.21", "2.20", "2.19", "2.18", "2.17", "2.16"];
const POLL_MS  = 4000;

let poller = null;


// =============================================================================
// Helpers
// =============================================================================

export const environmentPath = (organization, slug) => `orgs/${organization}/environments/${slug}.yml`;

// An environment as the text of its file, with ``changes`` applied (fields replaced; a
// ``python`` change maps a package to a version, or null to drop it).
export function environmentYaml(environment, changes = {}) {
  const python = { ...(environment.python ?? {}) };
  for (const [name, version] of Object.entries(changes.python ?? {})) {
    if (version === null) delete python[name];
    else python[name] = version;
  }
  const merged = { ...environment, ...changes, python };
  const keep   = [...new Set(merged.keep_conflicts ?? [])];
  return `${toYaml({
    name: merged.name, description: merged.description || undefined, ansible: merged.ansible,
    base: merged.base, collections: merged.collections ?? [],
    python: Object.keys(python).length ? Object.fromEntries(Object.entries(python).sort()) : undefined,
    system: merged.system?.length ? merged.system : undefined,
    keep_conflicts: keep.length ? keep : undefined,
  })}\n`;
}

function stateOf(environment, podman) {
  if (!podman) return { mark: "skipped", words: "Podman is not installed" };
  if (environment.status.state === "building") return { mark: "running", words: "Building…" };
  if (environment.ready) return { mark: "ok", words: "Ready" };
  if (environment.status.state === "failed" && environment.status.image === environment.image) {
    return { mark: "failed", words: "Its build failed" };
  }
  return { mark: null, words: environment.status.state === "built" ? "Changed since its build" : "Not built yet" };
}


// =============================================================================
// Core logic
// =============================================================================

// Draw the list of environments into ``list``; ``chosen`` is the slug shown.
export function drawEnvironmentList(list, view, chosen) {
  list.replaceChildren(...view.environments.map((environment) => {
    const { mark, words } = stateOf(environment, view.podman);
    const packages = Object.keys(environment.python).length;
    return listRow({ href: `#environments/${encodeURIComponent(environment.slug)}`, data: { slug: environment.slug },
                     name: environment.name, mark: statusShape(mark), end: words,
                     detail: `ansible-core ${environment.ansible} · ${plural(environment.collections.length, "collection")} · ${plural(packages, "package")}`,
                     title: environment.description || environment.name });
  }));
  if (!view.environments.length) list.replaceChildren(emptyState("No environments yet.", "library/environments"));
  markCurrent(list, "slug", chosen);
}

// Show one environment in ``detail``: read-only, with the buttons that change it. What a button
// opens (a form, the text of its file, a review) draws into ``context.detail``, which is the
// pop-up's holder, not ``detail``. ``context``: organization, view, detail, refresh(), poll(),
// openBox(title), isOpen().
export function showEnvironment(detail, environment, context) {
  clearTimeout(poller);
  const { organization, view } = context;
  const facts = element("dl", "facts");
  addFact(facts, "About", environment.description);
  addFact(facts, "Ansible", `ansible-core ${environment.ansible}`);
  addFact(facts, "Starts from", element("span", "mono small", environment.base));
  const collections = element("span", "chips");
  collections.append(...environment.collections.map((name) => linkTo(name, "#collections", `${name}, from the library`)));
  addFact(facts, "Collections", environment.collections.length ? collections : "None");
  const python = element("div", "env-packages");
  for (const [name, version] of Object.entries(environment.python)) {
    python.append(element("span", "mono small", `${name} ${version === "latest" ? "(latest)" : version}`));
  }
  for (const [requirement, by] of Object.entries(environment.needed_by_collections)) {
    const line = element("span", "mono small muted", `${requirement}`);
    line.append(element("span", "small", ` · needed by ${by.join(", ")}`));
    python.append(line);
  }
  addFact(facts, "Python packages", python.childElementCount ? python : "None");
  addFact(facts, "System packages", environment.system.join(", "));
  const users = element("span", "chips");
  users.append(...environment.projects.map((project) => linkTo(project.name,
    `projects.html${inOrganization("", organization)}#${encodeURIComponent(project.slug)}`, `Open ${project.name}`)));
  addFact(facts, "Used by", environment.projects.length ? users : environment.slug === "default" ? "Every project that names none" : "No project yet");
  addFact(facts, "Image", element("span", "mono small", environment.image));

  const { mark, words } = stateOf(environment, view.podman);
  const state = element("p", "env-state");
  state.append(statusShape(mark), element("span", "", ` ${words}`));
  if (environment.status.message && environment.status.state === "failed") state.append(element("span", "small failed", ` · ${environment.status.message}`));
  if (environment.status.at) state.append(element("span", "small muted", ` · last build ${dateText(environment.status.at)}`));

  const results = element("div", "env-results");
  results.setAttribute("aria-live", "polite");
  const actions = element("div", "form-actions");
  if (view.can_build && view.podman) {
    const build = rowButton(environment.ready ? "Build again" : "Build", "Build this environment's image now, in the background", "button-primary");
    build.disabled = environment.status.state === "building";
    build.addEventListener("click", async () => {
      build.disabled = true;
      const reply = await send("api/environments/build", { org: organization, env: environment.slug });
      if (!reply.ok) sayProblem(results, reply.body);
      await context.refresh();
    });
    const check = rowButton("Check packages", "Work out every Python package it would get, and any conflict, without building it");
    check.addEventListener("click", () => checkPackages(results, environment, context, check));
    const test = rowButton("Test", "Run the built image: its Ansible, collections and packages, and pip's own check for conflicts");
    test.disabled = !environment.ready;
    test.addEventListener("click", () => testImage(results, environment, context, test));
    actions.append(build, check, test);
  }
  if (view.can_edit) {
    const edit = rowButton(environment.builtin ? "Customize" : "Edit",
      environment.builtin ? "Change the built-in Default with a form; your version is kept as environments/default.yml" : "Change it with a form, then review the file");
    edit.addEventListener("click", () => openEnvironmentForm(context.detail, environment, context));
    actions.append(edit);
    if (!environment.builtin) {
      const text = rowButton("Edit as text", `Open ${environment.file}`);
      text.addEventListener("click", () => editText(context.detail, environment.file, null, context));
      // Projects that still name it stop the review until they choose another.
      const remove = rowButton("Delete…", `Delete the environment ${environment.name}: shows what would be removed first`);
      remove.addEventListener("click", () => {
        context.openBox(`Delete ${environment.name}`);
        reviewRemoval(context.detail, context.organization, {
          what: `the environment ${environment.name}`, file: environment.file,
          note: environment.slug === "default" ? "The built-in default takes its place. " : "",
          back: () => context.refresh(), done: () => context.refresh(),
        });
      });
      actions.append(text, remove);
    }
  }
  const log = element("details", "env-log");
  const pre = element("pre", "mono small library-output");
  log.append(element("summary", "", "Build log"), pre);
  log.addEventListener("toggle", async () => {
    if (!log.open) return;
    const found = await fetchJson(inOrganization(`api/environments/log?env=${encodeURIComponent(environment.slug)}`, organization));
    pre.textContent = found.log || "No build yet.";
    pre.scrollTop = pre.scrollHeight;
  });
  const notes = [];
  // What the projects using it say they need (their requirements files), to add with a click.
  for (const offer of environment.offered ?? []) {
    if (!context.view.can_edit || environment.builtin) break;
    const python = Object.fromEntries(offer.python.map((line) => {
      const [name, version] = line.split("==");
      return [name.split(/[<>=!~;[ ]/)[0], version && !/[<>!~;,]/.test(version) ? version : "latest"];
    }));
    const listed = [...offer.python, ...offer.in_library];
    if (!listed.length) continue;
    const add = rowButton("Add them", "Add these to this environment, as a file change you review");
    add.addEventListener("click", () => editText(context.detail, environment.file, environmentYaml(environment, {
      python, collections: [...new Set([...environment.collections, ...offer.in_library])] }), context));
    const missing = offer.collections.filter((name) => !offer.in_library.includes(name));
    const note = element("div", "note small");
    note.append(`${offer.project}'s requirements list ${listed.join(", ")}, which this environment does not have.`,
                ...(missing.length ? [` (${missing.join(", ")} must be added to the library first.)`] : []), " ", add);
    notes.push(note);
  }
  if (!view.podman) notes.push(element("p", "note small", "Podman is not installed on this server, so environments cannot be built and runs are not separated from it."));
  detail.replaceChildren(...notes, state, facts, actions, results, log);
  if (environment.status.state === "building") poller = setTimeout(() => context.poll(), POLL_MS);
}

async function checkPackages(results, environment, context, button) {
  button.disabled = true;
  results.replaceChildren(element("p", "small muted", "Working out the packages in the base image… this can take a minute."));
  const reply = await send("api/environments/check", { org: context.organization, env: environment.slug });
  button.disabled = false;
  if (!reply.ok || reply.body.error) {
    results.replaceChildren(element("p", "small failed", reply.body.error ?? "They could not be worked out."));
    return;
  }
  const { packages, conflicts } = reply.body;
  if (!conflicts.length) {
    const list = element("div", "env-packages");
    list.append(...Object.entries(packages).sort().map(([name, version]) => element("span", "mono small", `${name} ${version}`)));
    results.replaceChildren(element("p", "small", `No conflicts: ${plural(Object.keys(packages).length, "package")} would be installed.`), list);
    return;
  }
  results.replaceChildren(element("p", "small failed", `${plural(conflicts.length, "conflict")} would stop the build:`),
    ...conflicts.map((conflict) => conflictRow(conflict, environment, context)));
}

async function testImage(results, environment, context, button) {
  button.disabled = true;
  results.replaceChildren(element("p", "small muted", "Testing the image…"));
  const reply = await send("api/environments/test", { org: context.organization, env: environment.slug });
  button.disabled = false;
  if (!reply.ok || reply.body.error) {
    results.replaceChildren(element("p", "small failed", reply.body.error ?? "It could not be tested."));
    return;
  }
  const { ansible, collections, packages, conflicts } = reply.body;
  const facts = element("dl", "facts");
  addFact(facts, "Ansible", ansible);
  addFact(facts, "Collections", Object.entries(collections).map(([name, version]) => `${name} ${version}`).join(", ") || "None");
  addFact(facts, "Python packages", plural(Object.keys(packages).length, "package"));
  const kept = new Set(environment.keep_conflicts);
  const shown = conflicts.filter((conflict) => !kept.has(conflict.package));
  results.replaceChildren(facts, ...(shown.length
    ? [element("p", "small failed", `pip check found ${plural(shown.length, "conflict")}:`), ...shown.map((conflict) => conflictRow({
      package: conflict.package || conflict.said, by: [{ by: `${conflict.by} ${conflict.by_version}`, spec: conflict.needs }],
      have: conflict.have, suggestion: "" }, environment, context))]
    : [element("p", "small", conflicts.length ? "pip check: only conflicts kept on purpose." : "pip check: no conflicts.")]));
}

// One conflict, with the person's choices: pin a version that satisfies everyone (when one
// exists), drop the package, move it to another environment, or keep it as it is.
function conflictRow(conflict, environment, context) {
  const asks = conflict.by.map((item) => `${item.by} wants ${item.spec || "any version"}`).join("; ");
  const body = [element("span", "home-run-name mono", conflict.package),
                element("span", "small", asks + (conflict.have ? `; installed: ${conflict.have}` : ""))];
  const actions = [];
  const editable = context.view.can_edit && !environment.builtin;
  if (editable && conflict.suggestion) {
    const pin = rowButton(`Pin ${conflict.suggestion}`, `Ask for ${conflict.package} ${conflict.suggestion}, which satisfies every requirement`, "button-primary");
    pin.addEventListener("click", () => editText(context.detail, environment.file, environmentYaml(environment, { python: { [conflict.package]: conflict.suggestion } }), context));
    actions.push(pin);
  }
  if (editable && conflict.package in environment.python) {
    const drop = rowButton("Drop it", `Take ${conflict.package} out of this environment`);
    drop.addEventListener("click", () => editText(context.detail, environment.file, environmentYaml(environment, { python: { [conflict.package]: null } }), context));
    actions.push(drop);
    const others = context.view.environments.filter((item) => !item.builtin && item.slug !== environment.slug);
    if (others.length) {
      const move = rowButton("Move it…", "Put this package in another environment instead");
      move.addEventListener("click", () => moveTo(conflict.package, environment, others, context));
      actions.push(move);
    }
  }
  if (editable) {
    const keep = rowButton("Keep it", "Leave it as it is; this environment notes the conflict is known");
    keep.addEventListener("click", () => editText(context.detail, environment.file,
      environmentYaml(environment, { keep_conflicts: [...environment.keep_conflicts, conflict.package] }), context));
    actions.push(keep);
  }
  return actionRow({ body, actions, label: conflict.package, className: "conflict-row" });
}

function moveTo(name, environment, others, context) {
  const target = element("select", "field");
  fillOptions(target, others.map((item) => [item.slug, item.name]));
  const go = rowButton("Review the move", "Show both files' changes", "button-primary");
  const quit = rowButton("Cancel");
  const form = element("div", "form-actions");
  form.append(labelled("Move to", target), go, quit);
  context.openBox(`Move ${name}`);
  context.detail.replaceChildren(element("h3", "section-title", `Move ${name}`), form);
  quit.addEventListener("click", () => context.refresh());
  go.addEventListener("click", () => {
    const other = others.find((item) => item.slug === target.value);
    reviewFiles(context.detail, context.organization, {
      wanted: [[environment.file, environmentYaml(environment, { python: { [name]: null } })],
               [other.file, environmentYaml(other, { python: { [name]: environment.python[name] } })]],
      back: () => context.refresh(), done: () => context.refresh(),
    });
  });
}

async function editText(detail, path, draft, context, direct = false) {
  // Opened by a button that has no form before it; one that follows a form keeps its title.
  if (!context.isOpen()) context.openBox(`Edit ${path.split("/").pop()}`);
  const response = await fetch(inOrganization(`api/config/file?path=${encodeURIComponent(path)}`, context.organization));
  const file = response.ok ? await response.json() : { text: "", base: "" };
  // A change made with a button or the form goes straight to its review: Save, and it is saved.
  openEditor(detail, context.organization, { ...file, path }, () => context.refresh(), draft, null,
             { review: draft !== null, direct, onBack: () => context.refresh() });
}

// The form for an environment's file; ``environment`` is null for a new one.
export function openEnvironmentForm(detail, environment, context) {
  context.openBox(environment ? `Edit ${environment.name}` : "New environment");
  const fresh = !environment || environment.builtin;
  const draft = environment ? structuredClone({ ...environment, python: { ...environment.python } })
    : { name: "", description: "", ansible: RELEASES[0], base: context.view.environments[0]?.base ?? "", collections: [], python: {}, system: [], keep_conflicts: [] };
  // An environment's file name stays as it is: projects name it, and the built-in Default is
  // customized as default.yml. Only a new one gets a name chosen.
  const slug  = folderName(input(environment ? (environment.builtin ? "default" : environment.slug) : "", "web_tools"));
  slug.disabled = Boolean(environment);
  if (environment) slug.title = "Projects name an environment by its file name, so it is kept";
  const name  = input(draft.name, "Web tools");
  folderFollows(name, slug);
  const about = input(draft.description ?? "", "What it is for");
  const release = element("select", "field");
  fillOptions(release, RELEASES.map((item) => [item, `ansible-core ${item}`]));
  release.value = draft.ansible;
  const base  = input(draft.base, "docker.io/library/python:3.12-slim");
  const ticks = pickMany({
    options: [...context.view.library].sort(), chosen: draft.collections, change: (list) => { draft.collections = list; },
    placeholder: "Search the library's collections", label: "Add a collection", unknown: "Not in the library",
  });
  const packages = element("div", "repo-rows");
  const drawPackages = () => packages.replaceChildren(...Object.entries(draft.python).map(([package_, version]) => {
    const row = element("div", "repo-row");
    const nameBox = input(package_, "boto3");
    const versionBox = input(version, "latest");
    const remove = rowButton("Remove");
    nameBox.addEventListener("change", () => {
      const value = draft.python[package_];
      delete draft.python[package_];
      draft.python[nameBox.value.trim()] = value;
      drawPackages();
    });
    versionBox.addEventListener("input", () => { draft.python[nameBox.value.trim()] = versionBox.value.trim() || "latest"; });
    remove.addEventListener("click", () => { delete draft.python[package_]; drawPackages(); });
    row.append(labelled("Package", nameBox), labelled("Version", versionBox, "A version, or latest"), remove);
    return row;
  }));
  drawPackages();
  const addPackage = rowButton("Add a package");
  addPackage.addEventListener("click", () => { draft.python[`package-${Object.keys(draft.python).length + 1}`] = "latest"; drawPackages(); });
  // System packages as chips: each as the server accepts one (config/kinds.py), typed.
  const system = pickMany({
    options: [], chosen: draft.system, change: (list) => { draft.system = list; },
    placeholder: "rsync, jq", label: "Add a system package",
    free: (typed) => /^[a-z0-9][a-z0-9.+-]{0,99}$/.test(typed) || "Lowercase letters, digits and . + - only, up to 100",
  });
  const problem = element("p", "small failed");
  problem.hidden = true;
  const save = rowButton("Save", "Check the change and save it; if something stands in the way, it says what", "button-primary");
  const look = rowButton("Review the change", "Show the file this writes, then save it");
  const quit = rowButton("Cancel");
  const actions = element("div", "form-actions");
  actions.append(save, look, quit);
  const head = element("div", "builder-head");
  head.append(labelled("File name", slug, "environments/<this>.yml; projects name it", { required: !slug.disabled }), labelled("Name", name, "", { required: true }), labelled("Description", about),
              labelled("Ansible", release), labelled("Starts from", base, "An image; Debian-based ones take system packages"));
  // The pop-up's own title names it; no second heading.
  detail.replaceChildren(head,
    element("h3", "section-title", "Collections"), context.view.library.length ? ticks : element("p", "small muted", "The library has no collections yet; add them on the Collections tab."),
    element("h3", "section-title", "Python packages"), packages, addPackage,
    labelled("System packages", system, "Type a package name and press Enter"), problem, actions);
  quit.addEventListener("click", () => context.refresh());
  // `direct` saves at once when nothing stands in the way (Save); without it the change is shown first.
  const write = (direct) => {
    const file = slug.value.trim();
    if (!/^[a-z0-9][a-z0-9_-]{0,62}$/.test(file)) {
      say(problem, "A file name is lowercase letters, digits, dashes and underscores.");
      return;
    }
    const text = environmentYaml({ ...draft, name: name.value.trim(), description: about.value.trim(), ansible: release.value,
      base: base.value.trim() });
    editText(detail, environmentPath(context.organization, file), text, context, direct);
  };
  save.addEventListener("click", () => write(true));
  look.addEventListener("click", () => write(false));
}

// A new environment: start from the example, or the form.
export function newEnvironment(detail, context) {
  context.openBox("New environment");
  const form = rowButton("Use the form", "Fill in a form, then review the file", "button-primary");
  const example = rowButton("Start from an example", "A complete file, every setting shown, in the code editor");
  form.addEventListener("click", () => openEnvironmentForm(detail, null, context));
  example.addEventListener("click", () => openExample(detail, context.organization, {
    kind: "environment", place: (name) => environmentPath(context.organization, name), done: () => context.refresh(),
  }));
  const actions = element("div", "form-actions");
  actions.append(form, example);
  detail.replaceChildren(
    element("p", "small muted", "An environment is what a project's runs have installed: an ansible-core release, collections from the library, and Python and system packages. Antsible builds it into a container image."), actions);
}
