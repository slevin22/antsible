// An inventory's groups and rules as the Groups editor holds them, and as the two files it
// writes: groups.yml (hosts added by hand and groups of chosen hosts, Ansible's YAML inventory
// format) and rules.yml (pattern groups and if/then rules, a config for Ansible's constructed
// plugin). Plain functions with no page, so they can be tested alone.
//
// Each rule becomes a Jinja expression of the shapes the server's allowlist accepts
// (inventory_rules.py). Reading rules.yml back into the builder only succeeds when writing what
// was read gives the same text again; anything else stays text.

// =============================================================================
// Imports
// =============================================================================

import { EMPTY_MAP, toYaml } from "./yamlout.js";


// =============================================================================
// Constants
// =============================================================================

export const HOST_NAME = "inventory_hostname";
// A host name as the hosts editor takes it; a group or variable name as Ansible takes it.
export const HOST     = /^[A-Za-z0-9_][A-Za-z0-9_.:[\]-]{0,120}$/;
// (Never one YAML would read as true, false or nothing.)
export const NAME     = /^(?!(?:true|false|yes|no|on|off|null|y|n)$)[A-Za-z][A-Za-z0-9_]{0,120}$/i;
// What a rule can ask of a variable, in the builder's words.
export const OPERATORS = [["equals", "equals"], ["matches", "matches (regex)"], ["contains", "contains"],
                          ["defined", "is defined"], ["undefined", "is not defined"],
                          ["less", "is less than"], ["more", "is greater than"]];
export const NO_VALUE  = new Set(["defined", "undefined"]);
const PLUGIN   = "ansible.builtin.constructed";
const HEADER   = ["# Groups and variables worked out from each host when the inventory is read, by Ansible's",
                  "# constructed plugin, from the hosts of the sources before this one. Written by Groups on",
                  "# the Inventory page; each expression is held to an allowlist (Guide: Inventories, Rules)."];
const NUMBER   = /^-?\d+(?:\.\d+)?$/;
const QUOTED   = "'(?:[^'\\\\]|\\\\.)*'";
const LITERAL  = `(?:${QUOTED}|-?\\d+(?:\\.\\d+)?|true|false)`;
const SUBJECT  = "[A-Za-z][A-Za-z0-9_]*";
const PATTERN_PART = new RegExp(`^${HOST_NAME} is match\\((${QUOTED})\\)$`);


// =============================================================================
// Helpers
// =============================================================================

// A glob as an anchored regex: * any run, ? one character, [...] kept ([!...] negated), and
// everything else as itself.
export function globToRegex(glob) {
  let out = "";
  for (let at = 0; at < glob.length; at += 1) {
    const char = glob[at];
    const close = char === "[" ? glob.indexOf("]", at + 2) : -1;
    if (char === "*") out += ".*";
    else if (char === "?") out += ".";
    else if (close !== -1) {
      const inside = glob.slice(at + 1, close);
      out += `[${inside.startsWith("!") ? `^${inside.slice(1)}` : inside}]`;
      at = close;
    } else out += /[\\.^$+(){}|[\]]/.test(char) ? `\\${char}` : char;
  }
  return `^${out}$`;
}

// Text as a Jinja string literal, and back.
export const jinjaText = (text) => `'${String(text).replace(/\\/g, "\\\\").replace(/'/g, "\\'")}'`;
const unquote = (quoted) => quoted.slice(1, -1).replace(/\\(.)/g, "$1");

// A value typed in the builder: numbers and true/false as themselves, anything else as text.
export const literal = (value) => (NUMBER.test(value) || value === "true" || value === "false" ? value : jinjaText(value));
const fromLiteral = (written) => (written.startsWith("'") ? unquote(written) : written);

// The regex a pattern group's row stands for, as Ansible's match test reads it (from the start).
export const patternRegex = (row) => (row.kind === "glob" ? globToRegex(row.pattern) : row.pattern);

