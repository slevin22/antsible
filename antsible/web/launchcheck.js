// The Launch page's selection check: which hosts a launch would run on and which tags its
// playbook has, asked of Ansible itself shortly after the form changes, with the tags as chips
// that fill Only tags and Skip tags.

// =============================================================================
// Imports
// =============================================================================

import { element, setText } from "./dom.js";
import { words }            from "./launchvalues.js";
import { send }             from "./session.js";
import { plural }           from "./format.js";


// =============================================================================
// Constants
// =============================================================================

const CHECK_DELAY_MS = 500;
export const SHOWN_HOSTS = 60;


// =============================================================================
// Helpers
// =============================================================================

// Up to SHOWN_HOSTS hosts as chips, and how many more there are. Always in one order (natural,
// so lab2 comes before lab10): Ansible's own order can change from one check to the next.
export function hostChips(holder, hosts) {
  const ordered = [...hosts].sort((one, two) => one.localeCompare(two, undefined, { numeric: true }));
  holder.replaceChildren(...ordered.slice(0, SHOWN_HOSTS).map((host) => element("span", "chip", host)));
  if (hosts.length > SHOWN_HOSTS) holder.append(element("span", "small muted", `and ${hosts.length - SHOWN_HOSTS} more`));
  return holder;
}

// The playbook's tags as chips: a click ticks a tag (only these run), another crosses it out
// (skip it), a third clears it. They fill the Only tags and Skip tags fields, which stay
// editable by hand.
function drawTagPicker(holder, form, tags) {
  const only = form.querySelector('[name="tags"]');
  const skip = form.querySelector('[name="skip_tags"]');
  if (!tags.length || (!only && !skip)) {
    holder.replaceChildren(...(tags.length ? [element("span", "small muted", `Tags in this playbook: ${tags.join(", ")}`)] : []));
    return;
  }
  const read  = (box) => new Set(box ? words(box.value) : []);
  const write = (box, set) => {
    if (!box) return;
    box.value = [...set].join(", ");
    box.dispatchEvent(new Event("input", { bubbles: true }));
  };
  const draw = () => {
    const ticked = read(only), crossed = read(skip);
    holder.replaceChildren(element("span", "small muted", "Tags in this playbook:"), ...tags.map((tag) => {
      const state = ticked.has(tag) ? "only" : crossed.has(tag) ? "skip" : "";
      const chip  = element("button", `chip tag-chip ${state}`, `${state === "only" ? "✓ " : state === "skip" ? "✕ " : ""}${tag}`);
      chip.type   = "button";
      chip.title  = { only: "Runs only tagged tasks; click to skip it instead", skip: "Skipped; click to clear",
                      "": "Click to run only this tag" }[state];
      chip.setAttribute("aria-label", `${tag}: ${state === "only" ? "only this" : state === "skip" ? "skipped" : "not chosen"}`);
      chip.addEventListener("click", () => {
        const nextOnly = read(only), nextSkip = read(skip);
        if (state === "" && only) nextOnly.add(tag);
        else if ((state === "only" || (state === "" && !only)) && skip) {
          nextOnly.delete(tag);
          nextSkip.add(tag);
        } else {
          nextOnly.delete(tag);
          nextSkip.delete(tag);
        }
        write(only, nextOnly);
        write(skip, nextSkip);
        draw();
      });
      return chip;
    }));
  };
  draw();
}


// =============================================================================
// Core logic
// =============================================================================

// ``parts``: state, hosts, tags, error, form. ``current()`` is the template shown (or null when
// it cannot be checked), ``values(template)`` reads the form, ``keyOf`` names a template, and
// ``drawn(template)`` is called after each answer.
export function selectionCheck(parts, { organization, current, values, keyOf, drawn }) {
  let selected = { hosts: [], ok: false };
  let timer    = null;
  const seenTags = new Map();

  function show(template, result) {
    selected = { hosts: result.hosts, ok: !result.error };
    setText(parts.state, result.error ? "Could not list the hosts"
      : `${plural(result.hosts.length, "host")}`);
    hostChips(parts.hosts, result.hosts);
    // Ansible lists only the chosen tags once some are chosen, so remember every tag seen.
    const seen = seenTags.get(keyOf(template)) ?? new Set();
    for (const tag of result.tags) seen.add(tag);
    seenTags.set(keyOf(template), seen);
    drawTagPicker(parts.tags, parts.form, [...seen].sort());
    parts.error.hidden = !result.error;
    setText(parts.error, result.error);
    drawn(template);
  }

  async function check() {
    const template = current();
    if (!template) return;
    let asked;
    try {
      asked = values(template);
    } catch (error) {
      show(template, { hosts: [], tags: [], error: error.message });
      return;
    }
    setText(parts.state, "Checking…");
    const result = await send("api/launch/preview", { org: organization, project: template.project,
                                                       template: template.slug, values: asked });
    if (current() !== template) return;
    show(template, result.ok ? result.body : { hosts: [], tags: [], error: result.body.error });
  }

  return {
    check,
    soon() {
      clearTimeout(timer);
      timer = setTimeout(() => check().catch(() => {}), CHECK_DELAY_MS);
    },
    stop() { clearTimeout(timer); },
    selected: () => selected,
  };
}
