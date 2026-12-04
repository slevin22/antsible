// The instance's organizations: each one to open, and, for instance administrators, making a
// new one and deleting one. A new organization's org.yml is written through the code editor,
// which checks the change against the whole config and shows it before saving.

// =============================================================================
// Imports
// =============================================================================

import { confirmAction }                from "./confirm.js";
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

const peoplePage = (slug) => `people.html${inOrganization("", slug)}`;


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
  const listing = element("div", "chips");
  listing.append(...orgs.organizations.map((item) => {
    const link = element("a", "chip", item.name);
    link.href  = peoplePage(item.slug);
    link.title = `Open ${item.name}'s people and grants`;
    if (!orgs.admin) return link;
    const remove = element("button", "chip", "×");
    remove.type  = "button";
    remove.title = `Delete the organization ${item.name}, with everything in it`;
    remove.setAttribute("aria-label", remove.title);
    remove.addEventListener("click", () => deleteOrganization(item, problem));
    const holder = element("span", "org-chip");
    holder.append(link, remove);
    return holder;
  }));
  const problem = element("p", "small failed");
  problem.hidden = true;
  const about = element("p", "small muted", "Each is a folder under orgs/. Add people and grants on its People page.");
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
          if (saved) location.href = peoplePage(name);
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
      if (saved) location.href = peoplePage(fresh.slug);
      else drawOrganizations(node, orgs);
    }, newOrganizationYaml(fresh), null, { review: true, direct, onBack: () => drawOrganizations(node, orgs) });
  };
  make.addEventListener("click", () => create(false, true));
  look.addEventListener("click", () => create(false));
  example.addEventListener("click", () => create(true));
}