// A test of host names for a pattern group's row, as Ansible's match test does it, for the
// preview; null when the pattern is not one JavaScript can read.
export function patternTester(row) {
  try {
    const found = new RegExp(row.kind === "glob" ? globToRegex(row.pattern) : `^(?:${row.pattern})`);
    return (name) => found.test(name);
  } catch {
    return null;
  }
}

// A rule's condition as a Jinja expression.
export function condition(rule) {
  const subject = rule.subject;
  const value = rule.value ?? "";
  switch (rule.op) {
    case "equals": return `${subject} == ${literal(value)}`;
    case "matches": return `${subject} is match(${jinjaText(value)})`;
    case "contains": return `${jinjaText(value)} in ${subject}`;
    case "defined": return `${subject} is defined`;
    case "undefined": return `${subject} is not defined`;
    default: {
      const sign = rule.op === "less" ? "<" : ">";
      return NUMBER.test(value) ? `${subject} | float ${sign} ${value}` : `${subject} ${sign} ${jinjaText(value)}`;
    }
  }
}

// Whether a rule's condition holds for a host as last read ({name, vars}), as Ansible would
// judge it, for the preview. Undefined variables never match, as Ansible skips them.
export function ruleApplies(rule, host) {
  const value = rule.subject === HOST_NAME ? host.name : host.vars?.[rule.subject];
  if (rule.op === "defined") return value !== undefined;
  if (rule.op === "undefined") return value === undefined;
  if (value === undefined) return false;
  const wanted = rule.value ?? "";
  const text = typeof value === "object" && value !== null ? JSON.stringify(value) : String(value);
  if (rule.op === "equals") return NUMBER.test(wanted) ? Number(value) === Number(wanted) && typeof value === "number" : text === wanted;
  if (rule.op === "contains") return Array.isArray(value) ? value.map(String).includes(wanted) : text.includes(wanted);
  if (rule.op === "matches") {
    try { return new RegExp(`^(?:${wanted})`).test(text); } catch { return false; }
  }
  const [left, right] = NUMBER.test(wanted) ? [Number(value), Number(wanted)] : [text, wanted];
  return rule.op === "less" ? left < right : left > right;
}

// Why a builder row cannot be written, or "".
export function ruleProblem(rule, index) {
  const which = `Rule ${index + 1}`;
  if (!NAME.test(rule.subject)) return `${which}: name the variable it looks at (letters, digits and _).`;
  if (!NO_VALUE.has(rule.op) && rule.value === "" && rule.op !== "equals") return `${which}: give the value to compare with.`;
  if (/\n/.test(rule.value ?? "") || /\n/.test(rule.to ?? "")) return `${which}: values are one line.`;
  if (!NAME.test(rule.target)) return `${which}: name the ${rule.action === "group" ? "group" : "variable"} (letters, digits and _).`;
  if (rule.action === "set" && rule.target === HOST_NAME) return `${which}: the host name cannot be changed.`;
  return "";
}

export function patternProblem(row, index) {
  const which = `Pattern group ${index + 1}`;
  if (!NAME.test(row.group)) return `${which}: name the group (letters, digits and _).`;
  if (!row.pattern || /\s/.test(row.pattern)) return `${which}: give a pattern, without spaces.`;
  if (!patternTester(row)) return `${which}: ${row.pattern} is not a regex that can be read.`;
  return "";
}

// The index of the bracket closing the one at ``start``, outside quoted text; -1 if none.
function closing(text, start) {
  let depth = 0;
  for (let at = start; at < text.length; at += 1) {
    const char = text[at];
    if (char === "'") {
      at += 1;
      while (at < text.length && text[at] !== "'") at += text[at] === "\\" ? 2 : 1;
    } else if (char === "(") depth += 1;
    else if (char === ")") {
      depth -= 1;
      if (!depth) return at;
    }
  }
  return -1;
}

