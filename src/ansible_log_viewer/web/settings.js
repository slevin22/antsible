// The settings page, drawn from the server's description of each setting.

// =============================================================================
// Imports
// =============================================================================

import { element, setText } from "./dom.js";
import { drawNavbar }       from "./navbar.js";
import { drawAccounts, emailTest } from "./accounts.js";
import { drawInstance }     from "./instanceform.js";
import { readOrganizations } from "./orgs.js";
import { activeDirectory }  from "./presets.js";
import { resetPanels }      from "./panels.js";
import { goToLogin, send }  from "./session.js";


// =============================================================================
// Constants
// =============================================================================

const TESTABLE = new Set(["ldap", "oidc"]);

// The tabs, each a category of the server's sections.
const TABS = [
  ["display", "Display",         ["display"]],
  ["access",  "Access",          ["access"]],
  ["sign-in", "Sign-in methods", ["pam", "ldap", "oidc", "local"]],
  ["accounts", "Accounts",       ["accounts"]],
  ["email",   "Email",           ["smtp"]],
  ["https",   "HTTPS",           ["https"]],
  ["instance", "Instance",       ["instance"]],
];

const page    = { tabs: document.getElementById("tabs") };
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

function sectionNode(section, values) {
  const node = element("fieldset");
  node.dataset.section = section.id;
  node.append(element("legend", "", section.title),
              ...(section.id === "ldap" ? [activeDirectoryNode()] : []),
              ...section.fields.map((field) => fieldNode(section.id, field, values[field.id])));
  if (section.id === "smtp") node.append(emailTest());
  if (TESTABLE.has(section.id)) {
    const button = element("button", "button", "Test saved connection");
    button.type  = "button";
    button.addEventListener("click", () => test(section.id));
    node.append(button);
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
  const { values, schema: sections } = await response.json();
  schema = sections;
  form.replaceChildren(...sections.map((section) => sectionNode(section, values[section.id])), panelsNode(), instanceNode(), accountsNode());
  showTab();
}

// Local accounts: kept in the server's state, managed here by instance administrators.
function accountsNode() {
  const node = element("fieldset");
  node.dataset.section = "accounts";
  const holder = element("div", "accounts-form");
  node.append(element("legend", "", "Local accounts"), holder);
  drawAccounts(holder).catch(() => holder.replaceChildren(element("p", "small failed", "Accounts could not be read.")));
  return node;
}

// The instance's name, default organization and organizations: files, not server settings.
function instanceNode() {
  const node = element("fieldset");
  node.dataset.section = "instance";
  const holder = element("div", "instance-form");
  node.append(element("legend", "", "Instance"), holder);
  readOrganizations().then((orgs) => (orgs.admin ? drawInstance(holder, orgs)
    : holder.replaceChildren(element("p", "small muted", "Only instance administrators change these."))))
    .catch(() => holder.replaceChildren(element("p", "small failed", "The instance could not be read.")));
  return node;
}

// Your own panel layout, kept in your preferences file rather than the server's settings.
function panelsNode() {
  const node   = element("fieldset");
  node.dataset.section = "display";
  const button = element("button", "button", "Reset panel sizes and order");
  button.type  = "button";
  const said   = element("p", "small muted", "Panels you resized or moved, on every page. Only yours change.");
  said.setAttribute("role", "status");
  button.addEventListener("click", async () => {
    const result = await resetPanels();
    setText(said, result.ok ? "Done. Each page opens with its usual layout from now on." : "They could not be reset.");
  });
  node.append(element("legend", "", "Your panels"), said, button);
  return node;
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
}

async function save() {
  const result = await send("api/settings", readForm());
  if (!result.ok) {
    report("failed", result.body.problems ?? [result.body.error]);
    return;
  }
  await load();
  setText(saved, "All changes saved");
  report("ok", ["Saved, and in effect now.", ...(result.body.restart ? ["Restart the server to use the new certificate."] : [])]);
}

async function test(method) {
  report("notice", ["Testing…"]);
  const result = await send("api/settings/test", { method });
  report(result.ok ? "ok" : "failed", [result.body.message ?? result.body.error]);
}


// =============================================================================
// Entry Point
// =============================================================================

drawNavbar("settings");
drawTabs();
addEventListener("hashchange", showTab);
form.addEventListener("input", markChanged);
form.addEventListener("submit", (event) => {
  event.preventDefault();
  save();
});
load();
