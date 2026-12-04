// What still uses a thing that was to be deleted, as links: the check names a file and says
// why ("Schedule “Nightly show” runs “show-hosts”, which is not a template here."); this turns
// each file into the page that shows the thing in it, and groups them under what they block:
// "Show hosts is still used by: Nightly show (schedule), release (workflow step)".

// =============================================================================
// Imports
// =============================================================================

import { element }        from "./dom.js";
import { inOrganization } from "./orgs.js";


// =============================================================================
// Helpers
// =============================================================================

const OWN_FOLDER = /\/(?:project|template|workflow|schedule|inventory)\.ya?ml$/;

// The name a thing's file gives it: its folder for a thing in a folder of its own (a .d
// folder too), else the file's name.
export function slugOf(file) {
  const path = OWN_FOLDER.test(file) ? file.replace(/\/[^/]+$/, "") : file;
  return path.split("/").pop().replace(/\.ya?ml$/, "").replace(/\.d$/, "");
}

// The thing a config file holds: its kind, its name, and the page that shows it (the file on
// Configurations for a kind with no page of its own). ``organization`` keeps the page in it.
export function thingAt(path, organization = "") {
  const on = (page, hash) => `${page}${inOrganization("", organization)}#${encodeURIComponent(hash).replace(/%2F/g, "/").replace(/%3A/g, ":")}`;
  const parts = path.replace(/^orgs\/[^/]+\//, "").split("/");
  const named = (index) => parts[index].replace(/\.ya?ml$/, "").replace(/\.d$/, "");
  // The thing a grouped file belongs to: the first part ending .yml or .d, under its kind's folder.
  const grouped = (from) => {
    const at = parts.findIndex((part, index) => index >= from && /\.(?:ya?ml|d)$/.test(part));
    return at < 0 ? null : named(at);
  };
  if (parts[0] === "projects" && parts.length > 2) {
    const project = parts[1];
    const slug = grouped(3);
    if (parts[2] === "templates" && slug) return { kind: "template", label: slug, href: on("launch.html", `${project}/${slug}`) };
    if (parts[2] === "workflows" && slug) return { kind: "workflow", label: slug, href: on("launch.html", `w:${project}/${slug}`) };
    if (parts[2] === "schedules" && slug) return { kind: "schedule", label: slug, href: on("schedules.html", `${project}/${slug}`) };
    if (/^project\.ya?ml$/.test(parts[2])) return { kind: "project", label: project, href: on("projects.html", project) };
  }
  if (parts[0] === "schedules" && parts[1]) return { kind: "schedule", label: named(1), href: on("schedules.html", `read:${named(1)}`) };
  if (parts[0] === "inventories" && parts[1]) return { kind: "inventory", label: parts[1], href: on("inventory.html", `i:${parts[1]}`) };
  if (parts[0] === "environments" && parts[1]) return { kind: "environment", label: named(1), href: on("environments.html", `environments/${named(1)}`) };
  if (parts[0] === "credential-types" && parts[1]) return { kind: "credential type", label: named(1), href: on("credentials.html", `type:${named(1)}`) };
  if (parts[0] === "credentials.d" && parts[1]) return { kind: "credential", label: named(1), href: on("credentials.html", named(1)) };
  return { kind: "file", label: parts.join("/"), href: `config.html${inOrganization("", organization)}#${encodeURIComponent(path)}` };
}

// One user of a thing, from a problem: a step or a schedule says its own name first.
function userOf(problem, organization) {
  const thing = thingAt(problem.file, organization);
  const own = problem.message.match(/^(Schedule|Step|Template|Workflow|Inventory|Credential|Project)\s+["“]([^"”]+)["”]/);
  if (own?.[1] === "Step" && thing.kind === "workflow") return { ...thing, kind: "workflow step", detail: own[2] };
  if (own && own[1].toLowerCase() === thing.kind) return { ...thing, label: own[2] };
  return thing;
}

// The check quotes names “so”, or "so" in older messages.
const quotes = (message, key) => message.includes(`“${key}”`) || message.includes(`"${key}"`);

function linkOf(user) {
  const link = element("a", "", user.label);
  link.href  = user.href;
  return link;
}


// =============================================================================
// Core logic
// =============================================================================

// Group the problems a delete met under the things being deleted that they name (``items``:
// [{ name, file, keys? }], a problem naming one of its keys in quotes belongs to it), each with
// links to what uses it; problems naming none of them are listed as they are. ``problems`` are
// { file, line, message } as the config check gives them.
export function usedByProblems(problems, items, organization = "") {
  const holder  = element("div", "used-by");
  const groups  = new Map();
  const others  = [];
  for (const problem of problems) {
    const item = problem.file && items.find((thing) => [...(thing.keys ?? []), thing.file ? slugOf(thing.file) : "", thing.name]
      .filter(Boolean).some((key) => quotes(problem.message, key)));
    if (!item) {
      others.push(problem);
      continue;
    }
    const users = groups.get(item) ?? new Map();
    const user  = userOf(problem, organization);
    const known = users.get(user.href + user.kind);
    if (known) {
      if (user.detail && !known.details.includes(user.detail)) known.details.push(user.detail);
      known.problems.push(problem);
    } else {
      users.set(user.href + user.kind, { ...user, details: user.detail ? [user.detail] : [], problems: [problem] });
    }
    groups.set(item, users);
  }
  for (const [item, users] of groups) holder.append(usedByLine(item.name, [...users.values()]));
  if (others.length) {
    const list = element("ul", "small removal-problems");
    list.append(...others.map((item) => element("li", "", item.file ? `${item.file}, line ${item.line}: ${item.message}` : item.message)));
    holder.append(list);
  }
  return holder;
}

// "``name`` is still used by: a (project), b (environment)", each a link to its page; a user's
// title is what the check said about it.
export function usedByLine(name, users) {
  const line = element("p", "small used-by-line");
  line.append(element("strong", "", name), " is still used by: ");
  users.forEach((user, index) => {
    if (index) line.append(", ");
    const link = linkOf(user);
    if (user.problems) link.title = user.problems.map((problem) => problem.message).join("\n");
    line.append(link, element("span", "muted", ` (${user.kind}${user.details?.length ? ` ${user.details.join(", ")}` : ""})`));
  });
  return line;
}