// An expression's parts joined by " or ", outside brackets and quoted text.
function orParts(text) {
  const parts = [];
  let depth = 0, from = 0;
  for (let at = 0; at < text.length; at += 1) {
    const char = text[at];
    if (char === "'") {
      at += 1;
      while (at < text.length && text[at] !== "'") at += text[at] === "\\" ? 2 : 1;
    } else if (char === "(") depth += 1;
    else if (char === ")") depth -= 1;
    else if (!depth && text.startsWith(" or ", at)) {
      parts.push(text.slice(from, at));
      from = at + 4;
      at += 3;
    }
  }
  return [...parts, text.slice(from)];
}

// A condition the builder wrote, as {subject, op, value}; null for anything else.
function readCondition(text) {
  const shapes = [
    [new RegExp(`^(${SUBJECT}) == (${LITERAL})$`), (found) => ({ op: "equals", value: fromLiteral(found[2]) })],
    [new RegExp(`^(${SUBJECT}) is match\\((${QUOTED})\\)$`), (found) => ({ op: "matches", value: unquote(found[2]) })],
    [new RegExp(`^(${QUOTED}) in (${SUBJECT})$`), (found) => ({ subject: found[2], op: "contains", value: unquote(found[1]) })],
    [new RegExp(`^(${SUBJECT}) is defined$`), () => ({ op: "defined", value: "" })],
    [new RegExp(`^(${SUBJECT}) is not defined$`), () => ({ op: "undefined", value: "" })],
    [new RegExp(`^(${SUBJECT}) \\| float ([<>]) (-?\\d+(?:\\.\\d+)?)$`), (found) => ({ op: found[2] === "<" ? "less" : "more", value: found[3] })],
    [new RegExp(`^(${SUBJECT}) ([<>]) (${QUOTED})$`), (found) => ({ op: found[2] === "<" ? "less" : "more", value: unquote(found[3]) })],
  ];
  for (const [shape, read] of shapes) {
    const found = text.match(shape);
    if (!found) continue;
    const rule = { subject: found[1], ...read(found) };
    return condition(rule) === text ? rule : null;
  }
  return null;
}

// A variable's expression the builder wrote, as its rules (first written first); null else.
function readChain(text, variable) {
  const rules = [];
  let rest = text;
  while (rest !== variable) {
    if (!rest.startsWith("(") || closing(rest, 0) !== rest.length - 1) return null;
    const inner = rest.slice(1, -1);
    const value = inner.match(new RegExp(`^(${LITERAL}) if \\(`));
    if (!value) return null;
    const open = value[0].length - 1;
    const shut = closing(inner, open);
    if (shut === -1 || !inner.startsWith(" else ", shut + 1)) return null;
    const rule = readCondition(inner.slice(open + 1, shut));
    if (!rule) return null;
    rules.unshift({ ...rule, action: "set", target: variable, to: fromLiteral(value[1]) });
    rest = inner.slice(shut + 7);
  }
  return rules;
}

// One YAML scalar as written by yamlout (plain, or JSON-quoted), or in single quotes.
function scalarOf(text) {
  const trimmed = text.trim();
  if (trimmed.startsWith("\"")) {
    try { return JSON.parse(trimmed); } catch { return null; }
  }
  if (trimmed.startsWith("'")) return trimmed.endsWith("'") ? trimmed.slice(1, -1).replace(/''/g, "'") : null;
  return trimmed;
}

const bodyOf = (text) => {
  const lines = text.replace(/\s+$/, "").split("\n");
  const start = lines.findIndex((line) => line.trim() && !line.trimStart().startsWith("#"));
  return start === -1 ? "" : lines.slice(start).join("\n");
};


// =============================================================================
// Core logic
// =============================================================================

