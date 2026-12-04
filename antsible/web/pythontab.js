// The Environments page's Python packages tab: every package the environments install (by the
// environment's own choice, or because a collection needs it), and looking one up on PyPI to
// add it to an environment.

// =============================================================================
// Imports
// =============================================================================

import { rowButton }                           from "./actionrow.js";
import { dataTable }                           from "./datatable.js";
import { addFact, element, fillOptions, linkTo, say } from "./dom.js";
import { environmentYaml }                     from "./envtab.js";
import { sizeText }                            from "./format.js";
import { labelled }                            from "./forms.js";
import { inOrganization }                      from "./orgs.js";
import { pickOne }                             from "./pickmany.js";


// =============================================================================
// Core logic
// =============================================================================

// Every package, once: the environments that install it, at which versions, and why.
export function drawPackageList(list, view) {
  const found = new Map();
  const entry = (name) => found.get(name) ?? found.set(name, { name, environments: new Set(), versions: new Set(), for: new Set() }).get(name);
  for (const environment of view.environments) {
    for (const [name, version] of Object.entries(environment.python)) {
      const item = entry(name);
      item.environments.add(environment.name);
      if (version) item.versions.add(version);
    }
    for (const [requirement, by] of Object.entries(environment.needed_by_collections)) {
      const item = entry(requirement.split(/[<>=!~; []/)[0]);
      item.environments.add(environment.name);
      for (const collection of by) item.for.add(collection);
    }
  }
  const rows = [...found.values()].map((item) => ({ name: item.name, environments: [...item.environments].sort(),
                                                    versions: [...item.versions], for: [...item.for].sort() }));
  dataTable(list, rows, {
    id: "python-packages", search: "Find packages", noun: "package", sort: "name", rowKey: (row) => row.name,
    select: {},
    empty: "No environment installs a Python package yet. Look one up and add it.", howTo: "library/python-packages", noMatch: "No package matches these filters.",
    columns: [
      { key: "name", label: "Package", value: (row) => row.name, className: "mono", fixed: true },
      { key: "versions", label: "Asked for", value: (row) => row.versions, className: "mono small" },
      { key: "environments", label: "Environments", value: (row) => row.environments, className: "small" },
      { key: "for", label: "Needed by", value: (row) => row.for, className: "small muted" },
    ],
    filters: [{ key: "environment", label: "Environment", kind: "select", all: "Every environment",
                options: () => view.environments.map((environment) => [environment.name, environment.name]),
                match: (row, value) => row.environments.includes(value) }],
  });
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
    // Hundreds of releases may exist: searched, not scrolled.
    let chosen = "latest";
    const version = pickOne({
      options: ["latest", ...found.versions], value: chosen, change: (item) => { chosen = item; },
      labels: { latest: `latest (${found.latest})` }, placeholder: "Search the versions", label: "Version",
    });
    const target = element("select", "field");
    fillOptions(target, editable.map((item) => [item.slug, item.name]));
    const add = rowButton("Review and add", "Show the environment's file with this package, then save it", "button-primary");
    add.addEventListener("click", () => {
      const environment = editable.find((item) => item.slug === target.value);
      context.edit(environment.file, environmentYaml(environment, { python: { [found.name]: chosen } }));
    });
    const row = element("div", "form-actions");
    row.append(labelled("Version", version), labelled("Add to", target), add);
    parts.push(row);
  } else if (context.view.can_edit) {
    parts.push(element("p", "small muted", "Make an environment first (Environments tab), then add packages to it."));
  }
  holder.replaceChildren(...parts);
}
