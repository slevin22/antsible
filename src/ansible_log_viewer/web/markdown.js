// A small Markdown reader for the Guide: headings, paragraphs, lists (nested by indent), tables,
// fenced code, block quotes (as notes), and inline code, bold, italics, links and images. It
// builds DOM nodes and never HTML text, so a page can carry nothing that runs. Links go only to
// pages of this site or to https addresses; images only to this site.

// =============================================================================
// Imports
// =============================================================================

import { element } from "./dom.js";


// =============================================================================
// Helpers
// =============================================================================

const INLINE = /(`[^`]+`)|(\*\*[^*]+\*\*)|(\*[^*\s][^*]*\*)|(!?\[[^\]]*\]\([^)\s]+\))/g;

export function slug(text) {
  return text.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "");
}

function safeAddress(address) {
  if (/^https:\/\//i.test(address)) return address;
  if (/^[a-z]+:/i.test(address) || address.startsWith("//")) return null;
  return address;
}

// Inline text into nodes. ``link(address)`` may rewrite page addresses (guide pages).
function inline(text, link) {
  const nodes = [];
  let last = 0;
  for (const match of text.matchAll(INLINE)) {
    if (match.index > last) nodes.push(text.slice(last, match.index));
    const [whole, code, bold, italic, anchor] = match;
    if (code) nodes.push(element("code", "", code.slice(1, -1)));
    else if (bold) {
      const strong = element("strong");
      strong.append(...inline(bold.slice(2, -2), link));
      nodes.push(strong);
    } else if (italic) {
      const em = element("em");
      em.append(...inline(italic.slice(1, -1), link));
      nodes.push(em);
    } else if (anchor) {
      const [, words, address] = anchor.match(/^!?\[([^\]]*)\]\(([^)\s]+)\)$/);
      const target = safeAddress(address);
      if (anchor.startsWith("!")) {
        // Images are drawn by the page (``figure``), so a diagram can follow the colors.
        const figure = element("span", "md-figure");
        figure.dataset.src = target && !target.startsWith("https:") ? target : "";
        figure.dataset.alt = words;
        nodes.push(figure);
      } else if (target) {
        const node = element("a", "", "");
        node.append(...inline(words, link));
        node.href = link(target);
        if (target.startsWith("https:")) node.rel = "noopener noreferrer";
        nodes.push(node);
      } else nodes.push(words);
    } else nodes.push(whole);
    last = match.index + whole.length;
  }
  if (last < text.length) nodes.push(text.slice(last));
  return nodes;
}

function table(lines, link) {
  const cells = (line) => line.trim().replace(/^\||\|$/g, "").split("|").map((cell) => cell.trim());
  const node = element("table", "md-table");
  const head = element("tr");
  head.append(...cells(lines[0]).map((cell) => { const th = element("th"); th.append(...inline(cell, link)); return th; }));
  const thead = element("thead");
  thead.append(head);
  const body = element("tbody");
  for (const line of lines.slice(2)) {
    const row = element("tr");
    row.append(...cells(line).map((cell) => { const td = element("td"); td.append(...inline(cell, link)); return td; }));
    body.append(row);
  }
  node.append(thead, body);
  const holder = element("div", "md-table-holder");
  holder.append(node);
  return holder;
}

function list(lines, link) {
  // Items start with "- ", "* " or "1. "; deeper indents make nested lists.
  const ordered = /^\s*\d+\.\s/.test(lines[0]);
  const root = element(ordered ? "ol" : "ul");
  const base = lines[0].match(/^\s*/)[0].length;
  let item = null;
  let nested = [];
  const flush = () => {
    if (item && nested.length) item.append(list(nested, link));
    nested = [];
  };
  for (const line of lines) {
    const indent = line.match(/^\s*/)[0].length;
    const marker = line.match(/^\s*(?:[-*]|\d+\.)\s+(.*)$/);
    if (marker && indent <= base) {
      flush();
      item = element("li");
      item.append(...inline(marker[1], link));
      root.append(item);
    } else if (marker) {
      nested.push(line);
    } else if (item) {
      if (nested.length) nested.push(line);
      else item.append(" ", ...inline(line.trim(), link));
    }
  }
  flush();
  return root;
}


// =============================================================================
// Core logic
// =============================================================================

// Markdown text into nodes. Headings get ids from their words, so they can be linked.
export function renderMarkdown(text, { link = (address) => address } = {}) {
  const lines = text.replace(/\r/g, "").split("\n");
  const nodes = [];
  let index = 0;
  const isList = (line) => /^\s*(?:[-*]|\d+\.)\s+/.test(line);
  while (index < lines.length) {
    const line = lines[index];
    if (!line.trim()) { index += 1; continue; }
    const fence = line.match(/^```(\w*)/);
    if (fence) {
      const code = [];
      index += 1;
      while (index < lines.length && !lines[index].startsWith("```")) code.push(lines[index++]);
      index += 1;
      const pre = element("pre", `md-code${fence[1] ? ` lang-${fence[1]}` : ""}`);
      pre.append(element("code", "", code.join("\n")));
      nodes.push(pre);
      continue;
    }
    const heading = line.match(/^(#{1,4})\s+(.*)$/);
    if (heading) {
      const node = element(`h${heading[1].length}`);
      node.append(...inline(heading[2], link));
      node.id = slug(heading[2]);
      nodes.push(node);
      index += 1;
      continue;
    }
    if (line.startsWith("|") && lines[index + 1]?.match(/^\|?\s*:?-{3,}/)) {
      const rows = [];
      while (index < lines.length && lines[index].startsWith("|")) rows.push(lines[index++]);
      nodes.push(table(rows, link));
      continue;
    }
    if (line.startsWith(">")) {
      const quoted = [];
      while (index < lines.length && lines[index].startsWith(">")) quoted.push(lines[index++].replace(/^>\s?/, ""));
      const note = element("div", "note md-note");
      note.append(...renderMarkdown(quoted.join("\n"), { link }));
      nodes.push(note);
      continue;
    }
    if (isList(line)) {
      const items = [];
      while (index < lines.length && (isList(lines[index]) || (lines[index].trim() && /^\s+/.test(lines[index])))) items.push(lines[index++]);
      nodes.push(list(items, link));
      continue;
    }
    const paragraph = [];
    while (index < lines.length && lines[index].trim() && !/^(#{1,4}\s|```|>|\|)/.test(lines[index]) && !isList(lines[index])) {
      paragraph.push(lines[index++].trim());
    }
    const node = element("p");
    node.append(...inline(paragraph.join(" "), link));
    nodes.push(node);
  }
  return nodes;
}

// The words of Markdown, for searching.
export function plainText(text) {
  return text.replace(/```[\s\S]*?```/g, " ").replace(/[#>*`|[\]()!-]/g, " ").replace(/\s+/g, " ");
}
