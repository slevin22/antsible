// Names typed for new folders and files.

import assert from "node:assert/strict";
import test   from "node:test";

import { folderNameFor } from "../../antsible/web/forms.js";

test("capitals and spaces become lowercase and underscores", () => {
  assert.equal(folderNameFor("Web Site"), "web_site");
  assert.equal(folderNameFor("deploy-web"), "deploy-web");
  assert.equal(folderNameFor("Nightly\tPatch 2"), "nightly_patch_2");
});

// Just enough of a page for labelled() to build a field: elements that hold children,
// attributes and text.
function fakeDocument() {
  const make = (tag) => ({
    tagName: tag.toUpperCase(), className: "", textContent: "", id: "", title: "", children: [], attributes: {},
    append(...nodes) { this.children.push(...nodes); },
    setAttribute(name, value) { this.attributes[name] = value; },
  });
  globalThis.document = { createElement: make };
  return make;
}

test("a required field's name ends in a star, and its box says it is required", async () => {
  const make = fakeDocument();
  const { labelled } = await import("../../antsible/web/forms.js");
  const box   = make("input");
  const field = labelled("Name", box, "", { required: true });
  const [name] = field.children;
  const mark   = name.children.at(-1);
  assert.equal(name.textContent, "Name");
  assert.equal(mark.className, "required-mark");
  assert.equal(mark.textContent, "*");
  assert.equal(mark.attributes["aria-hidden"], "true");
  assert.ok(mark.title);
  assert.equal(box.attributes["aria-required"], "true");
  assert.equal(box.required, undefined);
});

test("an optional field has no star", async () => {
  const make = fakeDocument();
  const { labelled } = await import("../../antsible/web/forms.js");
  const box   = make("input");
  const [name] = labelled("Description", box).children;
  assert.equal(name.children.length, 0);
  assert.equal(box.attributes["aria-required"], undefined);
});

test("a required group of controls stars its name", async () => {
  const make = fakeDocument();
  const { labelled } = await import("../../antsible/web/forms.js");
  const group = labelled("Inventories", make("div"), "", { required: true });
  const [name] = group.children;
  const [mark, said] = name.children;
  assert.equal(mark.className, "required-mark");
  assert.equal(said.className, "unseen");
  assert.match(said.textContent, /required/);
  assert.equal(group.attributes["aria-labelledby"], name.id);
});

test("a folder name made from a name keeps only what folder names allow", async () => {
  const { folderNameFrom } = await import("../../antsible/web/forms.js");
  assert.equal(folderNameFrom("Home Lab"), "home_lab");
  assert.equal(folderNameFrom("  Café  Déploy "), "cafe_deploy");
  assert.equal(folderNameFrom("Web (prod) #2"), "web_prod_2");
  assert.equal(folderNameFrom("-- Nightly"), "nightly");
  assert.equal(folderNameFrom("x".repeat(80)).length, 63);
});

test("a number box says what is wrong instead of putting it right", async () => {
  const { numberIn } = await import("../../antsible/web/forms.js");
  assert.deepEqual(numberIn("12", { min: 1, max: 500 }), { value: 12, problem: "" });
  assert.deepEqual(numberIn("", { min: 1, empty: null }), { value: null, problem: "" });
  assert.deepEqual(numberIn("0", { min: 1 }), { value: undefined, problem: "At least 1" });
  assert.deepEqual(numberIn("900", { min: 1, max: 500 }), { value: undefined, problem: "At most 500" });
  assert.deepEqual(numberIn("five", { min: 1 }), { value: undefined, problem: "A whole number" });
  assert.deepEqual(numberIn("1.5", { min: 1 }), { value: undefined, problem: "A whole number" });
});

test("a box left with spaces at either end is trimmed, and its listeners hear it", async () => {
  const { trimBox } = await import("../../antsible/web/dom.js");
  const heard = [];
  const box = { value: "  main ", dispatchEvent: (event) => heard.push(event.type) };
  trimBox(box);
  assert.equal(box.value, "main");
  assert.deepEqual(heard, ["input", "change"]);
  trimBox(box);
  assert.equal(heard.length, 2);
});