// Each group's condition: its pattern rows (as written, in order), then its rules, joined by
// "or"; groups in the order they first appear. Also the glob each pattern part came from.
export function groupConditions({ patterns, rules }) {
  const groups = new Map();
  const entry = (name) => {
    if (!groups.has(name)) groups.set(name, { parts: [], globs: [] });
    return groups.get(name);
  };
  for (const row of patterns) {
    const found = entry(row.group);
    found.parts.push(`${HOST_NAME} is match(${jinjaText(patternRegex(row))})`);
    if (row.kind === "glob") found.globs.push(row.pattern);
  }
  for (const rule of rules.filter((item) => item.action === "group")) entry(rule.target).parts.push(`(${condition(rule)})`);
  return groups;
}

// Each variable's expression: its rules nested, the lowest outermost (so it wins), the variable
// itself innermost (a host no rule applies to keeps its value; one without it is left so).
export function composeExpressions(rules) {
  const found = new Map();
  for (const rule of rules.filter((item) => item.action === "set")) {
    found.set(rule.target, `(${literal(rule.to ?? "")} if (${condition(rule)}) else ${found.get(rule.target) ?? rule.target})`);
  }
  return found;
}

// rules.yml as the builder writes it.
export function rulesYaml(model) {
  // use_vars_plugins: the rules see what group_vars/ and host_vars/ files set, as runs do.
  const lines = [...HEADER, `plugin: ${PLUGIN}`, "strict: false", "use_vars_plugins: true"];
  const groups = groupConditions(model);
  if (groups.size) {
    lines.push("groups:");
    for (const [name, { parts, globs }] of groups) {
      lines.push(...globs.map((glob) => `  # glob: ${glob}`), `  ${toYaml({ [name]: parts.join(" or ") })}`);
    }
  }
  const compose = composeExpressions(model.rules);
  if (compose.size) {
    lines.push("compose:");
    for (const [name, expression] of compose) lines.push(`  ${toYaml({ [name]: expression })}`);
  }
  return `${lines.join("\n")}\n`;
}

