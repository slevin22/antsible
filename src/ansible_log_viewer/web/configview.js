// Decisions for the Config page: how files are grouped and how a line of YAML is colored.
// Nothing here touches the page.

// =============================================================================
// Constants
// =============================================================================

const ORG_FILE     = /^orgs\/[^/]+\/[^/]+$/;
const PROJECT_FILE = /^orgs\/[^/]+\/projects\/([^/]+)\//;

// A key at the start of a line, after any indent and list dash: `  - name: x` or `name:`.
const KEY      = /^(\s*(?:-\s+)?)([^\s#:'"][^:#]*?)(:)(?=\s|$)/;
const COMMENT  = /(^|\s)#.*$/;
const QUOTED   = /^\s*(["']).*\1\s*$/;
const LITERALS = /^\s*(true|false|null|~|-?\d+(?:\.\d+)?)\s*$/;


// =============================================================================
// Core logic
// =============================================================================

// Files in reading order: the instance, then the organization's own files, then each project's.
export function groupFiles(files) {
  const groups = new Map();
  const add    = (name, file) => {
    if (!groups.has(name)) groups.set(name, []);
    groups.get(name).push(file);
  };
  for (const file of files) {
    const project = file.path.match(PROJECT_FILE);
    if (file.kind === "instance")      add("Instance", file);
    else if (project)                  add(`Project ${project[1]}`, file);
    else if (ORG_FILE.test(file.path)) add("Organization", file);
    else                               add("Other", file);
  }
  return [...groups].map(([name, members]) => ({ name, files: members }));
}

// A file's name as shown in its group: the part after its organization or project folder.
export function shortName(path) {
  return path.replace(PROJECT_FILE, "").replace(/^orgs\/[^/]+\//, "");
}

// Inside a value: quoted text (with {{ templating }} picked out), keys of inline mappings,
// literals, and the brackets and commas between them.
const VALUE_TOKEN = /("(?:[^"\\]|\\.)*"|'(?:[^']|'')*')|(\{\{.*?\}\})|([A-Za-z0-9_.-]+)(?=:\s|:$)|((?<![\w.-])(?:true|false|null|~|-?\d+(?:\.\d+)?)(?![\w.-]))|([{}\[\],])/g;

function valueParts(value) {
  const parts = [];
  let last = 0;
  for (const found of value.matchAll(VALUE_TOKEN)) {
    if (found.index > last) parts.push({ text: value.slice(last, found.index), kind: "plain" });
    const [whole, quoted, template, key, literal] = found;
    if (quoted) parts.push(...quotedParts(quoted));
    else parts.push({ text: whole, kind: template ? "template" : key ? "key" : literal ? "literal" : "punct" });
    last = found.index + whole.length;
  }
  if (last < value.length) parts.push({ text: value.slice(last), kind: "plain" });
  return parts;
}

function quotedParts(quoted) {
  return quoted.split(/(\{\{.*?\}\})/).filter(Boolean)
    .map((text) => ({ text, kind: text.startsWith("{{") ? "template" : "text" }));
}

// The parts of one line of YAML, each with a kind the stylesheet colors: key, comment, text
// (quoted), literal (true, false, numbers), or plain. Good enough to read by; not a parser.
export function yamlParts(line) {
  const parts = [];
  let rest    = line;

  const comment = rest.match(COMMENT);
  let note      = "";
  if (comment && !/["']/.test(rest.slice(0, comment.index))) {
    note = rest.slice(comment.index + comment[1].length);
    rest = rest.slice(0, comment.index + comment[1].length);
  }

  const key = rest.match(KEY);
  if (key) {
    parts.push({ text: key[1], kind: "plain" }, { text: key[2], kind: "key" }, { text: key[3], kind: "plain" });
    rest = rest.slice(key[0].length);
  }
  if (rest) parts.push(...valueParts(rest));
  if (note) parts.push({ text: note, kind: "comment" });
  return parts.filter((part) => part.text !== "");
}

// A line's parts with its leading spaces split into indent steps, so each level can show a
// guide. Spaces stay spaces, so the text still lines up character for character.
export const INDENT_STEP = 2;

export function withGuides(parts) {
  const first = parts[0];
  const lead  = first?.text.match(/^ */)[0].length ?? 0;
  const steps = Math.floor(lead / INDENT_STEP);
  if (!steps) return parts;
  const guides = Array.from({ length: steps }, () => ({ text: " ".repeat(INDENT_STEP), kind: "guide" }));
  const rest   = first.text.slice(steps * INDENT_STEP);
  return [...guides, ...(rest ? [{ ...first, text: rest }] : []), ...parts.slice(1)];
}
