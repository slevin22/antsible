// "Launch by webhook" in the template and workflow forms: who sends it and, for a push, which
// branch it must be about. The address and secret are made on the Launch page, and kept by
// Antsible, never in the file.

// =============================================================================
// Imports
// =============================================================================

import { element }                  from "./dom.js";
import { choice, input, labelled }  from "./forms.js";


// =============================================================================
// Constants
// =============================================================================

export const PROVIDERS = [["", "No: not launched by webhook"], ["github", "GitHub"], ["gitlab", "GitLab"],
                          ["gitea", "Gitea"], ["forgejo", "Forgejo"], ["plain", "Anything else (an HMAC signature)"]];


// =============================================================================
// Core logic
// =============================================================================

// The webhook as its file holds it, or undefined when there is none.
export function webhookYaml(webhook) {
  if (!webhook?.provider) return undefined;
  return { provider: webhook.provider, ...(webhook.branch ? { branch: webhook.branch } : {}) };
}

// The fields, changing ``draft.webhook``.
export function webhookFields(draft) {
  draft.webhook = { ...(draft.webhook ?? {}) };
  const grid = element("div", "builder-head");
  const provider = choice(PROVIDERS, draft.webhook.provider ?? "");
  const branch = input(draft.webhook.branch ?? "", "Any branch");
  const set = () => {
    draft.webhook = provider.value ? { provider: provider.value, ...(branch.value.trim() ? { branch: branch.value.trim() } : {}) } : {};
    branch.disabled = !provider.value;
  };
  provider.addEventListener("change", set);
  branch.addEventListener("input", set);
  branch.disabled = !provider.value;
  grid.append(labelled("Launched by", provider, "Its address and secret are made on the Launch page once saved"),
              labelled("Only for the branch", branch, "For a push, such as main; * matches any"));
  return grid;
}
