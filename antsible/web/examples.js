// Example files, one of every kind, read from Antsible's own examples (antsible/examples/,
// served by api/examples), so what the pages offer and the files on disk never differ. Each is
// complete and loads as it is, in an organization called "example": the settings people
// usually want are set, the rest commented out with a word on what they do. A page starting a
// new file from one fills in what its form already knows (a name, a playbook).

// =============================================================================
// Constants
// =============================================================================

export const SLUG = /^[a-z0-9][a-z0-9_-]{0,62}$/;

const PLAIN = /^[A-Za-z0-9][A-Za-z0-9 _./@+-]*$/;
const WORDS = /^(true|false|yes|no|on|off|null|~)$/i;


// =============================================================================
// Helpers
// =============================================================================

// A YAML scalar written safely, quoted when plain text would be read differently.
function scalar(value) {
  const text = String(value ?? "");
  return PLAIN.test(text) && !WORDS.test(text) && !/:\s|\s#/.test(text) && !/^\d+(\.\d+)?$/.test(text)
    ? text : JSON.stringify(text);
}

// A name as a file or folder name: lowercase letters, digits, dashes and underscores.
export function slugOf(name) {
  return String(name ?? "").toLowerCase().normalize("NFKD").replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+/, "").slice(0, 63).replace(/-+$/, "");
}

// The value of a file's top-level ``name:``, or "".
export function nameIn(text) {
  const found = /^name:[ \t]*(.*?)[ \t]*$/m.exec(text ?? "");
  if (!found) return "";
  const value = found[1].replace(/\s+#.*$/, "");
  if (/^".*"$/.test(value)) {
    try { return JSON.parse(value); } catch { return value.slice(1, -1); }
  }
  return /^'.*'$/.test(value) ? value.slice(1, -1).replaceAll("''", "'") : value;
}

// An example with what a form knows put in: each of ``top`` replaces the value of that
// top-level setting (name, playbook…) and each of ``anywhere`` that setting at any depth (a
// workflow step's run:). Empty values, and settings the example does not set, are left as
// they are; commented-out lines are never touched.
export function fillExample(text, top = {}, anywhere = {}) {
  let filled = text;
  for (const [key, value] of Object.entries(top)) {
    if (value === undefined || value === null || value === "") continue;
    filled = filled.replace(new RegExp(`^${key}:.*$`, "m"), `${key}: ${scalar(value)}`);
  }
  for (const [key, value] of Object.entries(anywhere)) {
    if (value === undefined || value === null || value === "") continue;
    filled = filled.replace(new RegExp(`^([ \\t]*)${key}:[ \\t]+[^\\s#{"'][^\\n]*$`, "gm"), `$1${key}: ${scalar(value)}`);
  }
  return filled;
}

// Which example fits a config file, by where it is (and, for an inventory, what it says):
// "template", "inventory-source"… or "" when none does (a survey question in a .d folder, a
// shared piece).
export function exampleKindOf(path, text = "") {
  if (path === "instance.yml") return "instance";
  if (/^preferences\//.test(path)) return "preferences";
  const inside = /^orgs\/[a-z0-9][a-z0-9_-]*\/(.+)$/.exec(path ?? "")?.[1] ?? "";
  const kinds = [
    [/^org\.ya?ml$/, "organization"],
    [/^credentials\.ya?ml$/, "credentials"],
    [/^credentials\.d\/[^/]+\.ya?ml$/, "credential"],
    [/^credential-types\/[^/]+\.ya?ml$/, "credential-type"],
    [/^library\.ya?ml$/, "library"],
    [/^environments\/[^/]+\.ya?ml$/, "environment"],
    [/^schedules\/(?:[^/]+(?<!\.d)\/)*[^/]+\.ya?ml$/, "inventory-read"],
    [/^inventories\/[^/]+\/hosts\/hosts\.ya?ml$/, "hosts"],
    [/^inventories\/[^/]+\/hosts\/(?:group|host)_vars\/[^/]+\.ya?ml$/, "group-vars"],
    [/^inventories\/[^/]+\/hosts\/[^/]+\.ya?ml$/, "inventory-plugin"],
    [/^projects\/[^/]+\/project\.ya?ml$/, "project"],
    [/^projects\/[^/]+\/templates\/(?:[^/]+(?<!\.d)\/)*(?:[^/.]+\.ya?ml|[^/]+\.d\/template\.ya?ml)$/, "template"],
    [/^projects\/[^/]+\/workflows\/(?:[^/]+(?<!\.d)\/)*(?:[^/.]+\.ya?ml|[^/]+\.d\/workflow\.ya?ml)$/, "workflow"],
    [/^projects\/[^/]+\/schedules\/(?:[^/]+(?<!\.d)\/)*[^/]+\.ya?ml$/, "schedule"],
  ];
  if (/^inventories\/[^/]+\/inventory\.ya?ml$/.test(inside)) {
    return /^sources:/m.test(text) ? "inventory-sources"
      : /^source:/m.test(text) ? "inventory-source" : /^from:/m.test(text) ? "inventory-filtered"
      : /^combine:/m.test(text) ? "inventory-combined" : "inventory";
  }
  return kinds.find(([pattern]) => pattern.test(inside))?.[1] ?? "";
}


// =============================================================================
// Core logic
// =============================================================================

// The example of one kind ("template", "workflow"…), as text. Read once a page.
const read = new Map();
export function readExample(kind) {
  if (!read.has(kind)) {
    read.set(kind, fetch(`api/examples?kind=${encodeURIComponent(kind)}`)
      .then((reply) => (reply.ok ? reply.json() : Promise.reject(new Error(`The example could not be read (${reply.status}).`))))
      .then((body) => body.text)
      .catch((error) => { read.delete(kind); throw error; }));
  }
  return read.get(kind);
}

// Open the code editor in ``container`` on a new file started from the example of ``kind``,
// with ``top`` and ``anywhere`` filled in (see fillExample). ``place(name)`` is the file's path
// for a file name. The file is named ``name`` when given, else after the example's name: line,
// and follows that line as it is changed until the file name itself is changed; a name must
// match ``pattern`` (``explain`` says how in words) to be saved. ``done(saved, name)`` is told
// the name it was saved under.
export async function openExample(container, organization, { kind, place, name = "", top = {}, anywhere = {}, pattern = SLUG, explain, follow = true, done }) {
  const { openEditor } = await import("./editor.js");
  let text = "";
  let problem = "";
  try {
    text = fillExample(await readExample(kind), top, anywhere);
  } catch (error) {
    problem = error.message;
  }
  const start = name || slugOf(nameIn(text)) || `new-${kind}`;
  return openEditor(container, organization, { text: "", base: "", path: place(start) }, done, text, null,
                    { newFile: { place, name: start, pattern, explain, follow: follow && !name, problem } });
}
