// Copying things made in Antsible: a template, workflow, inventory, project, environment,
// credential or credential type, under a name not yet taken, written through the same check
// as any change. One or several at once; one confirmation lists every copy.
//
// What a copy takes: a thing in a folder of its own takes the folder's files (an inventory its
// hosts/, groups and rules files and its sources), except a project, which takes its own file
// (repositories and settings) but not its templates, workflows or schedules. A credential takes
// its config, never its secret.

// =============================================================================
// Imports
// =============================================================================

import { confirmAction }  from "./confirm.js";
import { element }        from "./dom.js";
import { readFile }       from "./filereview.js";
import { plural }         from "./format.js";
import { inOrganization } from "./orgs.js";
import { send }           from "./session.js";
import { toYaml }         from "./yamlout.js";


// =============================================================================
// Constants
// =============================================================================

// A thing whose file has one of these names lives in a folder of its own, copied whole.
const OWN_FOLDER = /\/(?:project|template|workflow|schedule|inventory)\.ya?ml$/;
// What a project's folder holds that is not the project's own: never copied with it.
const PROJECT_PARTS = /^(?:templates|workflows|schedules)\//;


// =============================================================================
// Helpers
// =============================================================================

// The first of "<base>-copy", "<base>-copy-2", … that ``taken(candidate)`` is false for, with
// the number used (1 for the first).
export function freeName(base, taken) {
  for (let number = 1; ; number += 1) {
    const candidate = `${base}-copy${number === 1 ? "" : `-${number}`}`;
    if (!taken(candidate)) return { slug: candidate, number };
  }
}

// ``text`` with its top-level ``name:`` set to ``name`` (added first when it has none).
export function renamed(text, name) {
  const line = toYaml({ name });
  return /^name\s*:.*$/m.test(text) ? text.replace(/^name\s*:.*$/m, line) : `${line}\n${text}`;
}

// ``text`` (a credentials.yml) with the entry ``name`` (near ``line``) written again after
// itself as ``copy``.
export function copiedEntry(text, line, name, copy) {
  const lines = text.split("\n");
  const pattern = new RegExp(`^(\\s*)(["']?)${name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}\\2(\\s*:)`);
  let start = Math.min(Math.max(line - 1, 0), lines.length - 1);
  while (start > 0 && !pattern.test(lines[start])) start -= 1;
  if (!pattern.test(lines[start])) start = lines.findIndex((item) => pattern.test(item));
  if (start < 0) return null;
  const indent = lines[start].match(/^\s*/)[0];
  let end = start + 1;
  while (end < lines.length && (lines[end].trim() === "" || lines[end].match(/^\s*/)[0].length > indent.length)) end += 1;
  while (end > start + 1 && lines[end - 1].trim() === "") end -= 1;
  const block = [lines[start].replace(pattern, `$1${copy}$3`), ...lines.slice(start + 1, end)];
  return [...lines.slice(0, end), ...block, ...lines.slice(end)].join("\n");
}

