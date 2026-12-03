// A host's page: its latest result per template, the runs that reached it, the facts last
// gathered from it, and the inventories it is in with their groups and variables (secrets
// hidden). Reached from the Inventory page and from runs.

// =============================================================================
// Imports
// =============================================================================

import { actionRow }                                         from "./actionrow.js";
import { dataTable }                                         from "./datatable.js";
import { drawBackdrops }                                     from "./backdrop.js";
import { addFact, element, linkTo, pageParts, setText }      from "./dom.js";
import { dateText, plural }                                  from "./format.js";
import { varsList }                                          from "./hosttable.js";
import { drawNavbar }                                        from "./navbar.js";
import { chosenOrganization, inOrganization, readOrganizations } from "./orgs.js";
import { fetchJson }                                         from "./session.js";
import { statusShape }                                       from "./shapes.js";


// =============================================================================
// Constants
// =============================================================================

const page = pageParts(["back", "host-name", "count", "latest", "host-runs", "facts-from", "facts", "inventories"]);

const RESULT_TEXT = { ok: "ok", changed: "changed", failed: "failed", unreachable: "unreachable", skipped: "skipped" };

// Facts in the order a person reads them, with their labels.
const FACT_LABELS = [
  ["distribution", "System"], ["kernel", "Kernel"], ["architecture", "Architecture"], ["hostname", "Host name"],
  ["fqdn", "Full name"], ["default_ipv4", "Address"], ["all_ipv4_addresses", "IPv4 addresses"],
  ["all_ipv6_addresses", "IPv6 addresses"], ["memtotal_mb", "Memory"], ["processor_vcpus", "Processors"],
  ["virtualization_type", "Virtualization"], ["product_name", "Model"], ["system_vendor", "Vendor"],
  ["python_version", "Python"], ["pkg_mgr", "Packages"], ["service_mgr", "Services"], ["uptime_seconds", "Up for"],
];

let organization = "";


// =============================================================================
// Helpers
// =============================================================================

const at = (seconds) => dateText(new Date(seconds * 1000).toISOString(), "short");
const inOrg = (address) => `${address.split("?")[0]}${inOrganization("", organization)}`;

function factText(name, facts) {
  const value = facts[name];
  if (name === "distribution") return [value, facts.distribution_version].filter(Boolean).join(" ");
  if (name === "default_ipv4") return [value.address, value.interface && `on ${value.interface}`].filter(Boolean).join(" ");
  if (name === "memtotal_mb") return `${(value / 1024).toFixed(1)} GB`;
  if (name === "uptime_seconds") return plural(Math.floor(value / 86400), "day");
  return Array.isArray(value) ? value.join(", ") : String(value);
}


// =============================================================================
// Drawing
// =============================================================================

function runRow(run, withTemplate) {
  const open = linkTo(withTemplate && run.template ? run.template.name : run.playbook,
                      `run.html${inOrganization("", organization)}#${encodeURIComponent(run.id)}`, "Open this run");
  const about = element("span", "small muted", [at(run.started), run.project_name, RESULT_TEXT[run.result]]
    .filter(Boolean).join(" · "));
  const body = [open, about];
  if (withTemplate && run.template) {
    body.push(linkTo("Launch", `${inOrg("launch.html")}#${encodeURIComponent(run.template.project)}/${encodeURIComponent(run.template.slug)}`,
                     `Open ${run.template.name} on Launch`));
  }
  return actionRow({ mark: statusShape(run.result), label: run.playbook, body });
}

function drawFacts(host) {
  page.facts.replaceChildren();
  if (!host.facts_from) {
    setText(page["facts-from"], "No run that reached this host gathered facts yet.");
    return;
  }
  const from = linkTo("this run", `run.html${inOrganization("", organization)}#${encodeURIComponent(host.facts_from.run)}`);
  page["facts-from"].replaceChildren(`From ${at(host.facts_from.at)}, `, from,
    ". Only a few facts are kept; ones that can hold secrets, such as the environment, never are.");
  for (const [name, label] of FACT_LABELS) {
    if (host.facts[name] !== undefined) addFact(page.facts, label, factText(name, host.facts));
  }
}

function drawInventories(host) {
  page.inventories.replaceChildren(...(host.inventories.length ? host.inventories.map((place) => {
    const block = element("section", "host-in");
    const head  = element("h3", "small");
    head.append(linkTo(place.name, `${inOrg("inventory.html")}#${encodeURIComponent(`i:${place.slug}`)}|${encodeURIComponent(host.name)}`,
                       `Open ${place.name} with this host chosen`));
    const groups = element("div", "chips");
    groups.append(...place.groups.map((name) => element("span", "chip", name)));
    block.append(head, place.groups.length ? groups : element("p", "small muted", "In no group."), varsList(place.vars));
    return block;
  }) : [element("p", "small muted", "Not in any inventory as last read; it was reached by the runs above.")]));
}

function draw(host) {
  setText(page["host-name"], host.name);
  document.title = `Antsible ${host.name}`;
  const more = host.more_runs ? `, and ${plural(host.more_runs, "older run")} on the Runs page` : "";
  setText(page.count, `${plural(host.runs.length, "run")} reached it${more}; in ${plural(host.inventories.length, "inventory", "inventories")}.`);
  page.latest.replaceChildren(...(host.latest.length ? host.latest.map((run) => runRow(run, true))
    : [element("p", "small muted", "No template has run on it yet.")]));
  dataTable(page["host-runs"], host.runs, {
    id: "host-runs", search: "Find runs", noun: "run", sort: "started", down: true,
    empty: "No run has reached it yet.", noMatch: "No run matches these filters.",
    columns: [
      { key: "result", label: "Result", value: (run) => RESULT_TEXT[run.result] ?? "", render: (run) => {
        const cell = element("span", "run-status");
        cell.append(statusShape(run.result), element("span", "small", RESULT_TEXT[run.result] ?? "—"));
        return cell;
      } },
      { key: "playbook", label: "Playbook", value: (run) => run.playbook, fixed: true,
        render: (run) => linkTo(run.playbook, `run.html${inOrganization("", organization)}#${encodeURIComponent(run.id)}`, "Open this run") },
      { key: "template", label: "Template", value: (run) => run.template?.name ?? "" },
      { key: "project", label: "Project", value: (run) => run.project_name ?? "" },
      { key: "started", label: "Started", value: (run) => run.started, render: (run) => at(run.started), className: "small" },
    ],
    filters: [{ key: "result", label: "Result", kind: "toggles",
                options: (runs) => [["", "All"], ...[...new Set(runs.map((run) => run.result))].filter(Boolean).map((key) => [key, RESULT_TEXT[key] ?? key])],
                match: (run, value) => run.result === value }],
  });
  drawFacts(host);
  drawInventories(host);
}


// =============================================================================
// Loading
// =============================================================================

async function start() {
  drawNavbar("inventory");
  drawBackdrops();
  const { organizations } = await readOrganizations();
  organization = chosenOrganization(organizations);
  const name = decodeURIComponent(location.hash.slice(1));
  page.back.href = document.referrer && new URL(document.referrer).origin === location.origin
    ? document.referrer : inOrg("inventory.html");
  if (!name) {
    setText(page.count, "No host named. Choose one on the Inventory page.");
    return;
  }
  draw(await fetchJson(inOrganization(`api/host?name=${encodeURIComponent(name)}`, organization)));
}

start().catch((error) => setText(page.count, error.message === "404" ? "There is no such host here, or it is not yours to see."
  : `The host could not be read: ${error.message}`));
