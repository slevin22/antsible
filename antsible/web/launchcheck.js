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

// ``parts``: state, hosts, tags, error, form, run (its button). ``current()`` is the template
// shown (or null when it cannot be checked), ``values(template)`` reads the form, ``keyOf`` names
// a template, and ``drawn(template)`` is called after each answer.
//
// The check runs only when asked (it reads the inventory, which may call out to a cloud's API):
// a change to the values afterwards says the answer is out of date rather than asking again.
export function selectionCheck(parts, { organization, current, values, keyOf, drawn }) {
  let selected = { hosts: [], ok: false };
  // What the answer shown was for: the template and its values, as text.
  let checked  = "";
  const seenTags = new Map();
  const askedFor = (template) => {
    try {
      return `${keyOf(template)} ${JSON.stringify(values(template))}`;
    } catch {
      return "";
    }
  };

  function show(template, result) {
    selected = { hosts: result.hosts, ok: !result.error };
    checked  = askedFor(template);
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
    setText(parts.state, "Checking… (it reads the inventory, so it may take a minute)");
    parts.run.disabled = true;
    try {
      const result = await send("api/launch/preview", { org: organization, project: template.project,
                                                         template: template.slug, values: asked });
      if (current() !== template) return;
      show(template, result.ok ? result.body : { hosts: [], tags: [], error: result.body.error });
    } finally {
      parts.run.disabled = false;
    }
  }

  // The values or the template changed: an answer for others says so; none says to run it.
  function changed() {
    const template = current();
    if (!template) return;
    const fresh = checked && checked === askedFor(template);
    if (fresh) return;
    const forThis = checked.startsWith(`${keyOf(template)} `);
    if (!forThis) {
      selected = { hosts: [], ok: false };
      parts.hosts.replaceChildren();
      parts.error.hidden = true;
      setText(parts.error, "");
    }
    setText(parts.state, forThis ? "The values changed since the check; run it again to be sure" : "Not checked yet");
  }

  function fresh() {
    const template = current();
    return Boolean(template && checked && checked === askedFor(template));
  }

  parts.run.addEventListener("click", () => check().catch(() => {}));
  return {
    check,
    // Kept under its old name: callers say the values changed.
    soon: changed,
    stop() {},
    // Whether the answer shown was for the template and values shown now.
    fresh,
    // The hosts the last check found, only while the values are still the ones it was run for.
    selected: () => (fresh() ? selected : { hosts: [], ok: false }),
  };
}
