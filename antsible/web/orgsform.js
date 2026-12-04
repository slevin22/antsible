// The instance's organizations: each one to open, and, for instance administrators, making a
// new one and deleting one. A new organization's org.yml is written through the code editor,
// which checks the change against the whole config and shows it before saving.

// =============================================================================
// Imports
// =============================================================================

import { confirmAction }                from "./confirm.js";
import { rowButton }                    from "./actionrow.js";
import { dataTable }                    from "./datatable.js";
import { element, setText, sayProblem } from "./dom.js";
import { folderFollows, folderName, input, labelled, pointAtMissing }  from "./forms.js";
import { openEditor }                   from "./editor.js";
import { openExample }                  from "./examples.js";
import { inOrganization }               from "./orgs.js";
import { send }                         from "./session.js";
import { toYaml }                       from "./yamlout.js";


// =============================================================================
// Constants
// =============================================================================

const SLUG = /^[a-z0-9][a-z0-9_-]{0,62}$/;


// =============================================================================
// Helpers
// =============================================================================

export function newOrganizationYaml(organization) {
  return `${toYaml({ name: organization.name, description: organization.description || undefined, members: [] })}\n`;
}

// The People page's This organization tab: its members, teams and who can do what.
const organizationPage = (slug) => `people.html${inOrganization("", slug)}#organization`;
// An organization whose files do not load opens on the Config page, which says what is wrong.
const configPage = (slug) => `config.html${inOrganization("", slug)}`;


// =============================================================================
// Core logic
// =============================================================================

// Deleting an organization takes everything with it, so its name must be typed to confirm.
async function deleteOrganization(item, problem) {
  const detail = element("div");
  const list = element("ul", "small");
  list.append(...["its config: projects, templates, workflows, schedules, inventories, credentials and environments",
                  "its secrets, in Antsible's vault", "its runs and workflow runs, and its activity log",
                  "the images built for its environments"].map((text) => element("li", "", text)));
  detail.append(element("p", "small", `Deleting ${item.name} removes, for good:`), list,
                element("p", "small muted", "Its config's removal is kept in the config history; the deletion is written to the server's log. Nothing else of it is kept."));
  const sure = await confirmAction(`Delete the organization ${item.name}?`, detail,
                                   `Delete ${item.name}`, "Keep it", true, item.name);
  if (!sure) return;
  const result = await send("api/orgs/delete", { org: item.slug, confirm: item.name });
  if (result.ok) {
    // Out of the deleted organization, back to this page in another.
    location.assign(new URL("organizations.html", location.href));
    return;
  }
  problem.hidden = false;
  sayProblem(problem, result.body, `The server said ${result.status}.`);
}

