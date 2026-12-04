// Making or changing a project in the GUI: a form for its name, description, owner and
// repositories. The form only writes the project's file: Save turns it into YAML in
// the code editor, which checks it against the whole config, shows the change and saves it.

// =============================================================================
// Imports
// =============================================================================

import { element, fillOptions, setText }        from "./dom.js";
import { backBar, folderFollows, folderName, input, labelled, numberField, numberIn, pointAt, radios } from "./forms.js";
import { openExample }                          from "./examples.js";
import { openEditor }                           from "./editor.js";
import { inOrganization }                       from "./orgs.js";
import { pickMany }                             from "./pickmany.js";
import { toYaml }                               from "./yamlout.js";


// =============================================================================
// Constants
// =============================================================================

const SLUG      = /^[a-z0-9][a-z0-9_-]{0,62}$/;
const REPO_NAME = /^[a-z0-9][a-z0-9_-]{0,30}$/;
const MAIN      = "main";
// How long runs are kept, as the server accepts it (config/kinds.py RUN_RETENTION).
const DAYS      = { min: 0, max: 36500 };
const KEEP      = { min: 0, max: 1_000_000 };


// =============================================================================
// Helpers
// =============================================================================

// The project as the text of its file: one repository as ``repository``, several by name.
export function projectYaml(project) {
  // A repository's layout (where it keeps playbooks, roles and collections) is kept as it is.
  const layout = (repository) => (repository.layout && Object.keys(repository.layout).length ? { layout: repository.layout } : {});
  const source = (repository) => (repository.kind === "path" ? { path: repository.path, ...layout(repository) }
    : { git: repository.address, branch: repository.branch || undefined, ...layout(repository) });
  const repositories = project.repositories.filter((repository) => (repository.kind === "path" ? repository.path : repository.address));
  const one = repositories.length === 1 && repositories[0].name === MAIN;
  return `${toYaml({
    name: project.name, description: project.description, owner: project.owner || undefined,
    ...(one ? { repository: source(repositories[0]) }
            : { repositories: Object.fromEntries(repositories.map((repository) => [repository.name, source(repository)])) }),
    collections: project.collections?.length ? [...project.collections].sort() : undefined,
    environment: project.environment && project.environment !== "default" ? project.environment : undefined,
    // What the organization's administrators allowed of ansible.cfg stays as it was.
    ansible_cfg: project.cfg_allowed?.length ? { allow: project.cfg_allowed } : undefined,
    retention: Object.fromEntries(Object.entries({ days: project.retention?.days, keep: project.retention?.keep })
      .filter(([, value]) => value !== undefined)),
  })}\n`;
}


// =============================================================================
// Core logic
// =============================================================================

