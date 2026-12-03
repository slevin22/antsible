// The Library page's Python packages tab: every package the environments install (by the
// environment's own choice, or because a collection needs it), and looking one up on PyPI to
// add it to an environment.

// =============================================================================
// Imports
// =============================================================================

import { actionRow, rowButton }                from "./actionrow.js";
import { addFact, element, fillOptions, linkTo, say } from "./dom.js";
import { environmentYaml }                     from "./envtab.js";
import { sizeText }                            from "./format.js";
import { labelled }                            from "./forms.js";
import { inOrganization }                      from "./orgs.js";


// =============================================================================
// Core logic
// =============================================================================

// Every package, once, with the environments that install it and why.
export function drawPackageList(list, view) {
  const found = new Map();
  for (const environment of view.environments) {
    for (const [name, version] of Object.entries(environment.python)) {
      const entry = found.get(name) ?? found.set(name, []).get(name);
      entry.push(`${environment.name} (${version})`);
    }
    for (const [requirement, by] of Object.entries(environment.needed_by_collections)) {
      const name = requirement.split(/[<>=!~; []/)[0];
      const entry = found.get(name) ?? found.set(name, []).get(name);
      entry.push(`${environment.name}, for ${by.join(", ")}`);
    }
  }
  list.replaceChildren(...(found.size ? [...found].sort(([a], [b]) => a.localeCompare(b)).map(([name, uses]) =>
    actionRow({ body: [element("span", "home-run-name mono", name), element("span", "small muted", uses.join(" · "))], label: name }))
    : [element("p", "empty", "No environment installs a Python package yet. Look one up and add it.")]));
}

// Look a package up on PyPI and offer to add it to an environment, reviewed as a file change.
export async function lookUp(name, holder, note, context) {
  say(note, "Asking PyPI…");
  holder.replaceChildren();
  const response = await fetch(inOrganization(`api/pypi?name=${encodeURIComponent(name)}`, context.organization));
  const found = await response.json();
  if (!response.ok) {
    say(note, found.error ?? "PyPI could not be asked.");
    return;
  }
  say(note, "");
  const facts = element("dl", "facts");
  addFact(facts, "About", found.summary);
  addFact(facts, "Latest", found.latest);
  addFact(facts, "Download", found.size ? sizeText(found.size) : "");
  addFact(facts, "Needs Python", found.requires_python);
  addFact(facts, "On PyPI", linkTo(found.page, found.page, `Open ${found.name} on PyPI`));
  const editable = context.view.environments.filter((item) => !item.builtin);
  const parts = [element("h3", "section-title mono", found.name), facts];
  if (context.view.can_edit && editable.length) {
    const version = element("select", "field");
    fillOptions(version, [["latest", `latest (${found.latest})`], ...found.versions.map((item) => [item, item])]);
    const target = element("select", "field");
    fillOptions(target, editable.map((item) => [item.slug, item.name]));
    const add = rowButton("Review and add", "Show the environment's file with this package, then save it", "button-primary");
    add.addEventListener("click", () => {
      const environment = editable.find((item) => item.slug === target.value);
      context.edit(environment.file, environmentYaml(environment, { python: { [found.name]: version.value } }));
    });
    const row = element("div", "form-actions");
    row.append(labelled("Version", version), labelled("Add to", target), add);
    parts.push(row);
  } else if (context.view.can_edit) {
    parts.push(element("p", "small muted", "Make an environment first (Environments tab), then add packages to it."));
  }
  holder.replaceChildren(...parts);
}
