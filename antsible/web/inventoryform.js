// Making or changing an inventory's settings in the GUI: its name, its sources in order (each a
// folder or file of its own, a project's file, or another inventory, some of its hosts if
// limited), and the credentials its dynamic sources need. A new inventory also gets a starting
// file for each source of its own: a hosts.yml in a folder, an inventory plugin's settings for a
// file. Everything is written through the reviewed editor.

// =============================================================================
// Imports
// =============================================================================

import { element, setText }                             from "./dom.js";
import { backBar, choice, folderFollows, folderName, input, labelled, numberField, numberIn, pointAt, pointAtMissing, radios, suggest } from "./forms.js";
import { openEditor }                                   from "./editor.js";
import { openExample, readExample }                     from "./examples.js";
import { reviewFiles }                                  from "./filereview.js";
import { inOrganization }                               from "./orgs.js";
import { pickMany }                                     from "./pickmany.js";
import { rulesYaml }                                    from "./inventoryrules.js";
import { toYaml }                                       from "./yamlout.js";


// =============================================================================
// Constants
// =============================================================================

const SLUG  = /^[a-z0-9][a-z0-9_-]{0,62}$/;
// A folder or file inside the inventory's own folder: never inventory.yml, "." or "..".
const OWN_PATH = /^(?!inventory\.yml$)(?!.*(?:^|\/)\.\.?(?:\/|$))[A-Za-z0-9_@+-][A-Za-z0-9_./@+-]{0,250}$/;
// The cache timeout as the server accepts it (config/kinds.py).
const CACHE         = { min: 0, max: 525_600 };
const SOURCE_KINDS = [["files", "Its own hosts or source file"], ["project", "A file in a project"],
                      ["inventory", "Another inventory"], ["rules", "Rules (groups and variables from conditions)"]];
// A rules file: a YAML file inside the inventory's own folder (config/kinds.py RULES_PATH).
const RULES_PATH = /^(?!inventory\.ya?ml$)(?!.*(?:^|\/)\.)[A-Za-z0-9_@+-][A-Za-z0-9_./@+-]{0,245}\.ya?ml$/;
// Names of the one source of an inventory written in a short form (see inventoryYaml).
const OWN_HOSTS    = "Hosts";
const PROJECT_FILE = "Project file";
const HOSTS_FOLDER = "hosts";
const DEFAULT_NAME = /^(?:Hosts|Project file|Inventory)(?: \d+)?$/;
// The example of each kind of inventory.
const EXAMPLE_OF = { files: "inventory", source: "inventory-source", filtered: "inventory-filtered",
                     combined: "inventory-combined", several: "inventory-sources" };


// =============================================================================
// Helpers
// =============================================================================

// A new source of a kind, named so it does not clash with ``taken``.
export function newSource(kind, taken = []) {
  const base = { files: OWN_HOSTS, project: PROJECT_FILE, inventory: "Inventory", rules: "Rules" }[kind];
  let name = base;
  for (let count = 2; taken.includes(name); count += 1) name = `${base} ${count}`;
  return { name, kind, files: kind === "files" && !taken.includes(OWN_HOSTS) ? HOSTS_FOLDER : "",
           project: "", repository: "", path: "", inventory: "", limit: "", rules: kind === "rules" ? "rules.yml" : "" };
}

// What an inventory's sources make it, as the server says it (loader.kind_of): rules only add
// to what the others give.
export function kindOf(sources) {
  const kinds = new Set(sources.map((source) => source.kind).filter((kind) => kind !== "rules"));
  if (kinds.size > 1) return "several";
  if (kinds.has("inventory")) return sources.length === 1 && sources[0].limit ? "filtered" : "combined";
  return kinds.has("project") ? "source" : "files";
}

// The source as its entry under sources:.
function sourceEntry(source) {
  return {
    name: source.name,
    files: source.kind === "files" ? source.files : undefined,
    project: source.kind === "project" ? source.project : undefined,
    repository: source.kind === "project" ? source.repository || undefined : undefined,
    path: source.kind === "project" ? source.path : undefined,
    inventory: source.kind === "inventory" ? source.inventory : undefined,
    limit: source.kind === "inventory" ? source.limit || undefined : undefined,
    rules: source.kind === "rules" ? source.rules : undefined,
  };
}