// Draw the organizations into ``node`` for ``orgs`` (the reply of api/orgs). Only instance
// administrators make or delete them; others see the ones they belong to.
export function drawOrganizations(node, orgs) {
  const anyOrganization = orgs.organizations[0]?.slug ?? "";
  const problem = element("p", "small failed");
  problem.hidden = true;
  // Every organization in the table engine; choosing one opens its This organization page.
  const listing = element("div");
  const open = (item) => { location.href = item.broken ? configPage(item.slug) : organizationPage(item.slug); };
  dataTable(listing, orgs.organizations, {
    id: "organizations", noun: "organization", sort: "name", search: "Find organizations",
    rowKey: (item) => item.slug, pick: open,
    columns: [
      { key: "name", label: "Name", fixed: true, value: (item) => item.name, render: (item) => {
        const link = element("a", "", item.name);
        link.href  = item.broken ? configPage(item.slug) : organizationPage(item.slug);
        link.title = item.broken ? `Open ${item.slug}'s files on the Config page, to see what is wrong`
          : `Open ${item.name}: its members, teams and who can do what`;
        return link;
      } },
      { key: "slug", label: "Folder", value: (item) => `orgs/${item.slug}/`, className: "mono small" },
      { key: "access", label: "Your access", value: (item) => (item.broken ? "" : item.admin ? "Administrator" : "Member"), className: "small" },
      { key: "state", label: "State", value: (item) => (item.broken ? "Its files do not load" : "Loaded"),
        render: (item) => element("span", item.broken ? "small failed" : "small muted", item.broken ? "Its files do not load" : "Loaded") },
    ],
    filters: orgs.admin ? [{ key: "state", label: "State", all: "Every state", options: () => [["Loaded", "Loaded"], ["Its files do not load", "Do not load"]],
                             match: (item, value) => (item.broken ? "Its files do not load" : "Loaded") === value }] : [],
    actions: orgs.admin ? (item) => {
      const remove = rowButton("Delete…", `Delete the organization ${item.name}, with everything in it`);
      remove.addEventListener("click", () => deleteOrganization(item, problem));
      return [remove];
    } : null,
    empty: "No organizations yet.", noMatch: "No organization matches.",
  });
  const about = element("p", "small muted", "Each is a folder under orgs/. Choose one to see its members, teams and who can do what.");
  if (!orgs.admin) {
    node.replaceChildren(listing, about);
    return;
  }

  const fresh = { slug: "", name: "", description: "" };
  const newOrg = element("div", "builder-head");
  const title = input("", "Operations");
  title.addEventListener("input", () => { fresh.name = title.value.trim(); });
  const slug = folderName(input("", "operations"));
  slug.addEventListener("input", () => { fresh.slug = slug.value.trim(); });
  folderFollows(title, slug);
  const description = input("", "What it looks after");
  description.addEventListener("input", () => { fresh.description = description.value; });
  newOrg.append(labelled("Name", title, "", { required: true }),
                labelled("Folder name", slug, "Lowercase letters, digits, dashes and underscores", { required: true }),
                labelled("Description", description));
  const make = element("button", "button-primary", "Save");
  const look = element("button", "button", "Review the change");
  for (const button of [make, look]) button.type = "button";
  const example = element("button", "button", "Start from an example");
  example.type = "button";
  const makeActions = element("div", "form-actions");
  makeActions.append(make, look, example);
  const note = element("p", "small failed");
  note.hidden = true;
  const editor = element("div", "builder");
  editor.hidden = true;

  const parts = [listing, problem, about, element("h2", "section-title", "New organization"),
                 newOrg, makeActions, note, editor];
  node.replaceChildren(...parts);

  const showEditor = () => {
    for (const part of parts.slice(0, -1)) part.hidden = true;
    editor.hidden = false;
  };
  // `direct` saves at once when nothing stands in the way (Save); without it the change is shown first.
  const create = (fromExample, direct = false) => {
    note.hidden = true;
    if (fromExample) {
      // The example in the editor, its folder named after its name: unless one was typed.
      showEditor();
      openExample(editor, anyOrganization, {
        kind: "organization", name: SLUG.test(fresh.slug) ? fresh.slug : "", top: { name: fresh.name, description: fresh.description },
        place: (name) => `orgs/${name}/org.yml`,
        done: (saved, name) => {
          if (saved) location.href = organizationPage(name);
          else drawOrganizations(node, orgs);
        },
      });
      return;
    }
    const wrong = !SLUG.test(fresh.slug) ? "Give it a folder name of lowercase letters, digits, dashes and underscores."
      : orgs.organizations.some((item) => item.slug === fresh.slug) ? "There is already an organization in that folder."
      : !fresh.name ? "Give it a name." : "";
    if (wrong) {
      note.hidden = false;
      setText(note, wrong);
      pointAtMissing(node);
      return;
    }
    showEditor();
    openEditor(editor, anyOrganization, { text: "", base: "", path: `orgs/${fresh.slug}/org.yml` }, async (saved) => {
      if (saved) location.href = organizationPage(fresh.slug);
      else drawOrganizations(node, orgs);
    }, newOrganizationYaml(fresh), null, { review: true, direct, onBack: () => drawOrganizations(node, orgs) });
  };
  make.addEventListener("click", () => create(false, true));
  look.addEventListener("click", () => create(false));
  example.addEventListener("click", () => create(true));
}
