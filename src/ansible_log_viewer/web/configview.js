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
  if (rest) {
    const kind = QUOTED.test(rest) ? "text" : LITERALS.test(rest) ? "literal" : "plain";
    parts.push({ text: rest, kind });
  }
  if (note) parts.push({ text: note, kind: "comment" });
  return parts.filter((part) => part.text !== "");
}