// The sources as inventory.yml says them. One source of a kind the short forms (written before
// sources existed) describe, named as they name it, is written that way, so such files stay as
// they are; anything else is a sources: list.
export function sourcesYaml(sources) {
  const [only] = sources;
  if (sources.length === 1 && only.kind === "files" && only.files === HOSTS_FOLDER && only.name === OWN_HOSTS) return {};
  if (sources.length === 1 && only.kind === "project" && only.name === PROJECT_FILE) {
    return { source: { project: only.project, repository: only.repository || undefined, path: only.path } };
  }
  if (sources.length === 1 && only.kind === "inventory" && only.limit && only.name === only.inventory) {
    return { from: only.inventory, limit: only.limit };
  }
  if (sources.length > 1 && sources.every((source) => source.kind === "inventory" && !source.limit && source.name === source.inventory)) {
    return { combine: sources.map((source) => source.inventory) };
  }
  return { sources: sources.map(sourceEntry) };
}

// The inventory's settings as the text of its inventory.yml.
export function inventoryYaml(inventory) {
  return `${toYaml({
    name: inventory.name, description: inventory.description,
    ...sourcesYaml(inventory.sources),
    credentials: inventory.credentials,
    collections: inventory.collections?.length ? inventory.collections : undefined,
    cache_minutes: Number.isInteger(inventory.cache_minutes) ? inventory.cache_minutes : undefined,
  })}\n`;
}

// The files a new inventory starts with for its own sources, as [path in its folder, example]:
// a folder gets a hosts.yml to fill in, a YAML file an inventory plugin's settings, and rules
// an empty rules file ("rules": written here, not an example).
export function startingFiles(sources) {
  const rules = sources.filter((source) => source.kind === "rules" && RULES_PATH.test(source.rules)).map((source) => [source.rules, "rules"]);
  return [...sources.filter((source) => source.kind === "files" && OWN_PATH.test(source.files)).flatMap((source) => {
    const path = source.files.replace(/\/+$/, "");
    if (/\.ya?ml$/.test(path)) return [[path, "inventory-plugin"]];
    return /\.[^/]*$/.test(path) ? [] : [[`${path}/hosts.yml`, "hosts"]];
  }), ...rules];
}

// Why the sources cannot be saved, or "".
export function sourcesProblem(sources) {
  if (!sources.length) return "Give the inventory a source.";
  for (const [index, source] of sources.entries()) {
    const which = `Source ${index + 1}`;
    if (!source.name.trim() || /[\n/]/.test(source.name)) return `${which} needs a name, without “/”.`;
    if (sources.findIndex((other) => other.name === source.name) !== index) return `Two sources are called ${source.name}; give each its own name.`;
    if (source.kind === "files" && !OWN_PATH.test(source.files)) return `${source.name}: give a folder or file in the inventory's folder, such as hosts or cloud/aws_ec2.yml.`;
    if (source.kind === "project" && (!source.project || !source.path)) return `${source.name}: choose the project and the file.`;
    if (source.kind === "inventory" && !source.inventory) return `${source.name}: choose the inventory.`;
    if (source.kind === "rules" && !RULES_PATH.test(source.rules)) return `${source.name}: give a YAML file in the inventory's folder, such as rules.yml.`;
    if (source.kind === "rules" && !index) return `${source.name}: rules work on the hosts of the sources before them; move it down.`;
  }
  return "";
}


// =============================================================================
// Core logic
// =============================================================================

