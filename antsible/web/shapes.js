// Geometric drawings made from data. Colors come from the stylesheet through classes.

// =============================================================================
// Constants
// =============================================================================

const SVG = "http://www.w3.org/2000/svg";

// One shape for each status, used everywhere that status appears. "line" shapes are outlines.
const STATUS_SHAPES = {
  running    : ["M6 0A6 6 0 1 1 6 12A6 6 0 1 1 6 0Z",       "solid"],
  ok         : ["M0 10A6 6 0 0 1 12 10Z",                   "solid"],
  changed    : ["M0 0H6V6H12V12H6V6H0Z",                    "solid"],
  failed     : ["M0 0H12V12H0Z",                            "solid"],
  unreachable: ["M0 0H12V4H0ZM0 8H12V12H0Z",                "solid"],
  ignored    : ["M6 1A5 5 0 1 1 6 11A5 5 0 1 1 6 1Z",       "line"],
  skipped    : ["M6 1.5L10.5 10.5H1.5Z",                    "line"],
  interrupted: ["M5 0A6 6 0 0 0 5 12ZM8 0H10V12H8Z",        "solid"],
  open       : ["M2 3H10L6 10Z",                            "solid"],
  closed     : ["M3 2L10 6L3 10Z",                          "solid"],
  // A clock: waiting for a person (an approval), neither running nor done.
  waiting    : ["M6 1A5 5 0 1 1 6 11A5 5 0 1 1 6 1ZM6 3.5V6L8 7.5", "line"],
};

const ARCH_LENGTH = 40.9;
const RING        = { x: 120, y: 124, radius: 92, gap: 1.8 };
const TIME        = { width: 300, baseline: 128, largest: 58, smallest: 5 };


// =============================================================================
// Helpers
// =============================================================================

export function svg(tag, attributes = {}, ...children) {
  const node = document.createElementNS(SVG, tag);
  for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, value);
  node.append(...children);
  return node;
}

function drawing(width, height, attributes, ...children) {
  return svg("svg", { width, height, viewBox: `0 0 ${width} ${height}`, ...attributes }, ...children);
}

const hidden = { "aria-hidden": "true" };

function pointOnRing(degrees) {
  const angle = (degrees * Math.PI) / 180;
  return `${(RING.x - RING.radius * Math.cos(angle)).toFixed(1)} ${(RING.y - RING.radius * Math.sin(angle)).toFixed(1)}`;
}


// =============================================================================
// Status
// =============================================================================

export function statusShape(status) {
  const node = drawing(12, 12, { class: "shape", ...hidden }, svg("path"));
  setStatusShape(node, status);
  return node;
}

export function setStatusShape(node, status) {
  if (node.dataset.shape === status) return;
  const [path, kind] = STATUS_SHAPES[status] ?? ["", "solid"];
  node.dataset.shape = status ?? "";
  node.setAttribute("class", `shape ${kind} ${status ?? ""}`);
  node.firstElementChild.setAttribute("d", path);
}

// Two states that are both true overlap; a problem is pierced or crossed by a fine line.
// Three steps joined: marks a workflow in lists.
export function workflowShape() {
  return drawing(12, 12, { class: "shape", ...hidden },
                 svg("path", { d: "M3 3L9 6L3 9", class: "stroke text" }),
                 svg("circle", { cx: 3, cy: 3, r: 2.2, class: "fill brand" }),
                 svg("circle", { cx: 9, cy: 6, r: 2.2, class: "fill brand" }),
                 svg("circle", { cx: 3, cy: 9, r: 2.2, class: "fill brand" }));
}

