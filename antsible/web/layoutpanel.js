// How a project's repository is laid out, and two ways to use one that does not fit Antsible's
// layout: Map (say where things are, in project.yml; nothing in the repository changes) or
// Adapt (the moves into Antsible's layout, as Git commands that make a branch for review).
// Inventory files it finds can each become an inventory in one step.

// =============================================================================
// Imports
// =============================================================================

import { rowButton }                  from "./actionrow.js";
import { addFact, element, setText }  from "./dom.js";
import { reviewFiles }                from "./filereview.js";
import { inventoryYaml }              from "./inventoryform.js";
import { inOrganization }             from "./orgs.js";
import { projectYaml }                from "./projectform.js";
import { toYaml }                     from "./yamlout.js";


// =============================================================================
// Helpers
// =============================================================================

const slugOf = (text) => text.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 60) || "inventory";

function list(items, empty) {
  if (!items.length) return element("span", "muted", empty);
  const holder = element("span", "mono small");
  holder.textContent = items.join(", ");
  return holder;
}


// =============================================================================
// Core logic
// =============================================================================

// ``project`` is its view from the server; ``done(saved)`` closes the panel.
export async function openLayout(container, organization, project, done, repository = "") {
  const name = repository || project.repositories[0]?.name;
  const query = new URLSearchParams({ slug: project.slug, repository: name });
  const reply = await fetch(inOrganization(`api/project/layout?${query}`, organization));
  const scan  = await reply.json();
  const back  = rowButton("Back to the project", "Close this and show the project again");
  back.addEventListener("click", () => done(false));
  if (!reply.ok) {
    const actions = element("div", "form-actions");
    actions.append(back);
    container.replaceChildren(element("p", "small failed", scan.error ?? "It could not be read."), actions);
    return;
  }
  const parts = [element("p", "small muted", `What the ${name} repository holds, and where. Antsible looks for playbooks at the top `
                         + "or in playbooks/, and for roles/ and collections/ at the top.")];
  if (project.repositories.length > 1) {
    const pick = element("select", "field");
    for (const item of project.repositories) pick.append(new Option(item.name, item.name, false, item.name === name));
    pick.addEventListener("change", () => openLayout(container, organization, project, done, pick.value));
    parts.push(pick);
  }
  const facts = element("dl", "facts");
  addFact(facts, "Playbooks", list(scan.playbooks.map((item) => `${item.folder || "(top)"}/ (${item.files.length})`), "None found"));
  addFact(facts, "Roles", list(scan.roles.map((item) => `${item || "(top)"}/`), "None found"));
  addFact(facts, "Collections", list(scan.collections.map((item) => `${item}/`), "None found"));
  addFact(facts, "Inventory files", list(scan.inventories, "None found"));
  const said = Object.entries(scan.ansible_cfg).map(([key, values]) => `${key}: ${values.join(", ")}`);
  if (said.length) addFact(facts, "Its ansible.cfg says", list(said, ""));
  parts.push(facts);

  const status = element("p", "small");
  if (scan.fits) {
    parts.push(element("p", "note small", "It already fits: nothing needs mapping or moving."));
  } else {
    // Map: use it as it is.
    const mapping = { ...scan.current, ...scan.layout };
    const map = element("section", "layout-choice");
    const yaml = element("pre", "mono small layout-yaml", toYaml({ layout: mapping }));
    map.append(element("h3", "section-title", "Map: use it as it is"),
               element("p", "small muted", `Adds this to the ${name} repository in project.yml. Nothing in the repository changes.`), yaml);
    if (project.can_edit) {
      const use = rowButton("Use this mapping", "Review the change to project.yml, then save it", "button-primary");
      use.addEventListener("click", () => {
        const draft = structuredClone(project);
        draft.repositories = draft.repositories.map((item) => (item.name === name ? { ...item, layout: mapping } : item));
        reviewFiles(container, organization, {
          wanted: [[project.file, projectYaml(draft)]], back: () => openLayout(container, organization, project, done, name),
          done: () => done(true), textAddress: `config.html${inOrganization("", organization)}#${encodeURIComponent(project.file)}`,
        });
      });
      map.append(use);
    }
    parts.push(map);

    // Adapt: move it into Antsible's layout.
    const adapt = element("section", "layout-choice");
    adapt.append(element("h3", "section-title", "Adapt: move it into Antsible's layout"));
    if (scan.moves.length) {
      const moves = element("ul", "small mono");
      moves.append(...scan.moves.map((item) => element("li", "", `${item.from}  →  ${item.to}`)));
      const commands = element("pre", "mono small layout-yaml", scan.commands);
      const copy = rowButton("Copy the commands", "Copy them to run in a clone of the repository");
      copy.addEventListener("click", () => navigator.clipboard?.writeText(scan.commands).then(() => setText(copy, "Copied")));
      adapt.append(element("p", "small muted", "Run these in a clone of the repository: they make a branch, antsible-layout, to review and merge. "
                           + "Antsible does not push to repositories itself. Before merging, check paths inside moved playbooks (vars_files, "
                           + "include_tasks, import_playbook) and in its ansible.cfg."), moves, commands, copy);
    } else {
      adapt.append(element("p", "small muted", "Nothing can be moved without guessing (several roles or collections folders, or "
                           + "playbooks with the same name); map it instead."));
    }
    parts.push(adapt);
  }

  // Inventory files, each offered as an inventory read from this project.
  if (scan.inventories.length && project.can_edit) {
    const offers = element("section", "layout-choice");
    offers.append(element("h3", "section-title", "Inventories"),
                  element("p", "small muted", "Each makes an inventory read from this file of the project."));
    for (const path of scan.inventories) {
      const make = rowButton(`Make an inventory from ${path}`, "Review the new inventory's file, then save it");
      make.addEventListener("click", () => {
        const slug = slugOf(`${project.slug}-${path.replace(/\/?(hosts|inventory)(\.\w+)?$/, "") || "hosts"}`);
        const text = inventoryYaml({ name: `${project.name} ${path}`, description: "", kind: "source",
                                     source: { project: project.slug, repository: project.repositories.length > 1 ? name : "", path } });
        reviewFiles(container, organization, {
          wanted: [[`orgs/${organization}/inventories/${slug}/inventory.yml`, text]],
          back: () => openLayout(container, organization, project, done, name), done: () => done(true),
          textAddress: `inventory.html${inOrganization("", organization)}`,
        });
      });
      offers.append(make);
    }
    parts.push(offers);
  }
  const actions = element("div", "form-actions");
  actions.append(back);
  container.replaceChildren(...parts, status, actions);
}
