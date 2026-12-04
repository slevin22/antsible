// The organization's known SSH hosts, on the Credentials page: each host its runs have met, its
// key's type and fingerprint, and Forget for a host whose key changed for a good reason (built
// again, say), so the next run records the new key. A run refused for a changed key links here
// as #known-hosts/<host>, which opens the list with that host marked.

// =============================================================================
// Imports
// =============================================================================

import { element, sayProblem, setText } from "./dom.js";
import { confirmAction }                from "./confirm.js";
import { inOrganization }               from "./orgs.js";
import { fetchJson, send }              from "./session.js";


// =============================================================================
// Core logic
// =============================================================================

// The host the address asks to see (#known-hosts/<host>), or null; "" for the list alone.
export function askedHost(hash = location.hash) {
  const [part, host = ""] = decodeURIComponent(hash.slice(1)).split("/");
  return part === "known-hosts" ? host : null;
}

function hostRow(entry, view, organization, redraw, marked) {
  const row  = element("div", `known-host${entry.host === marked ? " marked" : ""}`);
  const name = element("strong", "mono", entry.host);
  name.title = entry.names.join(", ");
  const key  = element("span", "small muted mono known-key", `${entry.type} ${entry.fingerprint}`);
  key.title  = `${entry.type} ${entry.fingerprint}`;
  row.append(name, key);
  if (view.can_forget) {
    const forget = element("button", "button small-button", "Forget");
    forget.type  = "button";
    forget.title = `Forget ${entry.host}'s key; the next run records the key it meets`;
    forget.addEventListener("click", async () => {
      const detail = element("p", "small", "Do this when you know why its key changed (the host was built again, say). Otherwise its new key may not be the host's at all. The next run records whatever key it meets.");
      if (!(await confirmAction(`Forget ${entry.host}'s key?`, detail, "Forget it", "Keep it", true))) return;
      const result = await send("api/known-hosts/forget", { org: organization, host: entry.host });
      if (!result.ok) {
        const problem = element("p", "small failed");
        sayProblem(problem, result.body, `The server said ${result.status}.`);
        row.append(problem);
        return;
      }
      await redraw();
    });
    row.append(forget);
  }
  return row;
}

// Draw the known hosts into ``holder`` (a <details>), opening it when the address asks.
export async function drawKnownHosts(holder, organization) {
  const summary = holder.querySelector("summary");
  const list    = holder.querySelector(".known-hosts");
  const redraw  = () => drawKnownHosts(holder, organization);
  let view;
  try {
    view = await fetchJson(inOrganization("api/known-hosts", organization));
  } catch {
    holder.hidden = true;
    return;
  }
  holder.hidden = false;
  setText(summary, `Known hosts (${view.hosts.length})`);
  const marked = askedHost();
  if (marked !== null) holder.open = true;
  list.replaceChildren(
    element("p", "small muted", "Each host's SSH key as runs first met it. A run refuses a host whose key has changed since; forget the old key here when you know why it changed."),
    ...(view.hosts.length ? view.hosts.map((entry) => hostRow(entry, view, organization, redraw, marked))
      : [element("p", "small muted", "No runs have connected to a host yet.")]));
  if (marked) list.querySelector(".known-host.marked")?.scrollIntoView({ block: "nearest" });
}