const short = (path) => path.replace(/^orgs\/[^/]+\//, "");


// =============================================================================
// Core logic
// =============================================================================

// Copy ``items`` in ``organization``: each { name, file } (with ``line`` and ``credential``
// for a credential, named by its key or file). ``noun``/``nouns`` count them; ``note`` is said
// in the confirmation (that a credential's secret is not copied, say). Resolves
// { made: [{ name, copy, file }], refused } for the page's status line; ``refused`` is empty
// when the person chose not to.
export async function cloneMany(organization, { items, noun, nouns, note = "" }) {
  const listing = await fetch(inOrganization("api/config", organization)).then((reply) => reply.json());
  const paths   = new Set(listing.files.map((item) => item.path));
  const folders = new Set([...paths].flatMap((path) => path.split("/").slice(0, -1).map((_, index, parts) => `${parts.slice(0, index + 1).join("/")}/`)));
  const taken   = (path) => paths.has(path) || folders.has(path.endsWith("/") ? path : `${path}/`);
  const shared  = new Map();       // credentials.yml and the like: path → text being changed
  const files   = new Map();       // path → text of each new file
  const made    = [];
  const reserve = (path) => {
    paths.add(path);
    for (const [index] of path.split("/").entries()) folders.add(`${path.split("/").slice(0, index + 1).join("/")}/`);
  };
  for (const item of items) {
    if (item.credential && /\/credentials\.ya?ml$/.test(item.file)) {
      // An entry in credentials.yml: written again beside itself, under a free key.
      if (!shared.has(item.file)) shared.set(item.file, (await readFile(organization, item.file))?.text ?? "");
      const text = shared.get(item.file);
      const names = new Set(items.map((other) => other.name));
      const { slug } = freeName(item.name, (candidate) => names.has(candidate) || new RegExp(`^\\s*["']?${candidate}["']?\\s*:`, "m").test(text)
        || paths.has(item.file.replace(/credentials\.ya?ml$/, `credentials.d/${candidate}.yml`)));
      const next = copiedEntry(text, item.line ?? 0, item.name, slug);
      if (next === null) continue;
      shared.set(item.file, next);
      made.push({ name: item.name, copy: slug, file: item.file, entry: true });
      continue;
    }
    if (OWN_FOLDER.test(item.file)) {
      // A folder of its own: every file in it, at the same place in a new folder.
      const folder = item.file.replace(/[^/]+$/, "");
      const parent = folder.replace(/[^/]+\/$/, "");
      const base   = folder.slice(parent.length, -1).replace(/\.d$/, "");
      const split  = folder.endsWith(".d/");
      const { slug, number } = freeName(base, (candidate) => taken(`${parent}${candidate}${split ? ".d" : ""}/`)
        || taken(`${parent}${candidate}.yml`) || taken(`${parent}${candidate}.yaml`));
      const target = `${parent}${slug}${split ? ".d" : ""}/`;
      const project = /\/project\.ya?ml$/.test(item.file);
      const inside = [...paths].filter((path) => path.startsWith(folder)
        && !(project && PROJECT_PARTS.test(path.slice(folder.length))));
      const copy = `${item.name} copy${number === 1 ? "" : ` ${number}`}`;
      for (const path of inside) {
        const text = (await readFile(organization, path))?.text ?? "";
        files.set(`${target}${path.slice(folder.length)}`, path === item.file ? renamed(text, copy) : text);
      }
      for (const path of files.keys()) reserve(path);
      made.push({ name: item.name, copy, file: `${target}${item.file.slice(folder.length)}`, with: inside.length - 1 });
      continue;
    }
    // A file of its own: copied beside itself. A credential is named by its file.
    const parent = item.file.replace(/[^/]+$/, "");
    const [, base, ending] = item.file.slice(parent.length).match(/^(.*?)(\.ya?ml)$/) ?? [null, item.file.slice(parent.length), ""];
    const { slug, number } = freeName(base, (candidate) => taken(`${parent}${candidate}.yml`) || taken(`${parent}${candidate}.yaml`)
      || taken(`${parent}${candidate}.d/`) || (item.credential && [...shared.values()].some((text) => new RegExp(`^\\s*["']?${candidate}["']?\\s*:`, "m").test(text))));
    const text = (await readFile(organization, item.file))?.text ?? "";
    const copy = item.credential ? slug : `${item.name} copy${number === 1 ? "" : ` ${number}`}`;
    const path = `${parent}${slug}${ending}`;
    files.set(path, item.credential ? text : renamed(text, copy));
    reserve(path);
    made.push({ name: item.name, copy, file: path });
  }
  if (!made.length) return { made: [], refused: "Nothing could be cloned." };
  const wanted = [];
  for (const [path, text] of shared) wanted.push({ path, text, base: (await readFile(organization, path))?.base ?? "" });
  for (const [path, text] of files) wanted.push({ path, text, base: "" });
  const body = { org: organization, files: wanted, remove: [], remove_folders: [] };
  const checked = await send("api/config/check-many", body);
  const many = plural(made.length, noun, nouns);
  if (!checked.ok || checked.body.problems.length) {
    const found = checked.ok ? checked.body.problems : [{ file: "", line: 0, message: checked.body.error ?? "It could not be checked." }];
    const list = element("ul", "small removal-problems");
    list.append(...found.map((item) => element("li", "", item.file ? `${item.file}, line ${item.line}: ${item.message}` : item.message)));
    const detail = element("div");
    detail.append(element("p", "small muted", "Nothing was cloned. The copies would leave these problems:"), list);
    await confirmAction(`The ${many} could not be cloned`, detail, null, "Close", false);
    return { made: [], refused: `Nothing was cloned: ${found[0].message}` };
  }
  const list = element("ul", "small removal-list");
  list.append(...made.map((item) => {
    const line = element("li");
    line.append(element("strong", "", item.name), element("span", "muted", " as "), element("strong", "", item.copy),
                element("span", "muted", item.entry ? ` (a new entry in ${short(item.file)})`
                  : ` (${short(item.file)}${item.with ? `, with ${plural(item.with, "more file")}` : ""})`));
    return line;
  }));
  const detail = element("div");
  detail.append(list, ...(note ? [element("p", "small muted", note)] : []));
  if (!await confirmAction(`Clone ${many}?`, detail, `Clone ${many}`, "Cancel", false)) return { made: [], refused: "" };
  const saved = await send("api/config/save-many", body);
  if (saved.ok) return { made, refused: "" };
  return { made: [], refused: saved.body.error ?? `The server said ${saved.status}.` };
}