// rules.yml read back into the builder's pattern rows and rules, or null when it is not in the
// shapes the builder writes (it then stays text).
export function readRules(text) {
  if (!text.trim()) return { patterns: [], rules: [] };
  const lines = bodyOf(text).split("\n");
  const patterns = [], rules = [];
  let section = "", globs = [];
  for (const line of lines) {
    if (line === `plugin: ${PLUGIN}` || line === "strict: false" || line === "use_vars_plugins: true") continue;
    if (line === "groups:" || line === "compose:") {
      section = line.slice(0, -1);
      continue;
    }
    const glob = line.match(/^ {2}# glob: (\S+)$/);
    if (glob && section === "groups") {
      globs.push(glob[1]);
      continue;
    }
    const found = line.match(/^ {2}([A-Za-z][A-Za-z0-9_]*): (.+)$/);
    const expression = found ? scalarOf(found[2]) : null;
    if (!found || expression === null || !section) return null;
    const [, name] = found;
    if (section === "compose") {
      const chain = readChain(expression, name);
      if (!chain) return null;
      rules.push(...chain);
      continue;
    }
    for (const part of orParts(expression)) {
      const pattern = part.match(PATTERN_PART);
      if (pattern) {
        const regex = unquote(pattern[1]);
        const isGlob = globs.length && globToRegex(globs[0]) === regex;
        patterns.push(isGlob ? { group: name, kind: "glob", pattern: globs.shift() } : { group: name, kind: "regex", pattern: regex });
        continue;
      }
      if (!part.startsWith("(") || closing(part, 0) !== part.length - 1) return null;
      const rule = readCondition(part.slice(1, -1));
      if (!rule) return null;
      rules.push({ ...rule, action: "group", target: name, to: "" });
    }
    if (globs.length) return null;
  }
  const model = { patterns, rules };
  // Written before the builder added use_vars_plugins: true, a file is still the builder's (it
  // then gains the line, so its rules see group_vars/ and host_vars/ too).
  const plain = (body) => body.replace(/^use_vars_plugins: true\n/m, "");
  return plain(bodyOf(rulesYaml(model))) === plain(bodyOf(text)) ? model : null;
}

// Typed values from "Add hosts": numbers and true/false as such, the rest as text.
const typed = (value) => (NUMBER.test(value) ? Number(value) : value === "true" ? true : value === "false" ? false : value);

// Lines of "Add hosts" (a host name, then any key=value variables) as hosts, or the problem.
export function readHostLines(text) {
  const hosts = [];
  for (const [index, line] of text.split("\n").entries()) {
    const words = line.trim().split(/\s+/).filter(Boolean);
    if (!words.length) continue;
    const [name, ...pairs] = words;
    if (!HOST.test(name)) return { hosts: [], problem: `Line ${index + 1}: “${name}” is not a host name.` };
    const vars = {};
    for (const pair of pairs) {
      const at = pair.indexOf("=");
      if (at < 1 || !NAME.test(pair.slice(0, at))) return { hosts: [], problem: `Line ${index + 1}: “${pair}” is not name=value.` };
      vars[pair.slice(0, at)] = typed(pair.slice(at + 1));
    }
    hosts.push({ name, vars });
  }
  return { hosts, problem: "" };
}

// groups.yml as plain data → its hosts ({name, vars}, in order) and groups ({name, hosts,
// children, vars}) flat, and variables for all.
export function readStatic(data) {
  const hosts = new Map(), groups = new Map();
  let allVars = {};
  const visit = (name, body) => {
    if (name !== "all" && name !== "ungrouped" && !groups.has(name)) groups.set(name, { name, hosts: [], children: [], vars: {} });
    if (!body || typeof body !== "object") return;
    const group = groups.get(name);
    for (const [host, vars] of Object.entries(body.hosts ?? {})) {
      hosts.set(host, { name: host, vars: { ...(hosts.get(host)?.vars ?? {}), ...(vars ?? {}) } });
      if (group && !group.hosts.includes(host)) group.hosts.push(host);
    }
    if (name === "all") allVars = { ...allVars, ...(body.vars ?? {}) };
    else if (group) Object.assign(group.vars, body.vars ?? {});
    for (const [child, inner] of Object.entries(body.children ?? {})) {
      if (group && child !== "ungrouped" && !group.children.includes(child)) group.children.push(child);
      visit(child, inner);
    }
  };
  for (const [name, body] of Object.entries(data ?? {})) visit(name, body);
  return { hosts: [...hosts.values()], groups: [...groups.values()], allVars };
}

// groups.yml as written: each host with its variables once (in the first group it is in, or
// under all when it is in none), every group under all's children, flat.
export function staticYaml({ hosts, groups, allVars = {} }) {
  const written = new Set();
  const entry = (name) => {
    if (written.has(name)) return EMPTY_MAP;
    written.add(name);
    const vars = hosts.find((host) => host.name === name)?.vars ?? {};
    return Object.keys(vars).length ? vars : EMPTY_MAP;
  };
  const children = {};
  for (const group of groups) {
    const body = {
      hosts: group.hosts.length ? Object.fromEntries(group.hosts.map((name) => [name, entry(name)])) : undefined,
      vars: Object.keys(group.vars ?? {}).length ? group.vars : undefined,
      children: group.children?.length ? Object.fromEntries(group.children.map((name) => [name, EMPTY_MAP])) : undefined,
    };
    children[group.name] = body.hosts || body.vars || body.children ? body : EMPTY_MAP;
  }
  const loose = hosts.filter((host) => !groups.some((group) => group.hosts.includes(host.name)));
  const all = {
    hosts: loose.length ? Object.fromEntries(loose.map((host) => [host.name, entry(host.name)])) : undefined,
    vars: Object.keys(allVars).length ? allVars : undefined,
    children: Object.keys(children).length ? children : undefined,
  };
  return `${toYaml({ all: all.hosts || all.vars || all.children ? all : EMPTY_MAP })}\n`;
}
