// Writing YAML from plain values, the way a person would write a config file: block mappings,
// short lists inline, and text quoted only when it has to be.

// =============================================================================
// Constants
// =============================================================================

const INDENT     = "  ";
const PLAIN_TEXT = /^[A-Za-z_./][A-Za-z0-9_ ./,:@+-]*$/;
const RESERVED   = /^(?:true|false|yes|no|on|off|null|~|y|n)$/i;
const INLINE_MAX = 60;


// =============================================================================
// Helpers
// =============================================================================

// ``flow`` is true inside { } or [ ], where commas and brackets would end the value.
function scalar(value, flow = false) {
  if (value === null || value === undefined) return "null";
  if (typeof value === "boolean" || typeof value === "number") return String(value);
  const text = String(value);
  const plain = PLAIN_TEXT.test(text) && !RESERVED.test(text) && !text.endsWith(" ")
             && !text.includes(": ") && !text.endsWith(":") && !/^\d/.test(text)
             && !(flow && /[,[\]{}]/.test(text));
  return plain ? text : JSON.stringify(text);
}

const isScalar = (value) => value === null || typeof value !== "object";

const isEmpty = (value) => value === undefined || value === "" || (Array.isArray(value) && !value.length)
  || (value !== null && typeof value === "object" && !Array.isArray(value) && !Object.keys(value).length);

function inline(value, flow = false) {
  if (Array.isArray(value)) return `[${value.map((item) => inline(item, true)).join(", ")}]`;
  if (!isScalar(value)) {
    const entries = Object.entries(value).filter(([, item]) => !isEmpty(item));
    return `{ ${entries.map(([key, item]) => `${key}: ${inline(item, true)}`).join(", ")} }`;
  }
  return scalar(value, flow);
}

function fitsInline(value) {
  if (isScalar(value)) return true;
  const items = Array.isArray(value) ? value : Object.values(value);
  return items.every(isScalar) && inline(value).length <= INLINE_MAX;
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
    if (fitsInline(value)) {
      lines.push(`${pad}${key}: ${inline(value)}`);
    } else if (Array.isArray(value)) {
      lines.push(`${pad}${key}:`);
      for (const item of value) {
        lines.push(isScalar(item) || fitsInline(item) ? `${pad}${INDENT}- ${inline(item)}`
                                                      : `${pad}${INDENT}-\n${toYaml(item, depth + 2)}`);
      }
    } else {
      lines.push(`${pad}${key}:`, toYaml(value, depth + 1));
    }
  }
  return lines.filter(Boolean).join("\n");
}
