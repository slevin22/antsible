// Making or changing an inventory's settings in the GUI: its name, and where its hosts come
// from (its own files, a project's file, a filter of another inventory, or several combined),
// with the credentials its dynamic sources need. A new inventory of its own files also gets a starting
// hosts.yml. Everything is written through the reviewed editor.

// =============================================================================
// Imports
// =============================================================================

import { element, setText }    from "./dom.js";
import { choice, input, labelled, backBar } from "./forms.js";
import { openEditor }          from "./editor.js";
import { reviewFiles }         from "./filereview.js";
import { inOrganization }      from "./orgs.js";
import { pickMany }            from "./pickmany.js";
import { toYaml }              from "./yamlout.js";


// =============================================================================
// Constants
// =============================================================================

const SLUG  = /^[a-z0-9][a-z0-9-]{0,62}$/;
const KINDS = [["files", "Its own hosts and sources"], ["source", "A file in a project"],
               ["filtered", "Some hosts of another inventory"], ["combined", "Several inventories together"]];

export const INVENTORY_EXAMPLE = (name = "Datacenter") => `# An inventory: where hosts come from. Its hosts/ folder is Ansible's own inventory folder.
name: ${JSON.stringify(name)}

# description: What these hosts are, in a sentence.
# credentials: [cloud-token]            # Credentials a dynamic source in hosts/ needs, such as a cloud token.
#
# Instead of its own hosts/ folder, one of:
# source: { project: website, path: inventory/production.yml }   # A file in a project.
# from: datacenter               # Some hosts of another inventory,
# limit: "web:&prod"             # those matching this host pattern.
# combine: [datacenter, cloud]   # Several inventories as one.
`;

export const HOSTS_EXAMPLE = `# Hosts and groups, in Ansible's YAML inventory format.
all:
  children:
    web:
      hosts:
        web01: {}

# More hosts and groups:
#     db:
#       hosts:
#         db01: { ansible_host: 10.0.0.21 }
#     prod:
#       children:
#         web: {}
#         db: {}
#
# Variables go in group_vars/<group>.yml and host_vars/<host>.yml beside this file.
# Dynamic sources are other files here, such as aws_ec2.yml (plugin: amazon.aws.aws_ec2).
`;


// =============================================================================
// Helpers
// =============================================================================

// The inventory's settings as the text of its inventory.yml.
export function inventoryYaml(inventory) {
  return `${toYaml({
    name: inventory.name, description: inventory.description,
    source: inventory.kind === "source" ? { project: inventory.source.project,
      repository: inventory.source.repository || undefined, path: inventory.source.path } : undefined,
    from: inventory.kind === "filtered" ? inventory.from : undefined,
    limit: inventory.kind === "filtered" ? inventory.limit : undefined,
    combine: inventory.kind === "combined" ? inventory.combine : undefined,
    credentials: inventory.credentials,
  })}\n`;
}


// =============================================================================
// Core logic
// =============================================================================