export function attentionShape(kind) {
  const parts = {
    failed     : [svg("rect",   { x: 1, y: 5, width: 12, height: 12, class: "fill failed" }),
                  svg("circle", { cx: 12, cy: 6, r: 5, class: "stroke text" })],
    unreachable: [svg("rect",   { x: 1, y: 2, width: 16, height: 5, class: "fill unreachable" }),
                  svg("rect",   { x: 1, y: 11, width: 16, height: 5, class: "fill unreachable" }),
                  svg("path",   { d: "M9 0V18", class: "stroke text" })],
    slow       : [svg("path",   { d: "M9 1L17 16H1Z", class: "fill brand" }),
                  svg("path",   { d: "M0 12H18", class: "stroke text" })],
    continued  : [svg("circle", { cx: 6,  cy: 9, r: 5, class: "fill failed blend" }),
                  svg("circle", { cx: 12, cy: 9, r: 5, class: "fill ok blend" })],
    ignored    : [svg("circle", { cx: 9, cy: 9, r: 7, class: "stroke ignored" }),
                  svg("circle", { cx: 9, cy: 9, r: 2.5, class: "fill ignored" })],
    interrupted: [svg("path",   { d: "M8 2A7 7 0 0 0 8 16Z", class: "fill interrupted" }),
                  svg("rect",   { x: 11, y: 2, width: 3, height: 14, class: "fill interrupted" })],
  };
  return drawing(18, 18, hidden, ...parts[kind]);
}


// =============================================================================
// Progress
// =============================================================================

export function arch() {
  const path = "M4 18A13 13 0 0 1 30 18";
  return drawing(34, 20, { class: "arch", role: "img" },
                 svg("path", { d: path, class: "rail" }), svg("path", { d: path, class: "value" }));
}

export function setArch(node, done, total, state, label) {
  const length = total ? (done / total) * ARCH_LENGTH : 0;
  node.setAttribute("aria-label", label);
  node.lastElementChild.setAttribute("class", `value ${state}`);
  node.lastElementChild.setAttribute("stroke-dasharray", `${length.toFixed(1)} 50`);
}

export function halfRing(parts, label) {
  const total = parts.reduce((sum, part) => sum + part.count, 0);
  let from    = 0;
  const arcs  = parts.map(({ state, count }) => {
    const to   = from + (count / total) * 180;
    const gap  = parts.length > 1 ? Math.min(RING.gap, (to - from) / 4) : 0;
    const path = `M${pointOnRing(from + gap)}A${RING.radius} ${RING.radius} 0 0 1 ${pointOnRing(to - gap)}`;
    from = to;
    return svg("path", { d: path, class: state });
  });
  return svg("svg", { viewBox: "0 0 240 128", class: "ring", role: "img", "aria-label": label }, ...arcs);
}


// =============================================================================
// Time
// =============================================================================

// Shapes standing on one baseline, sized by time: a disc in a ring for the longest, a pair that
// overlaps, then a half disc and a triangle for the small ones.
export function timeDrawing(seconds) {
  const { width, baseline, largest, smallest } = TIME;
  const radius = seconds.map((value) => Math.max(smallest, largest * Math.sqrt(value / seconds[0])));
  const parts  = [svg("path", { d: `M0 ${baseline}H${width}`, class: "stroke edge" })];
  let left     = 18;

  // Each shape is one group, numbered by its place in the list beside it, so the two can be
  // lit together.
  radius.forEach((size, index) => {
    const x = left + size;
    const y = baseline - size;
    let shape;
    if (index === 0) {
      shape = [svg("path",   { d: `M${x - size * 0.95} ${baseline + 8}L${x + size * 0.35} 4L${x + size} ${baseline + 8}`, class: "stroke edge" }),
               svg("circle", { cx: x, cy: y, r: size, class: "fill text faint" }),
               svg("circle", { cx: x, cy: y, r: size, class: "stroke text" }),
               svg("circle", { cx: x, cy: y, r: size * 0.4, class: "fill text" })];
    } else if (index < 3) {
      shape = [svg("circle", { cx: x, cy: y, r: size, class: index === 1 ? "fill brand blend" : "fill edge blend" })];
    } else if (index === 3) {
      shape = [svg("path", { d: `M${x - size} ${baseline}A${size} ${size} 0 0 1 ${x + size} ${baseline}Z`, class: "fill brand" })];
    } else {
      shape = [svg("path", { d: `M${x - size} ${baseline}L${x} ${baseline - size * 2}L${x + size} ${baseline}Z`, class: "fill muted" })];
    }
    parts.push(svg("g", { class: "time-shape", "data-shape": index }, ...shape));
    left = x + size + (index === 1 ? -size * 0.35 : 10);
  });

  // Wide drawings are scaled down as a whole, which keeps the sizes comparable.
  const needed = Math.max(width, left);
  return svg("svg", { viewBox: `0 0 ${needed} ${baseline + 10}`, class: "time-drawing", ...hidden }, ...parts);
}
