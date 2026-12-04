// The settings page, drawn from the server's description of each setting.

// =============================================================================
// Imports
// =============================================================================

import { element, setText, linkTo, signInAgainLink } from "./dom.js";
import { drawNavbar }       from "./navbar.js";
import { emailTest }          from "./accounts.js";
import { activeDirectory }  from "./presets.js";
import { drawInstance }     from "./instanceform.js";
import { drawIntegrations } from "./integrations.js";
import { drawTemplateDefaults } from "./templatedefaults.js";
import { fetchJson, goToLogin, send } from "./session.js";


// =============================================================================
// Constants
// =============================================================================

const TESTABLE = new Set(["ldap", "oidc"]);

// The tabs, each a category of the server's sections. Antsible settings, Template defaults and
// Secret integrations are instance.yml (the instance's name, its default organization, how long
// things are kept; what templates that leave a setting out get; which secret managers are
// offered), a config file with their own forms and review, so they have no sections in the
// server's form.
const TABS = [
  ["antsible", "Antsible settings", []],
  ["templates", "Template defaults", []],
  ["integrations", "Secret integrations", []],
  ["display", "Display",         ["display"]],
  ["access",  "Access",          ["access"]],
  ["sign-in", "Sign-in methods", ["pam", "ldap", "oidc", "local"]],
  ["email",   "Email",           ["smtp"]],
  ["https",   "HTTPS",           ["https"]],
];

const page    = { tabs: document.getElementById("tabs"), save: document.getElementById("save"),
                  instance: document.getElementById("instance") };
// The instance.yml tabs, each drawn into its own holder the first time it is shown.
const INSTANCE_TABS = {
  antsible    : { node: page.instance, draw: (node) => fetchJson("api/orgs").then((orgs) => drawInstance(node, orgs))
    .catch((error) => setText(node, `The Antsible settings could not be read: ${error.message}`)) },
  templates   : { node: document.getElementById("template-defaults"), draw: drawTemplateDefaults },
  integrations: { node: document.getElementById("integrations"), draw: drawIntegrations },
};
const drawn = new Set();
const form    = document.getElementById("form");
const outcome = document.getElementById("outcome");
const saved   = document.getElementById("saved");
let schema    = [];


// =============================================================================
// Drawing
// =============================================================================

function choices(name, field, value) {
  const set = element("div", "choices");
  set.setAttribute("role", "radiogroup");
  for (const choice of field.choices) {
    const label = element("label");
    const input = element("input");
    input.type    = "radio";
    input.name    = name;
    input.value   = choice;
    input.checked = choice === value;
    label.append(input, choice);
    set.append(label);
  }
  return set;
}

function control(name, field, value) {
  if (field.choices.length) return choices(name, field, value);

  const input = element(field.kind === "list" ? "textarea" : "input", field.kind === "bool" ? "" : "field");
  input.name  = name;
  if (field.kind === "list") {
    input.rows  = 3;
    input.value = value.join("\n");
  } else if (field.kind === "bool") {
    input.type    = "checkbox";
    input.checked = value;
  } else if (field.kind === "int") {
    input.type  = "number";
    [input.min, input.max] = field.limits;
    input.value = value;
  } else if (field.kind === "secret") {
    input.type         = "password";
    input.autocomplete = "new-password";
    input.placeholder  = value ? "Stored. Leave empty to keep it." : "Not set";
  } else {
    input.type  = "text";
    input.value = value;
  }
  return input;
}

function helpText(field) {
  const usual = { bool: field.default ? "on" : "off", int: field.default, str: field.default }[field.kind];
  const words = usual === undefined || usual === "" ? "" : `Default: ${usual}.`;
  return [field.help, words].filter(Boolean).join(" ");
}

function fieldNode(section, field, value) {
  const node  = element(field.choices.length ? "div" : "label", `form-field ${field.kind}`);
  const input = control(`${section}.${field.id}`, field, value);
  const name  = element("span", "name", field.label);
  if (field.choices.length)  input.setAttribute("aria-label", field.label);
  if (field.kind === "bool") node.append(input, name);
  else                       node.append(name, input);
  if (helpText(field)) node.append(element("span", "help", helpText(field)));
  return node;
}

// The address the identity provider sends people back to, which they must register: made from
// the public address under HTTPS, and redrawn as that is typed.
function redirectNote() {
  const note = element("p", "small");
  const draw = () => {
    const base = form.elements["https.public_url"]?.value.trim().replace(/\/+$/, "") ?? "";
    note.replaceChildren(...(base
      ? ["Register this redirect address with the provider: ", element("code", "mono", `${base}/auth/oidc/callback`)]
      : ["Set the public address under ", linkTo("HTTPS", "#https", "Open the HTTPS tab"),
         " first: the redirect address to register with the provider is made from it."]));
  };
  // The fields are in the form once the sections are drawn; the address box is new each time.
  queueMicrotask(() => {
    draw();
    form.elements["https.public_url"]?.addEventListener("input", draw);
  });
  return note;
}

function sectionNode(section, values) {
  const node = element("fieldset");
  node.dataset.section = section.id;
  node.append(element("legend", "", section.title),
              ...(section.id === "ldap" ? [activeDirectoryNode()] : []),
              ...section.fields.map((field) => fieldNode(section.id, field, values[field.id])));
  if (section.id === "smtp") node.append(emailTest());
  if (section.id === "oidc") node.append(redirectNote());
  if (section.id === "local") {
    const note = element("p", "small muted");
    note.append("The accounts themselves are made and looked after on ", linkTo("People, Accounts", "people.html#accounts",
      "Open the Accounts tab on the People page"), ".");
    node.append(note);
  }
  if (TESTABLE.has(section.id)) {
    const button = element("button", "button", "Test saved connection");
    button.type  = "button";
    // The outcome shows beside the button, where the eye is, not at the top of the page.
    const said = element("p", "small");
    said.setAttribute("role", "status");
    button.addEventListener("click", () => test(section.id, said));
    const row = element("div", "test-row");
    row.append(button, said);
    node.append(row);
  }
  return node;
}