// ``inventory`` is its view, or null for a new one; ``listing`` the reply of api/inventories.
export async function openInventoryForm(container, organization, inventory, listing, done) {
  const [projects, credentialView] = await Promise.all([
    fetch(inOrganization("api/projects", organization)).then((reply) => (reply.ok ? reply.json() : [])).catch(() => []),
    fetch(inOrganization("api/credentials", organization)).then((reply) => (reply.ok ? reply.json() : { credentials: [] })).catch(() => ({ credentials: [] })),
  ]);
  const draft = structuredClone(inventory ?? { slug: "", name: "", description: "", kind: "files",
                                               source: {}, from: "", limit: "", combine: [], credentials: [] });
  draft.source = { project: "", repository: "", path: "", ...draft.source };
  const head  = element("div", "builder-head");
  const where = element("div", "builder-head");
  const credentials = element("div");
  const note  = element("p", "small failed");
  note.hidden = true;
  const save  = element("button", "button-primary", "Review and save");
  const text  = element("button", "button", inventory ? "Edit the file as text" : "Start from an example");
  const quit  = element("button", "button", "Cancel");
  for (const button of [save, text, quit]) button.type = "button";
  const actions = element("div", "form-actions");
  actions.append(save, text, quit);
  container.replaceChildren(backBar(() => done(false)), head, element("h3", "section-title", "Where its hosts come from"), where,
                            element("h3", "section-title", "Credentials its sources need"), credentials, note, actions);
  const others = listing.inventories.filter((item) => item.slug !== draft.slug);

  function drawHead() {
    const name = input(draft.name, "Datacenter");
    name.addEventListener("input", () => { draft.name = name.value; });
    const about = input(draft.description, "What these hosts are");
    about.addEventListener("input", () => { draft.description = about.value; });
    head.replaceChildren(labelled("Name", name), labelled("Description", about));
    if (!inventory) {
      const slug = input(draft.slug, "datacenter");
      slug.addEventListener("input", () => { draft.slug = slug.value.trim(); });
      head.append(labelled("Folder name", slug, "Lowercase letters, digits and dashes; templates name it"));
    }
  }

  function drawWhere() {
    const kind = choice(KINDS, draft.kind);
    kind.addEventListener("change", () => { draft.kind = kind.value; drawWhere(); });
    const parts = [labelled("Hosts come from", kind)];
    if (draft.kind === "files") {
      parts.push(element("p", "small muted", "Its hosts/ folder: hosts and groups (Edit hosts), variables, and dynamic source files such as aws_ec2.yml."));
    } else if (draft.kind === "source") {
      if (!draft.source.project) draft.source.project = projects[0]?.slug ?? "";
      const project = choice(projects.map((item) => [item.slug, item.name]), draft.source.project);
      const repositories = projects.find((item) => item.slug === draft.source.project)?.repositories ?? [];
      project.addEventListener("change", () => { draft.source.project = project.value; draft.source.repository = ""; drawWhere(); });
      parts.push(labelled("Project", project));
      if (repositories.length > 1) {
        if (!draft.source.repository) draft.source.repository = repositories[0].name;
        const repository = choice(repositories.map((item) => [item.name, item.name]), draft.source.repository);
        repository.addEventListener("change", () => { draft.source.repository = repository.value; });
        parts.push(labelled("Repository", repository));
      }
      const path = input(draft.source.path, "inventory/production.yml");
      path.addEventListener("input", () => { draft.source.path = path.value.trim(); });
      parts.push(labelled("File", path, "Its path in the repository"));
    } else if (draft.kind === "filtered") {
      if (!draft.from) draft.from = others[0]?.slug ?? "";
      const from = choice(others.map((item) => [item.slug, item.name]), draft.from);
      from.addEventListener("change", () => { draft.from = from.value; });
      const limit = input(draft.limit, "web:&prod");
      limit.addEventListener("input", () => { draft.limit = limit.value.trim(); });
      parts.push(labelled("Hosts of", from), labelled("Matching", limit, "An Ansible host pattern: web:&prod, db*, !staging"));
    } else {
      const picker = pickMany({
        options: others.map((item) => item.slug), chosen: draft.combine, change: (list) => { draft.combine = list; },
        labels: Object.fromEntries(others.map((item) => [item.slug, item.name])),
        placeholder: "Search the inventories", label: "Add an inventory", none: "There are no other inventories yet.",
      });
      parts.push(labelled("Inventories", picker, "Hosts in several are merged, as Ansible does"));
    }
    where.replaceChildren(...parts);
  }

  function drawCredentials() {
    credentials.replaceChildren(pickMany({
      options: credentialView.credentials.map((credential) => credential.name).sort(), chosen: draft.credentials, change: (list) => { draft.credentials = list; },
      placeholder: "Search the organization's credentials", label: "Add a credential", unknown: "Not a credential in this organization",
      none: "This organization has no credentials yet.",
    }));
  }

  function problem() {
    if (!inventory && !SLUG.test(draft.slug)) return "Give the inventory a folder name of lowercase letters, digits and dashes.";
    if (!inventory && listing.inventories.some((item) => item.slug === draft.slug)) return "There is already an inventory in that folder.";
    if (!draft.name.trim()) return "Give the inventory a name.";
    if (draft.kind === "source" && (!draft.source.project || !draft.source.path)) return "Choose the project and the file.";
    if (draft.kind === "filtered" && (!draft.from || !draft.limit)) return "Choose the inventory and a host pattern.";
    if (draft.kind === "combined" && draft.combine.length < 2) return "Choose at least two inventories.";
    return "";
  }

  const folder = () => (inventory ? inventory.folder : `${listing.folder}/${draft.slug}`);

  async function review(fromForm) {
    note.hidden = true;
    const found = fromForm ? problem() : !inventory && !SLUG.test(draft.slug) ? "Give the inventory a folder name of lowercase letters, digits and dashes." : "";
    if (found) {
      note.hidden = false;
      setText(note, found);
      return;
    }
    const path = `${folder()}/inventory.yml`;
    const written = fromForm ? inventoryYaml(draft) : inventory ? null : INVENTORY_EXAMPLE(draft.name || undefined);
    if (!inventory && draft.kind === "files" && fromForm) {
      // A new inventory of its own files starts with a hosts.yml to fill in.
      await reviewFiles(container, organization, {
        wanted: new Map([[path, written], [`${folder()}/hosts/hosts.yml`, HOSTS_EXAMPLE]]),
        focus: path, done: (saved) => done(saved, draft.slug),
        back: () => openInventoryForm(container, organization, null, listing, done),
        textAddress: `config.html${inOrganization("", organization)}`,
      });
      return;
    }
    const response = await fetch(inOrganization(`api/config/file?path=${encodeURIComponent(path)}`, organization));
    const file = response.ok ? await response.json() : { text: "", base: "" };
    openEditor(container, organization, { ...file, path }, (saved) => done(saved, draft.slug), written, null,
               { review: fromForm });
  }
  save.addEventListener("click", () => review(true));
  text.addEventListener("click", () => review(false));
  quit.addEventListener("click", () => done(false));

  drawHead();
  drawWhere();
  drawCredentials();
}