// Open the form in ``container`` for ``project`` (its view from the server), or for a new one
// when it is null. ``done(saved, slug)`` closes it.
// ``available`` names the library's collections a project may tick; ``environments`` are the
// organization's environments ({slug, name}) a project may run in.
export function openProjectForm(container, organization, project, done, available = [], environments = []) {
  const draft = structuredClone(project ?? {
    slug: "", name: "", description: "", owner: "", file: "",
    repositories: [{ name: MAIN, kind: "git", address: "", branch: "" }], collections: [],
  });
  draft.collections ??= [];
  draft.environment ??= "default";
  draft.repositories = draft.repositories.map((repository) => ({ branch: "", address: "", path: "", ...repository }));

  const head  = element("div", "builder-head");
  const repos = element("div", "repo-rows");
  const note  = element("p", "small failed");
  note.hidden = true;
  const add   = element("button", "button", "Add a repository");
  const save  = element("button", "button-primary", "Save");
  const look  = element("button", "button", "Review the change");
  const text  = element("button", "button", "Edit as text");
  if (!project) text.textContent = "Start from an example";
  const quit  = element("button", "button", "Cancel");
  const actions = element("div", "form-actions");
  actions.append(save, look, add, text, quit);
  const ticks = element("div");
  const runsIn = element("select", "field");
  const choices = environments.length ? environments : [{ slug: "default", name: "Default" }];
  fillOptions(runsIn, [...choices.map((item) => [item.slug, item.name]),
                       ...(choices.some((item) => item.slug === draft.environment) ? [] : [[draft.environment, draft.environment]])]);
  runsIn.value = draft.environment;
  runsIn.addEventListener("change", () => { draft.environment = runsIn.value; });
  const where = labelled("Runs in", runsIn, "The environment its runs have installed; see Environments");
  container.replaceChildren(backBar(() => done(false), "Leave without saving", project ? `‹ ${project.name}` : "‹ Projects"), head, where, element("h3", "section-title", "Repositories"), repos,
                            element("h3", "section-title", "Collections from the library"), ticks, note, actions);

  function drawCollections() {
    const names = [...new Set([...available, ...draft.collections])].sort();
    if (!names.length) {
      const link = element("a", "", "Environments, Collections");
      link.href  = `environments.html${inOrganization("", organization)}#collections`;
      const empty = element("p", "small muted");
      empty.append("The library holds no collections yet. Add them in ", link, ".");
      ticks.replaceChildren(empty);
      return;
    }
    ticks.replaceChildren(pickMany({
      options: [...available].sort(), chosen: draft.collections, change: (list) => { draft.collections = list; },
      placeholder: "Search the library's collections", label: "Add a collection", unknown: "Not in the library",
    }));
  }

  // The retention boxes, kept to check them when the form is saved.
  let days;
  let keep;

  function drawHead() {
    const name = input(draft.name, "Website");
    name.addEventListener("input", () => { draft.name = name.value; });
    const about = input(draft.description, "What it holds, in a sentence");
    about.addEventListener("input", () => { draft.description = about.value; });
    const owner = input(draft.owner, "team:web-ops");
    owner.addEventListener("input", () => { draft.owner = owner.value.trim(); });
    draft.retention ??= {};
    // A wrong number leaves the setting unset; problem() then refuses to save it.
    days = numberField(draft.retention.days, { ...DAYS, unit: "days", placeholder: "The instance's", label: "Keep runs for",
                                               change: (value) => { draft.retention.days = value; } });
    keep = numberField(draft.retention.keep, { ...KEEP, unit: "runs", placeholder: "The instance's", label: "Keep at most",
                                               change: (value) => { draft.retention.keep = value; } });
    // A new project's folder name sits beside its name, since the two are chosen together.
    const naming = [labelled("Name", name, "", { required: true })];
    if (!project) {
      const folder = folderName(input(draft.slug, "website"));
      folder.addEventListener("input", () => { draft.slug = folder.value.trim(); });
      folderFollows(name, folder);
      naming.push(labelled("Folder name", folder, "Lowercase letters, digits, dashes and underscores", { required: true }));
    }
    head.replaceChildren(...naming, labelled("Description", about),
                         labelled("Owner", owner, "A team such as team:web-ops, or a person"),
                         labelled("Keep runs for", days, "Empty follows the instance's setting; 0: forever"),
                         labelled("Keep at most", keep, "Empty follows the instance's setting; 0: no limit"));
  }

  function drawRepositories() {
    const several = draft.repositories.length > 1;
    repos.replaceChildren(...draft.repositories.map((repository, index) => {
      const row  = element("div", "repo-row");
      const name = folderName(input(repository.name, "main"));
      name.disabled = !several;
      name.title = several ? "" : "A project with one repository calls it main";
      name.addEventListener("input", () => { repository.name = name.value.trim(); });
      // What was typed goes with the change of kind, so a path typed before choosing "Folder on
      // the server" is not lost.
      const kind = radios([["git", "Git address"], ["path", "Folder on the server"]], repository.kind, (value) => {
        if (value === "path" && !repository.path) repository.path = repository.address ?? "";
        if (value === "git" && !repository.address) repository.address = repository.path ?? "";
        repository.kind = value;
        drawRepositories();
      }, "Kind");
      const where = input(repository.kind === "path" ? repository.path : repository.address,
                          repository.kind === "path" ? "/srv/playbooks/website" : "https://git.example.com/web/site.git");
      where.addEventListener("input", () => {
        if (repository.kind === "path") repository.path = where.value.trim();
        else repository.address = where.value.trim();
      });
      const branch = input(repository.branch, repository.kind === "path" ? "" : "Its default branch");
      branch.disabled = repository.kind === "path";
      branch.addEventListener("input", () => { repository.branch = branch.value.trim(); });
      const remove = element("button", "button", "Remove");
      remove.type = "button";
      remove.disabled = draft.repositories.length === 1;
      remove.addEventListener("click", () => {
        draft.repositories.splice(index, 1);
        if (draft.repositories.length === 1) draft.repositories[0].name = MAIN;
        drawRepositories();
      });
      row.append(labelled("Name", name, "", { required: several }), labelled("Kind", kind),
                 labelled(repository.kind === "path" ? "Folder" : "Address", where,
                          repository.kind === "path" ? "Starts with /" : "https://, ssh:// or git@", { required: true }),
                 labelled("Branch", branch, repository.kind === "path" ? "Folders have no branch" : "Optional"),
                 remove);
      return row;
    }));
  }

  add.addEventListener("click", () => {
    let number = draft.repositories.length + 1;
    while (draft.repositories.some((repository) => repository.name === `repo-${number}`)) number += 1;
    draft.repositories.push({ name: `repo-${number}`, kind: "git", address: "", branch: "", path: "" });
    drawRepositories();
  });
  quit.addEventListener("click", () => done(false));

  // `direct` saves at once when nothing stands in the way (Save); without it the change is shown first.
  async function openText(fromForm, direct = false) {
    note.hidden = true;
    if (!project && !fromForm) {
      openExample(container, organization, {
        kind: "project", name: SLUG.test(draft.slug) ? draft.slug : "", top: { name: draft.name },
        place: (name) => `orgs/${organization}/projects/${name}/project.yml`, done,
      });
      return;
    }
    if (!project && !SLUG.test(draft.slug)) {
      note.hidden = false;
      setText(note, "Give the project a folder name of lowercase letters, digits, dashes and underscores.");
      pointAt(container.querySelector(".folder-name-box:not(:disabled)"));
      return;
    }
    if (draft.repositories.length > 1 && draft.repositories.some((repository) => !REPO_NAME.test(repository.name))) {
      note.hidden = false;
      setText(note, "Name each repository with lowercase letters, digits, dashes and underscores.");
      return;
    }
    const wrong = !fromForm ? "" : [["Keep runs for", days, DAYS], ["Keep at most", keep, KEEP]].map(([name, field, limits]) => {
      const found = field.input.validity.badInput ? "A whole number" : numberIn(field.input.value, limits).problem;
      return found ? `${name}: ${found}` : "";
    }).find(Boolean);
    if (wrong) {
      note.hidden = false;
      setText(note, wrong);
      pointAt(wrong.startsWith("Keep runs") ? days.input : keep.input);
      return;
    }
    const path = project ? draft.file : `orgs/${organization}/projects/${draft.slug}/project.yml`;
    const response = await fetch(inOrganization(`api/config/file?path=${encodeURIComponent(path)}`, organization));
    const file = response.ok ? await response.json() : { text: "", base: "" };
    openEditor(container, organization, { ...file, path }, (saved) => done(saved, draft.slug),
               fromForm ? projectYaml(draft) : null, null, { review: fromForm, direct });
  }
  save.addEventListener("click", () => openText(true, true));
  look.addEventListener("click", () => openText(true));
  text.addEventListener("click", () => openText(false));

  drawHead();
  drawRepositories();
  drawCollections();
}
