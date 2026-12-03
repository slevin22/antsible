// Quiet Kandinsky-style compositions in the open space of the panels (GUI standards 3.2). Each
// sits behind its panel's content, which is opaque, so content growing into the space covers
// it; where it does not, it is faint enough to stay in the background. The shapes carry no
// meaning, avoid the status colors so that nothing reads as a result, are hidden from screen
// readers, and do not move.

// =============================================================================
// Constants
// =============================================================================

const SVG = "http://www.w3.org/2000/svg";

// Each composition is drawn in a 200 by 120 box, standing on its bottom edge. A shape is
// [element, attributes, color], with colors named by the stylesheet.
const COMPOSITIONS = {
  // A ring holding a disc, a small circle touching it, a line piercing both, a triangle and an
  // arch standing on one baseline, and a little checker.
  log: [
    ["line",    { x1: 30, y1: 119, x2: 200, y2: 119 },            "edge-line"],
    ["circle",  { cx: 150, cy: 58, r: 34 },                       "ring live"],
    ["circle",  { cx: 154, cy: 54, r: 12 },                       "brand"],
    ["circle",  { cx: 107, cy: 88, r: 8 },                        "text"],
    ["polygon", { points: "52,119 74,72 96,119" },                "ignored"],
    ["path",    { d: "M100 119a14 14 0 0 1 28 0Z" },              "brand"],
    ["line",    { x1: 36, y1: 112, x2: 196, y2: 16 },             "edge-line"],
    ["rect",    { x: 8,  y: 103, width: 8, height: 8 },           "edge"],
    ["rect",    { x: 16, y: 111, width: 8, height: 8 },           "edge"],
    ["rect",    { x: 16, y: 103, width: 8, height: 8 },           "text"],
  ],
  // Arches and a tall thin triangle on one baseline, with a disc above them pierced by a line.
  map: [
    ["line",    { x1: 0, y1: 119, x2: 200, y2: 119 },             "edge-line"],
    ["path",    { d: "M118 119a34 34 0 0 1 68 0" },               "ring ignored"],
    ["path",    { d: "M134 119a18 18 0 0 1 36 0Z" },              "live"],
    ["polygon", { points: "84,119 94,34 104,119" },               "brand"],
    ["circle",  { cx: 48, cy: 62, r: 22 },                        "text"],
    ["circle",  { cx: 48, cy: 62, r: 9 },                         "live"],
    ["line",    { x1: 10, y1: 30, x2: 120, y2: 96 },              "edge-line"],
  ],
  // Circles in a circle: a large ring holding discs of several sizes, crossed by two lines.
  summary: [
    ["circle",  { cx: 100, cy: 64, r: 54 },                       "ring edge-ring"],
    ["circle",  { cx: 82,  cy: 52, r: 16 },                       "brand"],
    ["circle",  { cx: 122, cy: 78, r: 10 },                       "live"],
    ["circle",  { cx: 112, cy: 40, r: 5 },                        "ignored"],
    ["circle",  { cx: 76,  cy: 90, r: 4 },                        "text"],
    ["line",    { x1: 30, y1: 104, x2: 174, y2: 22 },             "edge-line"],
    ["line",    { x1: 52, y1: 18, x2: 160, y2: 112 },             "edge-line"],
  ],
};


// =============================================================================
// Drawing
// =============================================================================

function shape([tag, attributes, color]) {
  const node = document.createElementNS(SVG, tag);
  for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, String(value));
  node.setAttribute("class", color);
  return node;
}

// Put a composition behind every element that asks for one with ``data-backdrop``.
export function drawBackdrops(root = document) {
  for (const host of root.querySelectorAll("[data-backdrop]")) {
    const parts = COMPOSITIONS[host.dataset.backdrop];
    if (!parts || host.querySelector(":scope > .backdrop")) continue;
    const svg = document.createElementNS(SVG, "svg");
    svg.setAttribute("class", "backdrop");
    svg.setAttribute("viewBox", "0 0 200 120");
    svg.setAttribute("preserveAspectRatio", "xMidYMax meet");
    svg.setAttribute("aria-hidden", "true");
    svg.append(...parts.map(shape));
    host.prepend(svg);
  }
}
