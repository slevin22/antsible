// Writing YAML from plain values, the way a person would write a config file: block mappings
// (short ones of plain values inline), lists one item a line, and text quoted only when it has
// to be.

// =============================================================================
// Constants
// =============================================================================

const INDENT     = "  ";
const PLAIN_TEXT = /^[A-Za-z_./][A-Za-z0-9_ ./,:@+-]*$/;
const RESERVED   = /^(?:true|false|yes|no|on|off|null|~|y|n)$/i;
const INLINE_MAX = 60;

// An empty mapping that is written ({}) rather than left out, as Ansible inventories need for
// "this host, nothing more".
export const EMPTY_MAP = Object.freeze({});


// =============================================================================
// Helpers
// =============================================================================

// ``flow`` is true inside { } or [ ], where commas and brackets would end the value.
function scalar(value, flow = false) {
  if (value === null || value === undefined) return "null";
  if (typeof value === "boolean" || typeof value === "number") return String(value);
  const text = String(value);
  // A leading digit reads as a number, except in dotted forms such as 10.1.0.11 or 9.5.0.
  if (/^\d+(\.\d+){2,}$/.test(text)) return text;
  const plain = PLAIN_TEXT.test(text) && !RESERVED.test(text) && !text.endsWith(" ")
             && !text.includes(": ") && !text.endsWith(":") && !/^\d/.test(text)
             && !(flow && /[,[\]{}]/.test(text));
  return plain ? text : JSON.stringify(text);
}

const isScalar = (value) => value === null || typeof value !== "object";

const isEmpty = (value) => value !== EMPTY_MAP && (value === undefined || value === "" || (Array.isArray(value) && !value.length)
  || (value !== null && typeof value === "object" && !Array.isArray(value) && !Object.keys(value).length));

function inline(value, flow = false) {
  if (value === EMPTY_MAP) return "{}";
  if (Array.isArray(value)) return value.length ? `[${value.map((item) => inline(item, true)).join(", ")}]` : "[]";
  if (!isScalar(value)) {
    const entries = Object.entries(value).filter(([, item]) => !isEmpty(item));
    return entries.length ? `{ ${entries.map(([key, item]) => `${key}: ${inline(item, true)}`).join(", ")} }` : "{}";
  }
  return scalar(value, flow);
}

// Text over several lines is written as a block (| keeps a last line break, |- drops it),
// unless a line has leading spaces on its first line or trailing spaces YAML would lose.
const isBlockText = (value) => typeof value === "string" && value.includes("\n")
  && !/^\s/.test(value) && !/[ \t]\n|[ \t]$/.test(value);

function blockText(text, pad) {
  const kept = text.endsWith("\n");
  const body = (kept ? text.slice(0, -1) : text).split("\n").map((line) => `${pad}${INDENT}${line}`);
  return [kept ? "|" : "|-", ...body];
}

// Only a mapping of plain values fits on one line; a list never does, so each item has its own.
function fitsInline(value) {
  if (isScalar(value)) return !isBlockText(value);
  if (value === EMPTY_MAP) return true;
  if (Array.isArray(value)) return false;
  return Object.values(value).every((item) => isScalar(item) && !isBlockText(item)) && inline(value).length <= INLINE_MAX;
}

// One item of a list, as lines at ``depth``: "- value", or a mapping whose first entry shares
// the dash's line, or a list inside a list.
function listItem(item, depth) {
  const pad = INDENT.repeat(depth);
  if (isBlockText(item)) {
    const [marker, ...body] = blockText(item, pad);
    return [`${pad}- ${marker}`, ...body];
  }
  if (fitsInline(item)) return [`${pad}- ${inline(item)}`];
  if (Array.isArray(item)) return [`${pad}-`, ...item.flatMap((inner) => listItem(inner, depth + 1))];
  const inner = toYaml(item, depth + 1);
  if (!inner) return [`${pad}- {}`];
  return [`${pad}- ${inner.slice(pad.length + INDENT.length)}`];
}


// =============================================================================
// Core logic
// =============================================================================

// YAML text for a mapping. Keys keep their order; empty values are left out.
export function toYaml(mapping, depth = 0) {
  const lines = [];
  const pad   = INDENT.repeat(depth);
  for (const [key, value] of Object.entries(mapping)) {
    if (isEmpty(value)) continue;
    if (isBlockText(value)) {
      const [marker, ...body] = blockText(value, pad);
      lines.push(`${pad}${key}: ${marker}`, ...body);
    } else if (fitsInline(value)) {
      lines.push(`${pad}${key}: ${inline(value)}`);
    } else if (Array.isArray(value)) {
      lines.push(`${pad}${key}:`, ...value.flatMap((item) => listItem(item, depth + 1)));
    } else {
      lines.push(`${pad}${key}:`, toYaml(value, depth + 1));
    }
  }
  return lines.filter(Boolean).join("\n");
}