// ``inventory`` is its view, or null for a new one; ``listing`` the reply of api/inventories.
export async function openInventoryForm(container, organization, inventory, listing, done) {
  const [projects, credentialView, library] = await Promise.all([
    fetch(inOrganization("api/projects", organization)).then((reply) => (reply.ok ? reply.json() : [])).catch(() => []),
    fetch(inOrganization("api/credentials", organization)).then((reply) => (reply.ok ? reply.json() : { credentials: [] })).catch(() => ({ credentials: [] })),
    fetch(inOrganization("api/library", organization)).then((reply) => (reply.ok ? reply.json() : { collections: [] })).catch(() => ({ collections: [] })),
  ]);
  const draft = structuredClone(inventory ?? { slug: "", name: "", description: "", kind: "files",
                                               sources: [newSource("files")], credentials: [], collections: [] });
  draft.collections ??= [];
  draft.sources = draft.sources.map((source) => ({ ...newSource(source.kind), ...source, files: source.files ?? "", rules: source.rules ?? "" }));
  const head  = element("div", "builder-head");
  const where = element("div", "source-editor");
  const credentials = element("div");
  const collections = element("div");
  const note  = element("p", "small failed");
  note.hidden = true;
  const save  = element("button", "button-primary", "Save");
  const look  = element("button", "button", "Review the change");
  const text  = element("button", "button", inventory ? "Edit as text" : "Start from an example");
  const quit  = element("button", "button", "Cancel");
  for (const button of [save, look, text, quit]) button.type = "button";
  const actions = element("div", "form-actions");
  actions.append(save, look, text, quit);
  container.replaceChildren(backBar(() => done(false), "Leave without saving", inventory ? `‹ ${inventory.name}` : "‹ Inventory"), head, element("h3", "section-title", "Where its hosts come from"),
                            element("p", "small muted", "Each source is read by itself or with the others; Ansible merges them in this order, later ones' variables winning."), where,
                            element("h3", "section-title", "Credentials its sources need"), credentials,
                            element("h3", "section-title", "Collections its sources need"),
                            element("p", "small muted", "From the library, for a dynamic source's plugin (community.proxmox, say). Whatever reads the inventory gets them; Python packages a plugin needs go in the environment."),
                            collections, note, actions);
  const others = listing.inventories.filter((item) => item.slug !== draft.slug);
  // Each project's files that look like inventories, by project, as they are fetched.
  const inventoryFiles = new Map();

  // The cache timeout box, kept to check it when the form is saved.
  let cache;

  function drawHead() {
    const name = input(draft.name, "Datacenter");
    name.addEventListener("input", () => { draft.name = name.value; });
    const about = input(draft.description, "What these hosts are");
    about.addEventListener("input", () => { draft.description = about.value; });
    // How long runs may use the hosts as last read before reading them again first.
    // Empty is "only when asked" (null); a wrong number is refused by problem().
    cache = numberField(Number.isInteger(draft.cache_minutes) ? draft.cache_minutes : "", {
      ...CACHE, unit: "minutes", placeholder: "Only when asked", label: "Cache timeout", empty: null,
      change: (value) => { draft.cache_minutes = value; } });
    head.replaceChildren(labelled("Name", name, "", { required: true }), labelled("Description", about),
                         labelled("Cache timeout", cache, "Runs use the hosts as last read; older than this, they read them first. Empty: only when you read them; 0: before every run"));
    if (!inventory) {
      const slug = folderName(input(draft.slug, "datacenter"));
      slug.addEventListener("input", () => { draft.slug = slug.value.trim(); });
      folderFollows(name, slug);
      head.append(labelled("Folder name", slug, "Lowercase letters, digits, dashes and underscores; templates name it", { required: true }));
    }
  }

  function sourceCard(source, index) {
    const box = element("div", "source-card");
    const redraw = () => drawWhere();
    const name = input(source.name, "Hosts");
    name.addEventListener("input", () => { source.name = name.value.trim(); });
    const kind = radios(SOURCE_KINDS, source.kind, (value) => {
      // A name still as given by default follows the kind; one typed in stays.
      const fresh = newSource(value, draft.sources.filter((other) => other !== source).map((other) => other.name));
      Object.assign(source, fresh, DEFAULT_NAME.test(source.name) ? {} : { name: source.name });
      redraw();
    }, "Hosts come from");
    const fields = [labelled("Name", name, "", { required: true }), labelled("Hosts come from", kind)];
    if (source.kind === "files") {
      const files = input(source.files, "hosts");
      files.addEventListener("input", () => { source.files = files.value.trim(); });
      fields.push(labelled("Folder or file", files, "In the inventory's folder: hosts (hosts and groups, variables), or a dynamic source such as cloud/aws_ec2.yml", { required: true }));
    } else if (source.kind === "rules") {
      const rules = input(source.rules, "rules.yml");
      rules.addEventListener("input", () => { source.rules = rules.value.trim(); });
      fields.push(labelled("Rules file", rules, "In the inventory's folder; Groups… on the inventory changes it. Keep it after the sources it works on", { required: true }));
    } else if (source.kind === "project") {
      if (!source.project) source.project = projects[0]?.slug ?? "";
      const project = choice(projects.map((item) => [item.slug, item.name]), source.project);
      const repositories = projects.find((item) => item.slug === source.project)?.repositories ?? [];
      project.addEventListener("change", () => { source.project = project.value; source.repository = ""; redraw(); });
      fields.push(labelled("Project", project, "", { required: true }));
      if (repositories.length > 1) {
        if (!source.repository) source.repository = repositories[0].name;
        const repository = choice(repositories.map((item) => [item.name, item.name]), source.repository);
        repository.addEventListener("change", () => { source.repository = repository.value; });
        fields.push(labelled("Repository", repository));
      }
      const path = input(source.path, "inventory/production.ini");
      path.addEventListener("input", () => { source.path = path.value.trim(); });
      // The project's files that look like inventories, once its listing has come.
      const offered = (inventoryFiles.get(source.project) ?? [])
        .filter((item) => repositories.length < 2 || item.repository === source.repository).map((item) => item.path);
      if (!inventoryFiles.has(source.project) && source.project) {
        inventoryFiles.set(source.project, []);
        fetch(inOrganization(`api/project?slug=${encodeURIComponent(source.project)}`, organization))
          .then((reply) => (reply.ok ? reply.json() : {})).then((found) => {
            inventoryFiles.set(source.project, found.inventory_files ?? []);
            if (found.inventory_files?.length) redraw();
          }).catch(() => {});
      }
      fields.push(labelled("File", path, offered.length ? "Its path in the repository: choose one found there, or type it. YAML or INI"
                                                       : "Its path in the repository. YAML or INI", { required: true }),
                  suggest(path, offered, `inventory-files-${index}`));
    } else {
      if (!source.inventory) source.inventory = others[0]?.slug ?? "";
      const from = choice(others.length ? others.map((item) => [item.slug, item.name]) : [["", "No other inventories"]], source.inventory);
      from.addEventListener("change", () => { source.inventory = from.value; });
      const limit = input(source.limit, "All of them");
      limit.addEventListener("input", () => { source.limit = limit.value.trim(); });
      fields.push(labelled("Inventory", from, "", { required: true }), labelled("Matching", limit, "Optional: an Ansible host pattern such as web:&prod, db*, !staging"));
    }
    const moves  = element("div", "source-moves");
    const up     = element("button", "button", "Up");
    const down   = element("button", "button", "Down");
    const remove = element("button", "button", "Remove");
    for (const button of [up, down, remove]) button.type = "button";
    up.disabled = index === 0;
    down.disabled = index === draft.sources.length - 1;
    remove.disabled = draft.sources.length === 1;
    remove.title = remove.disabled ? "An inventory needs at least one source" : `Remove ${source.name || "this source"}`;
    up.addEventListener("click", () => { draft.sources.splice(index - 1, 0, ...draft.sources.splice(index, 1)); redraw(); });
    down.addEventListener("click", () => { draft.sources.splice(index + 1, 0, ...draft.sources.splice(index, 1)); redraw(); });
    remove.addEventListener("click", () => { draft.sources.splice(index, 1); redraw(); });
    moves.append(up, down, remove);
    const grid = element("div", "source-fields");
    grid.append(...fields);
    box.append(grid, moves);
    return box;
  }

  function drawWhere() {
    const list = element("div", "source-cards");
    list.append(...draft.sources.map(sourceCard));
    const add = element("button", "button", "Add a source");
    add.type = "button";
    add.addEventListener("click", () => {
      draft.sources.push(newSource("files", draft.sources.map((source) => source.name)));
      drawWhere();
      where.querySelector(".source-card:last-child input")?.focus();
    });
    where.replaceChildren(list, add);
  }

  function drawCredentials() {
    credentials.replaceChildren(pickMany({
      options: credentialView.credentials.map((credential) => credential.name).sort(), chosen: draft.credentials, change: (list) => { draft.credentials = list; },
      placeholder: "Search the organization's credentials", label: "Add a credential", unknown: "Not a credential in this organization",
      none: "This organization has no credentials yet.",
    }));
  }

  function drawCollections() {
    collections.replaceChildren(pickMany({
      options: library.collections.map((item) => item.name), chosen: draft.collections, change: (list) => { draft.collections = list; },
      placeholder: "Search the library's collections", label: "Add a collection", unknown: "Not in this organization's library",
      none: "The library holds no collections yet; add them on the Environments page, Collections.",
    }));
  }

  function problem() {
    if (!inventory && !SLUG.test(draft.slug)) return "Give the inventory a folder name of lowercase letters, digits, dashes and underscores.";
    if (!inventory && listing.inventories.some((item) => item.slug === draft.slug)) return "There is already an inventory in that folder.";
    if (!draft.name.trim()) return "Give the inventory a name.";
    const slow = cache.input.validity.badInput ? "A whole number" : numberIn(cache.input.value, CACHE).problem;
    if (slow) return `Cache timeout: ${slow}`;
    return sourcesProblem(draft.sources);
  }

  const folder = () => (inventory ? inventory.folder : `${listing.folder}/${draft.slug}`);

  // ``direct`` saves at once when nothing stands in the way (Save); without it the change is
  // shown first (Review the change).
  async function review(fromForm, direct = false) {
    note.hidden = true;
    if (!inventory && !fromForm) {
      // The example of the kind chosen above; its folder is named after it.
      openExample(container, organization, {
        kind: EXAMPLE_OF[kindOf(draft.sources)] ?? "inventory", name: SLUG.test(draft.slug) ? draft.slug : "",
        top: { name: draft.name }, place: (name) => `${listing.folder}/${name}/inventory.yml`, done,
      });
      return;
    }
    const found = fromForm ? problem() : "";
    if (found) {
      note.hidden = false;
      setText(note, found);
      if (found.startsWith("Cache timeout")) pointAt(cache.input);
      else pointAtMissing(container);
      return;
    }
    const path = `${folder()}/inventory.yml`;
    const written = fromForm ? inventoryYaml(draft) : null;
    const starting = !inventory && fromForm ? startingFiles(draft.sources) : [];
    if (starting.length) {
      // A new inventory starts with a file to fill in for each source of its own.
      const examples = await Promise.all(starting.map(([, kind]) => kind === "rules" ? rulesYaml({ patterns: [], rules: [] }) : readExample(kind).catch(() => "all: {}\n")));
      await reviewFiles(container, organization, {
        wanted: new Map([[path, written], ...starting.map(([file], index) => [`${folder()}/${file}`, examples[index]])]),
        focus: path, done: (saved) => done(saved, draft.slug), direct,
        back: () => openInventoryForm(container, organization, null, listing, done),
        textAddress: `config.html${inOrganization("", organization)}`,
      });
      return;
    }
    const response = await fetch(inOrganization(`api/config/file?path=${encodeURIComponent(path)}`, organization));
    const file = response.ok ? await response.json() : { text: "", base: "" };
    openEditor(container, organization, { ...file, path }, (saved) => done(saved, draft.slug), written, null,
               { review: fromForm, direct });
  }
  save.addEventListener("click", () => review(true, true));
  look.addEventListener("click", () => review(true));
  text.addEventListener("click", () => review(false));
  quit.addEventListener("click", () => done(false));

  drawHead();
  drawWhere();
  drawCredentials();
  drawCollections();
}
