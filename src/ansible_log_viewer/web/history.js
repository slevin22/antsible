// A config file's history on the Configurations page: its versions (who, when, what), the
// change between any two, and restoring one, which opens the editor with that version's text so
// the change is reviewed and checked like any other.

// =============================================================================
// Imports
// =============================================================================

import { rowButton }                 from "./actionrow.js";
import { dataTable }                 from "./datatable.js";
import { element, fillOptions, say } from "./dom.js";
import { lineDiff }                  from "./editor.js";
import { dateText }                  from "./format.js";
import { labelled }                  from "./forms.js";
import { inOrganization }            from "./orgs.js";
import { fetchJson }                 from "./session.js";


// =============================================================================
// Helpers
// =============================================================================

const NOW = "now";

async function textAt(organization, path, commit, current) {
  if (commit === NOW) return current.text;
  const found = await fetchJson(inOrganization(`api/config/version?path=${encodeURIComponent(path)}&commit=${commit}`, organization));
  return found.text;
}

function diffView(before, after) {
  const holder = element("div", "code diff");
  const lines = lineDiff(before, after);
  if (!lines.length) holder.append(element("p", "small muted", "These two versions are the same."));
  for (const line of lines) {
    const mark = { added: "+ ", removed: "- ", same: "  ", note: "" }[line.kind] ?? "  ";
    holder.append(element("div", `diff-line ${line.kind}`, `${mark}${line.text}`));
  }
  return holder;
}


// =============================================================================
// Core logic
// =============================================================================

// Show ``file``'s history in ``container``. ``restore(text)`` opens the editor with that text;
// ``close()`` goes back to the file.
export async function showHistory(container, organization, file, { restore, close }) {
  const reply = await fetchJson(inOrganization(`api/config/history?path=${encodeURIComponent(file.path)}`, organization));
  const back = rowButton("Back to the file", "Show the file as it is now");
  back.addEventListener("click", close);
  if (!reply.enabled) {
    container.replaceChildren(element("p", "note small", "The config's history is off on this server: git is not installed."), back);
    return;
  }
  const versions = reply.versions;
  const choices = [[NOW, "Now"], ...versions.map((item) => [item.commit, `${dateText(item.at, "year")} · ${item.author}`])];
  const from = element("select", "field");
  const to   = element("select", "field");
  fillOptions(from, choices);
  fillOptions(to, choices);
  from.value = versions[1]?.commit ?? versions[0]?.commit ?? NOW;
  to.value = NOW;
  const said = element("p", "small failed");
  said.hidden = true;
  const shown = element("div", "history-diff");
  const compare = async () => {
    say(said, "");
    try {
      const [before, after] = await Promise.all([textAt(organization, file.path, from.value, file), textAt(organization, file.path, to.value, file)]);
      shown.replaceChildren(diffView(before, after));
    } catch (error) {
      say(said, `That version could not be read: ${error.message}`);
    }
  };
  from.addEventListener("change", compare);
  to.addEventListener("change", compare);
  const picker = element("div", "form-actions");
  picker.append(labelled("From", from), labelled("To", to));

  const list = element("div");
  const rows = versions.map((item, index) => ({ ...item, index }));
  dataTable(list, rows, {
    id: "history", search: "Find versions", noun: "version", sort: "at", down: true,
    rowKey: (item) => item.commit, empty: "No versions yet.", noMatch: "No version matches these filters.",
    columns: [
      { key: "at", label: "When", value: (item) => item.at, render: (item) => dateText(item.at, "year"), className: "small" },
      { key: "author", label: "Who", value: (item) => item.author },
      { key: "message", label: "Change", value: (item) => item.message, fixed: true,
        render: (item) => (item.index === 0 ? [item.message, element("span", "small muted", " · the current version")] : item.message) },
      { key: "path", label: "File then", value: (item) => item.path, className: "mono small", shown: versions.some((item) => item.path !== file.path) },
    ],
    filters: [{ key: "author", label: "Person", kind: "select", all: "Everyone",
                options: (all) => [...new Set(all.map((item) => item.author))].sort().map((name) => [name, name]),
                match: (item, value) => item.author === value }],
    actions: (item) => {
      const look = rowButton("Compare with now", "Show what changed since this version");
      look.addEventListener("click", () => { from.value = item.commit; to.value = NOW; compare(); });
      if (item.index === 0 || file.can_edit === false) return [look];
      const again = rowButton("Restore…", "Open the editor with this version's text, to review and save");
      again.addEventListener("click", async () => restore(await textAt(organization, file.path, item.commit, file)));
      return [look, again];
    },
  });
  container.replaceChildren(back, element("h3", "section-title", "Compare"), picker, said, shown,
                            element("h3", "section-title", `Versions (${versions.length})`), list);
  if (versions.length > 1) compare();
}
