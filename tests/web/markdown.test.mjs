// The Guide's Markdown reader: structure, and nothing that could run.

import assert from "node:assert/strict";
import test   from "node:test";

// A tiny stand-in for the browser's document: enough for element() and append().
class Node {
  constructor(tag) { this.tag = tag; this.children = []; this.dataset = {}; this.attributes = {}; }
  set textContent(text) { this.children = [String(text)]; }
  get textContent() { return this.children.map((child) => (typeof child === "string" ? child : child.textContent)).join(""); }
  append(...items) { this.children.push(...items); }
  setAttribute(name, value) { this.attributes[name] = value; }
  find(tag) { return this.children.flatMap((child) => (typeof child === "string" ? [] : [...(child.tag === tag ? [child] : []), ...child.find(tag)])); }
}
globalThis.document = { createElement: (tag) => new Node(tag) };
const { renderMarkdown, slug } = await import("../../antsible/web/markdown.js");
const page = (text) => { const root = new Node("root"); root.append(...renderMarkdown(text)); return root; };

test("headings, lists, tables and code become their elements", () => {
  const root = page("# Credentials\n\nSome **bold** and `code`.\n\n- one\n  - inner\n- two\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n```yaml\nname: x\n```\n");
  assert.equal(root.find("h1")[0].id, "credentials");
  assert.equal(root.find("strong")[0].textContent, "bold");
  assert.equal(root.find("ul").length, 2);
  assert.equal(root.find("td").map((cell) => cell.textContent).join(","), "1,2");
  assert.equal(root.find("pre")[0].textContent, "name: x");
});

test("only safe links are made", () => {
  const root = page("[ok](credentials.md) [web](https://example.com) [bad](javascript:alert(1))");
  const links = root.find("a");
  assert.deepEqual(links.map((link) => link.href), ["credentials.md", "https://example.com"]);
  assert.match(root.textContent, /bad/);
});

test("raw HTML stays text", () => {
  const root = page("<script>alert(1)</script> <img src=x onerror=y>");
  assert.equal(root.find("script").length, 0);
  assert.match(root.textContent, /<script>/);
});

test("headings make stable ids", () => {
  assert.equal(slug("Store an SSH key!"), "store-an-ssh-key");
});