// =============================================================================
// Active Directory
// =============================================================================

function question(label, placeholder) {
  const node  = element("label", "form-field");
  const input = element("input", "field");
  input.placeholder = `For example ${placeholder}`;
  node.append(element("span", "name", label), input);
  return { node, read: () => input.value.trim() };
}

function fillSection(section, values) {
  for (const [name, value] of Object.entries(values)) {
    const input = form.elements[`${section}.${name}`];
    if (input.type === "checkbox") input.checked = value;
    else                           input.value   = value;
  }
}

function activeDirectoryNode() {
  const domain     = question("Domain",                           "example.com");
  const controller = question("Domain controller",                "dc1.example.com");
  const account    = question("Search account (any domain user)", "antsible-search");
  const button     = element("button", "button", "Fill in");
  button.type      = "button";
  button.addEventListener("click", () => {
    try {
      fillSection("ldap", activeDirectory({
        domain: domain.read(), controller: controller.read(), account: account.read() }));
      markChanged();
      report("ok", ["Filled in below. Enter the search account’s password, then Save and test."]);
    } catch (error) {
      report("failed", [error.message]);
    }
  });

  const node = element("details", "preset");
  node.append(element("summary", "", "Set up for Active Directory"),
              domain.node, controller.node, account.node, button);
  return node;
}


// =============================================================================
// Reading and saving
// =============================================================================

function readField(section, field) {
  const input = form.elements[`${section}.${field.id}`];
  if (field.kind === "bool")   return input.checked;
  if (field.kind === "int")    return Number(input.value);
  if (field.kind === "list")   return input.value.split("\n").map((line) => line.trim()).filter(Boolean);
  if (field.kind === "secret") return input.value || null;
  return input.value.trim();
}

function readForm() {
  return Object.fromEntries(schema.map((section) => [section.id, Object.fromEntries(
    section.fields.map((field) => [field.id, readField(section.id, field)]))]));
}

function markChanged() {
  setText(saved, "Unsaved changes");
}

function report(className, lines) {
  outcome.replaceChildren(...lines.map((line) => element("p", className, line)));
  outcome.scrollIntoView({ block: "nearest" });
}

async function load() {
  const response = await fetch("api/settings");
  if (response.status === 401) {
    goToLogin();
    return;
  }
  if (response.status === 403) {
    // Signed in, but not an administrator: the page says so and offers nothing to change.
    const { error } = await response.json();
    page.tabs.hidden = page.save.hidden = true;
    report("notice", [error]);
    form.replaceChildren();
    return;
  }
  const { values, schema: sections } = await response.json();
  schema = sections;
  form.replaceChildren(...sections.map((section) => sectionNode(section, values[section.id])));
  showTab();
}


// =============================================================================
// Tabs
// =============================================================================

// The address names the tab, so a link opens it; the form keeps every section, so Save saves
// them all whichever tab is showing.
function chosenTab() {
  const wanted = location.hash.slice(1);
  return TABS.find(([id]) => id === wanted) ?? TABS[0];
}

function drawTabs() {
  page.tabs.replaceChildren(...TABS.map(([id, label]) => {
    const link = element("a", "", label);
    link.href  = `#${id}`;
    return link;
  }));
}

function showTab() {
  const [id, , sections] = chosenTab();
  for (const link of page.tabs.children) {
    link.setAttribute("aria-current", String(link.hash === `#${id}`));
  }
  for (const node of form.querySelectorAll("fieldset[data-section]")) {
    node.hidden = !sections.includes(node.dataset.section);
  }
  const instance = id in INSTANCE_TABS;
  form.hidden = page.save.hidden = saved.hidden = instance;
  for (const [tab, { node, draw }] of Object.entries(INSTANCE_TABS)) {
    node.hidden = tab !== id;
    if (tab === id && !drawn.has(tab)) {
      drawn.add(tab);
      draw(node);
    }
  }
}

async function save() {
  const result = await send("api/settings", readForm());
  if (!result.ok) {
    report("failed", result.body.problems ?? [result.body.error]);
    if (result.body.sign_in_again) outcome.lastElementChild?.append(" ", signInAgainLink());
    return;
  }
  await load();
  setText(saved, "All changes saved");
  report("ok", ["Saved, and in effect now.", ...(result.body.restart ? ["Restart the server to use the new certificate."] : [])]);
}

// The test uses the saved settings, so with changes not yet saved it says to save first.
async function test(method, said) {
  const unsaved = saved.textContent === "Unsaved changes";
  said.className = "small notice";
  setText(said, "Testing…");
  const result = await send("api/settings/test", { method });
  said.className = `small ${result.ok ? "ok" : "failed"}`;
  setText(said, `${result.body.message ?? result.body.error}${unsaved ? " This tested the saved settings; save to test your changes." : ""}`);
}


// =============================================================================
// Entry Point
// =============================================================================

drawNavbar("server");
drawTabs();
addEventListener("hashchange", showTab);
form.addEventListener("input", markChanged);
form.addEventListener("submit", (event) => {
  event.preventDefault();
  save();
});
load();
