// The Guide: a documentation wiki. Its pages are Markdown files in guide/ (editable as text, as
// everything in Antsible is), listed in guide/contents.md. The address names the page and, after
// a slash, a heading on it: "#credentials/link-a-field". Search covers every page. Diagrams are SVG
// files drawn into the page, so they take the color scheme's colors.

// =============================================================================
// Imports
// =============================================================================

import { matcher, regexToggle } from "./search.js";
import { drawBackdrops }                    from "./backdrop.js";
import { element, setText, pageParts }      from "./dom.js";
import { plainText, renderMarkdown, slug }  from "./markdown.js";
import { drawNavbar }                       from "./navbar.js";
import { startPanels }                      from "./panels.js";


// =============================================================================
// Constants
// =============================================================================

const page = pageParts(["find", "results", "contents", "article"]);
const FIRST = "index";
const SVG_ALLOWED = new Set(["svg", "g", "rect", "circle", "ellipse", "line", "path", "polyline", "polygon", "text",
                             "tspan", "title", "desc", "defs", "marker", "use"]);

const texts = new Map();
let pages = [];


// =============================================================================
// Helpers
// =============================================================================

async function read(name) {
  if (!texts.has(name)) {
    const response = await fetch(`guide/${name}.md`);
    texts.set(name, response.ok ? await response.text() : null);
  }
  return texts.get(name);
}

function address() {
  const [name, heading = ""] = decodeURIComponent(location.hash.slice(1)).split("/");
  return { name: /^[a-z0-9-]+$/.test(name) ? name : FIRST, heading };
}

// Guide pages are linked as "credentials.md" or "credentials.md#heading"; other pages of Antsible as they are.
function linkFor(target) {
  const found = target.match(/^([a-z0-9-]+)\.md(?:#([a-z0-9-]+))?$/);
  if (found) return `#${found[1]}${found[2] ? `/${found[2]}` : ""}`;
  return target;
}

// An SVG diagram, drawn into the page with only drawing elements kept: no scripts, no event
// attributes, no links outside the drawing.
async function drawFigure(holder) {
  const source = holder.dataset.src;
  if (!source || !/^[a-z0-9-]+\.svg$/.test(source)) return;
  const response = await fetch(`guide/${source}`);
  if (!response.ok) return;
  const parsed = new DOMParser().parseFromString(await response.text(), "image/svg+xml");
  const root = parsed.documentElement;
  if (root.nodeName !== "svg") return;
  for (const node of [...root.querySelectorAll("*")]) {
    if (!SVG_ALLOWED.has(node.localName)) { node.remove(); continue; }
    for (const attribute of [...node.attributes]) {
      const name = attribute.name.toLowerCase();
      if (name.startsWith("on") || name === "style" || ((name === "href" || name === "xlink:href") && !attribute.value.startsWith("#"))) {
        node.removeAttribute(attribute.name);
      }
    }
  }
  root.removeAttribute("style");
  root.setAttribute("role", "img");
  root.setAttribute("aria-label", holder.dataset.alt);
  const figure = element("figure", "guide-figure");
  figure.append(document.importNode(root, true), element("figcaption", "small muted", holder.dataset.alt));
  holder.replaceWith(figure);
}


// =============================================================================
// Drawing
// =============================================================================

function drawContents() {
  const { name } = address();
  const tree = element("div");
  tree.append(...renderMarkdown(texts.get("contents") ?? "", { link: linkFor }));
  for (const link of tree.querySelectorAll("a")) {
    if (link.getAttribute("href") === `#${name}`) link.setAttribute("aria-current", "page");
  }
  page.contents.replaceChildren(tree);
}

async function drawPage() {
  const { name, heading } = address();
  const text = await read(name);
  const article = page.article;
  if (text === null) {
    article.replaceChildren(element("h1", "", "Not found"), element("p", "", "There is no such page in the Guide."));
    return;
  }
  article.replaceChildren(...renderMarkdown(text, { link: linkFor }));
  document.title = `${article.querySelector("h1")?.textContent ?? "Welcome"} · Guide · Antsible`;
  await Promise.all([...article.querySelectorAll(".md-figure")].map((holder) => drawFigure(holder).catch(() => {})));
  drawContents();
  const target = heading ? document.getElementById(heading) : null;
  if (target) target.scrollIntoView();
  else article.parentElement.scrollTop = 0;
}

// The search box's .* toggle (search.js).
let guideMode = null;

async function search() {
  const typed = page.find.value.trim();
  const test  = guideMode ? guideMode.test() : matcher(typed);
  const words = typed.toLowerCase().split(/\s+/).filter(Boolean);
  page.results.hidden = !words.length;
  page.contents.hidden = Boolean(words.length);
  if (!words.length) return;
  await Promise.all(pages.map(read));
  const found = [];
  for (const name of pages) {
    const text = texts.get(name);
    if (!text) continue;
    const sections = text.split(/\n(?=#{1,3} )/);
    for (const section of sections) {
      const plain = plainText(section).toLowerCase();
      if (!test(plainText(section))) continue;
      const title = section.match(/^#{1,3}\s+(.*)/)?.[1] ?? name;
      const at = Math.max(0, plain.indexOf(words[0].replace(/[*?]/g, "")));
      found.push({ name, title, heading: slug(title), snippet: plainText(section).slice(Math.max(0, at - 40), at + 100).trim() });
    }
  }
  page.results.replaceChildren(...(found.length ? found.slice(0, 40).map((item) => {
    const link = element("a", "guide-result");
    link.href = `#${item.name}/${item.heading}`;
    link.append(element("span", "home-run-name", item.title), element("span", "small muted", `…${item.snippet}…`));
    return link;
  }) : [element("p", "small muted", "Nothing found.")]));
}


// =============================================================================
// Loading
// =============================================================================

async function start() {
  drawNavbar("guide");
  startPanels("guide");
  drawBackdrops();
  const contents = await read("contents");
  pages = [...(contents ?? "").matchAll(/\]\(([a-z0-9-]+)\.md\)/g)].map((match) => match[1]);
  page.find.addEventListener("input", () => search().catch(() => {}));
  guideMode = regexToggle(page.find, () => search().catch(() => {}));
  addEventListener("hashchange", () => drawPage().catch(() => {}));
  await drawPage();
}

start().catch((error) => setText(page.article, `The Guide could not be read: ${error.message}`));
