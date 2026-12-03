// The Launch page: templates by project, a form for what each lets people change, the
// selection check (which hosts a launch would run on, from Ansible itself), and one button
// whose label says what will happen.

// =============================================================================
// Imports
// =============================================================================

import { drawBackdrops }                                     from "./backdrop.js";
import { element, setText }                                  from "./dom.js";
import { drawNavbar }                                        from "./navbar.js";
import { chosenOrganization, inOrganization, readOrganizations } from "./orgs.js";
import { goToLogin, send }                                   from "./session.js";
import { statusShape }                                       from "./shapes.js";


// =============================================================================
// Constants
// =============================================================================

const CHECK_DELAY_MS = 500;
const SHOWN_HOSTS    = 60;

const page = Object.fromEntries(
  ["count", "templates", "template-name", "template-project", "template-about", "template-facts",
   "launch-form", "launch-fields", "selection-state", "selection-hosts", "selection-tags",
   "selection-error", "launch-problem", "run", "cannot-launch"]
    .map((id) => [id, document.getElementById(id)]));

const FIELDS = {
  limit    : { label: "Limit",            help: "Hosts or groups, separated by commas. Empty runs on every host the playbook targets." },
  tags     : { label: "Only tags",        help: "Run only tasks with these tags, separated by commas." },
  skip_tags: { label: "Skip tags",        help: "Leave out tasks with these tags." },
  check    : { label: "Check run",        help: "Report what would change without changing anything." },
  diff     : { label: "Show changes",     help: "Show what changes in files and templates." },
  verbosity: { label: "Detail",           help: "How much Ansible says: 0 is normal, 4 is everything." },
  vars     : { label: "Variables",        help: "One per line, as name = value. Values are text unless they look like numbers, true or false." },
};

let organization = "";
let templates    = [];
let checking     = null;
let selected     = { hosts: [], ok: false };


// =============================================================================
// Helpers
// =============================================================================

async function fetchJson(path) {
  const response = await fetch(path);
  if (response.status === 401) goToLogin(`launch.html${location.search}`);
  if (!response.ok) throw new Error(String(response.status));
  return response.json();
}

function chosen() {
  const [project, slug] = decodeURIComponent(location.hash.slice(1)).split("/");
  return templates.find((item) => item.project === project && item.slug === slug) ?? null;
}

function fact(list, term, value) {
  if (!value) return;
  list.append(element("dt", "", term), element("dd", "", value));
}

function words(list) {
  return list.split(",").map((item) => item.trim()).filter(Boolean);
}

// "name = value" lines into variables. Numbers, true and false keep their type.
function parseVariables(text) {
  const variables = {};
  for (const [index, line] of text.split("\n").entries()) {
    if (!line.trim()) continue;
    const at = line.indexOf("=");
    if (at < 1) throw new Error(`Line ${index + 1} needs “name = value”.`);
    const name  = line.slice(0, at).trim();
    const value = line.slice(at + 1).trim();
    variables[name] = value === "true" ? true : value === "false" ? false
                    : /^-?\d+(\.\d+)?$/.test(value) ? Number(value) : value;
  }
  return variables;
}

function showVariables(variables) {
  return Object.entries(variables).map(([name, value]) => `${name} = ${value}`).join("\n");
}


// =============================================================================
// Drawing
// =============================================================================

function templateRow(template) {
  const row  = element("a", "home-run file-row");
  row.href   = `#${encodeURIComponent(template.project)}/${encodeURIComponent(template.slug)}`;
  row.dataset.key = `${template.project}/${template.slug}`;
  const text = element("span", "home-run-text");
  text.append(element("span", "home-run-name", template.name),
              element("span", "small muted", `${template.project_name} · ${template.playbook}`));
  row.append(statusShape(template.can_launch ? "ok" : null), text, element("span"));
  return row;
}

function field(name, value) {
  const about = FIELDS[name];
  const label = element("label", name === "check" || name === "diff" ? "form-field bool" : "form-field");
  let input;
  if (name === "check" || name === "diff") {
    input = element("input");
    input.type    = "checkbox";
    input.checked = value;
  } else if (name === "verbosity") {
    input = element("select", "field");
    input.append(...[0, 1, 2, 3, 4].map((level) => {
      const option = element("option", "", String(level));
      option.value = String(level);
      return option;
    }));
    input.value = String(value);
  } else if (name === "vars") {
    input = element("textarea", "field");
    input.rows  = 4;
    input.value = showVariables(value);
  } else {
    input = element("input", "field");
    input.value = Array.isArray(value) ? value.join(", ") : value;
  }
  input.name = name;
  input.spellcheck = false;
  label.append(element("span", "name", about.label), input, element("span", "help", about.help));
  return label;
}

function valuesOf(template) {
  const form   = page["launch-form"];
  const values = {};
  for (const name of template.ask) {
    const input = form.querySelector(`[name="${name}"]`);
    if (!input) continue;
    if (name === "check" || name === "diff") values[name] = input.checked;
    else if (name === "verbosity")         values[name] = Number(input.value);
    else if (name === "vars")              values[name] = parseVariables(input.value);
    else if (name === "limit")             values[name] = input.value.trim();
    else                                   values[name] = words(input.value);
  }
  return values;
}

