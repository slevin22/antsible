// API tokens in Profile: what each may do and until when, a form to make one (its secret is
// shown once, here, and never again), and Revoke. Server administrators see everyone's.

// =============================================================================
// Imports
// =============================================================================

import { rowButton }                 from "./actionrow.js";
import { dataTable }                 from "./datatable.js";
import { confirmAction }             from "./confirm.js";
import { element, fillOptions, say, sayProblem } from "./dom.js";
import { dateText, plural }          from "./format.js";
import { bulkOutcome }               from "./removal.js";
import { input, labelled, numberField, numberIn, pointAt } from "./forms.js";
import { inOrganization }            from "./orgs.js";
import { pickMany }                  from "./pickmany.js";
import { send }                      from "./session.js";


// =============================================================================
// Constants
// =============================================================================

const LEVELS = [["view", "View: read runs and settings"], ["use", "Use"], ["run", "Run: launch"],
                ["edit", "Edit: change the config"], ["admin", "Admin"]];

const when = (seconds) => dateText(seconds);


// =============================================================================
// Core logic
// =============================================================================

export async function drawTokens(holder, organizations) {
  const reply = await fetch("api/tokens");
  if (!reply.ok) {
    holder.replaceChildren(element("p", "small muted", "API tokens are for people who sign in, on a server that runs things."));
    return;
  }
  const view = await reply.json();
  const said = element("p", "small");
  said.hidden = true;
  const names = Object.fromEntries(organizations.map((item) => [item.slug, item.name]));
  const list = element("div");
  let table = null;
  function drawList(tokens) {
    const rows = tokens.map((token) => ({ ...token, expired: token.expires * 1000 < Date.now() }));
    if (table) { table.draw(rows); return; }
    table = dataTable(list, rows, {
      id: "tokens", search: "Find tokens", noun: "token", sort: "name",
      empty: "No tokens yet.", howTo: "accounts/api-tokens", noMatch: "No token matches these filters.",
      columns: [
        { key: "name", label: "Name", value: (token) => token.name, fixed: true },
        { key: "organization", label: "Organization", value: (token) => names[token.organization] ?? token.organization },
        { key: "level", label: "Level", value: (token) => token.level },
        { key: "templates", label: "Only", value: (token) => token.templates.join(", "), className: "small" },
        { key: "expires", label: "Until", value: (token) => token.expires, className: "small",
          render: (token) => element("span", token.expired ? "failed" : "", token.expired ? "expired" : when(token.expires)) },
        { key: "last_used", label: "Last used", value: (token) => token.last_used ?? 0, className: "small",
          render: (token) => (token.last_used ? when(token.last_used) : "never") },
        ...(view.admin ? [{ key: "owner", label: "Owner", value: (token) => token.owner }] : []),
      ],
      filters: [{ key: "expired", label: "Hide expired", kind: "tick", when: (all) => all.some((token) => token.expired),
                  match: (token) => !token.expired }],
      select: {
        label: (token) => token.name,
        actions: [{
          text: "Revoke", title: "Stop the ticked tokens working, now; this cannot be undone", danger: true, allowed: () => true,
          run: async (rows) => {
            const detail = element("div");
            const names  = element("ul", "small removal-list");
            names.append(...rows.slice(0, 20).map((token) => element("li", "", token.name)));
            if (rows.length > 20) names.append(element("li", "muted", `and ${rows.length - 20} more`));
            detail.append(names, element("p", "small muted", "Anything using them stops working at once. This cannot be undone."));
            if (!await confirmAction(`Revoke ${plural(rows.length, "token")}?`, detail, `Revoke ${plural(rows.length, "token")}`, "Keep them")) return false;
            let done = 0;
            const refused = [];
            for (const token of rows) {
              const result = await send("api/tokens/revoke", { id: token.id });
              if (result.ok) done += 1;
              else refused.push(`${token.name}: ${result.body.error ?? "refused"}`);
            }
            await refreshList();
            say(said, bulkOutcome(`Revoked ${plural(done, "token")}.`, "token", [[refused.length, `refused (${refused.join("; ")})`]]));
            return true;
          },
        }],
      },
      actions: (token) => {
        const revoke = rowButton("Revoke", `Stop ${token.name} working, now`);
        revoke.addEventListener("click", async () => {
          if (!await confirmAction(`Revoke ${token.name}?`, "Anything using it stops working at once. This cannot be undone.",
                                   "Revoke", "Keep it")) return;
          const result = await send("api/tokens/revoke", { id: token.id });
          if (result.ok) await refreshList();
          else sayProblem(said, result.body);
        });
        return [revoke];
      },
    });
  }
  async function refreshList() {
    const again = await fetch("api/tokens");
    if (again.ok) drawList((await again.json()).tokens);
  }
  drawList(view.tokens);

  // Making one.
  const form = element("div", "builder-head");
  const name = input("", "deploy bot");
  const org  = element("select", "field");
  fillOptions(org, organizations.filter((item) => !item.broken).map((item) => [item.slug, item.name]));
  const level = element("select", "field");
  fillOptions(level, LEVELS);
  level.value = "run";
  const days = numberField("90", { min: 1, max: view.max_days, unit: "days", placeholder: "90", label: "Expires in" });
  let templates = [];
  const pickHolder = element("div");
  async function drawPicker() {
    templates = [];
    const found = await fetch(inOrganization("api/templates", org.value)).then((r) => (r.ok ? r.json() : [])).catch(() => []);
    const items = found.filter((item) => item.kind !== "workflow");
    pickHolder.replaceChildren(pickMany({
      options: items.map((item) => `${item.project}/${item.slug}`), chosen: [], change: (list) => { templates = list; },
      labels: Object.fromEntries(items.map((item) => [`${item.project}/${item.slug}`, `${item.project_name ?? item.project} / ${item.name}`])),
      placeholder: "Every template (or search to name some)", label: "Add a template", none: "No templates here",
    }));
  }
  org.addEventListener("change", drawPicker);
  drawPicker();
  form.append(labelled("Name", name, "What uses it, such as the deploy pipeline", { required: true }), labelled("Organization", org),
              labelled("Level", level, "At most your own there"),
              labelled("Expires in", days, `1 to ${view.max_days}`, { required: true }));
  const make = element("button", "button-primary", "Make a token");
  make.type = "button";
  const shown = element("div");
  make.addEventListener("click", async () => {
    // The lifetime is needed, and must be what the server accepts; nothing is put right silently.
    const limits = { min: 1, max: view.max_days };
    const wrong = days.input.validity.badInput ? "A whole number" : days.input.value.trim() ? numberIn(days.input.value, limits).problem : "Say how long it lasts";
    if (wrong) {
      say(said, `Expires in: ${wrong}`);
      pointAt(days.input);
      return;
    }
    const result = await send("api/tokens/create", { org: org.value, name: name.value.trim(), level: level.value,
                                                     days: numberIn(days.input.value, limits).value, templates });
    if (!result.ok) {
      sayProblem(said, result.body, `The server said ${result.status}.`);
      return;
    }
    say(said, "");
    const box = element("div", "note temporary-password");
    const code = element("code", "mono", result.body.secret);
    const copy = rowButton("Copy", "Copy the token");
    copy.addEventListener("click", () => navigator.clipboard?.writeText(result.body.secret).then(() => { copy.textContent = "Copied"; }));
    const guide = element("a", "", "The API guide");
    guide.href  = "guide.html#api";
    const how   = element("p", "small muted");
    how.append(guide, " has every route, with examples.");
    box.append(element("p", "small", "Your token, shown only now. Keep it where your script can read it; send it as Authorization: Bearer <token>."),
               code, copy, how);
    shown.replaceChildren(box);
    name.value = "";
    await refreshList();
  });
  holder.replaceChildren(list, element("h3", "section-title", "Make a token"), form,
                         labelled("Only these templates", pickHolder, "Above viewing, it can do things only with these; empty for every one"),
                         make, said, shown);
}