function runLabel(template) {
  if (!selected.ok) return `Run ${template.name}`;
  const count = selected.hosts.length;
  return `Run ${template.name} on ${count} host${count === 1 ? "" : "s"}`;
}

function drawTemplate() {
  const template = chosen();
  for (const row of page.templates.querySelectorAll("[data-key]")) {
    row.setAttribute("aria-current", String(row.dataset.key === `${template?.project}/${template?.slug}`));
  }
  page["launch-form"].hidden    = !template?.can_launch;
  page["cannot-launch"].hidden  = !template || template.can_launch;
  if (!template) {
    setText(page["template-name"], templates.length ? "Choose a template" : "No templates yet");
    return;
  }
  setText(page["template-name"], template.name);
  setText(page["template-project"], template.project_name);
  setText(page["template-about"], template.description);
  const facts = page["template-facts"];
  facts.replaceChildren();
  fact(facts, "Playbook", template.repository ? `${template.repository} / ${template.playbook}` : template.playbook);
  fact(facts, "Inventory", template.inventory);
  fact(facts, "Keys", template.keys.join(", "));
  for (const [name, value] of Object.entries(template.defaults)) {
    if (template.ask.includes(name)) continue;
    const shown = Array.isArray(value) ? value.join(", ") : typeof value === "object" ? showVariables(value) : String(value);
    if (shown && shown !== "false" && shown !== "0") fact(facts, FIELDS[name].label, shown);
  }
  page["launch-fields"].replaceChildren(...template.ask.map((name) => field(name, template.defaults[name])));
  page.run.textContent = runLabel(template);
  checkSoon();
}


// =============================================================================
// Selection check
// =============================================================================

function drawSelection(template, result) {
  selected = { hosts: result.hosts, ok: !result.error };
  setText(page["selection-state"], result.error ? "Could not list the hosts"
    : `${result.hosts.length} host${result.hosts.length === 1 ? "" : "s"}`);
  page["selection-hosts"].replaceChildren(...result.hosts.slice(0, SHOWN_HOSTS).map((host) => element("span", "chip", host)));
  if (result.hosts.length > SHOWN_HOSTS) {
    page["selection-hosts"].append(element("span", "small muted", `and ${result.hosts.length - SHOWN_HOSTS} more`));
  }
  setText(page["selection-tags"], result.tags.length ? `Tags in this playbook: ${result.tags.join(", ")}` : "");
  page["selection-error"].hidden = !result.error;
  setText(page["selection-error"], result.error);
  page.run.textContent = runLabel(template);
}

async function check() {
  const template = chosen();
  if (!template?.can_launch) return;
  let values;
  try {
    values = valuesOf(template);
  } catch (error) {
    drawSelection(template, { hosts: [], tags: [], error: error.message });
    return;
  }
  setText(page["selection-state"], "Checking…");
  const result = await send("api/launch/preview", { org: organization, project: template.project,
                                                     template: template.slug, values });
  if (chosen() !== template) return;
  drawSelection(template, result.ok ? result.body : { hosts: [], tags: [], error: result.body.error });
}

function checkSoon() {
  clearTimeout(checking);
  checking = setTimeout(() => check().catch(() => {}), CHECK_DELAY_MS);
}


// =============================================================================
// Launching
// =============================================================================

async function launch(event) {
  event.preventDefault();
  const template = chosen();
  page["launch-problem"].hidden = true;
  let values;
  try {
    values = valuesOf(template);
  } catch (error) {
    page["launch-problem"].hidden = false;
    setText(page["launch-problem"], error.message);
    return;
  }
  page.run.disabled = true;
  const result = await send("api/launch", { org: organization, project: template.project,
                                            template: template.slug, values });
  page.run.disabled = false;
  if (!result.ok) {
    page["launch-problem"].hidden = false;
    setText(page["launch-problem"], result.body.error ?? `The server said ${result.status}.`);
    return;
  }
  location.href = `run.html${inOrganization("", organization)}#${encodeURIComponent(result.body.run)}`;
}


// =============================================================================
// Loading
// =============================================================================

async function start() {
  drawNavbar("launch");
  drawBackdrops();
  const { organizations } = await readOrganizations();
  organization = chosenOrganization(organizations);
  templates = await fetchJson(inOrganization("api/templates", organization));
  setText(page.count, `${templates.length} template${templates.length === 1 ? "" : "s"}`);
  page.templates.replaceChildren(...(templates.length ? templates.map(templateRow)
    : [element("p", "empty", "No templates yet. Each lives in projects/<name>/templates/.")]));
  if (!location.hash && templates.length) {
    history.replaceState(history.state, "", `#${templates[0].project}/${templates[0].slug}`);
  }
  page["launch-form"].addEventListener("input", checkSoon);
  page["launch-form"].addEventListener("submit", launch);
  addEventListener("hashchange", drawTemplate);
  drawTemplate();
}

start().catch((error) => setText(page.count, `Templates could not be read: ${error.message}`));
