// A template's or workflow's webhook on the Launch page: who launches it, and for its editors,
// its address and a way to make a new address and secret (shown once; the old ones stop).

// =============================================================================
// Imports
// =============================================================================

import { rowButton }      from "./actionrow.js";
import { confirmAction }  from "./confirm.js";
import { addFact, element, setText, sayProblem } from "./dom.js";
import { inOrganization } from "./orgs.js";
import { send }           from "./session.js";
import { PROVIDERS }      from "./webhookfields.js";


// =============================================================================
// Constants
// =============================================================================

// Where each provider wants the secret, said plainly.
const WHERE = {
  github : "In GitHub: Settings, Webhooks, Add webhook. Payload URL: the address; Content type: application/json; Secret: the secret.",
  gitlab : "In GitLab: Settings, Webhooks. URL: the address; Secret token: the secret.",
  gitea  : "In Gitea: Settings, Webhooks, Gitea. Target URL: the address; Secret: the secret.",
  forgejo: "In Forgejo: Settings, Webhooks, Forgejo. Target URL: the address; Secret: the secret.",
  plain  : "Send a POST to the address with X-Antsible-Signature: sha256=<HMAC-SHA256 of the body, with the secret as its key>.",
};


// =============================================================================
// Core logic
// =============================================================================

export function webhookFact(facts, organization, item, workflow) {
  const hook = item.webhook;
  if (!hook?.provider) return;
  const name = Object.fromEntries(PROVIDERS)[hook.provider] ?? hook.provider;
  const holder = element("span", "webhook-fact");
  holder.append(`${name}${hook.branch ? `, pushes to ${hook.branch}` : ""}`);
  if (item.can_edit) {
    const open = rowButton("Address…", "Its webhook address, and a way to make a new address and secret");
    open.classList.add("small-button");
    const panel = element("div", "note webhook-panel");
    panel.hidden = true;
    const ask = { org: organization, project: item.project, ...(workflow ? { workflow: item.slug } : { template: item.slug }) };
    open.addEventListener("click", async () => {
      panel.hidden = !panel.hidden;
      if (panel.hidden) return;
      const query = new URLSearchParams({ project: item.project, template: workflow ? "" : item.slug, workflow: workflow ? item.slug : "" });
      const reply = await fetch(inOrganization(`api/webhook?${query}`, organization));
      const view = reply.ok ? await reply.json() : { address: null };
      const make = rowButton(view.address ? "Make a new address and secret…" : "Make the address and secret", "");
      const said = element("p", "small");
      panel.replaceChildren(element("p", "small", view.address ? `Address: ${location.origin}${view.address}` : "No address yet."), make, said);
      make.addEventListener("click", async () => {
        if (view.address && !await confirmAction("Make a new address and secret?",
          "The old ones stop working at once; change them where the webhook is sent from.", "Make new ones", "Keep the old")) return;
        const made = await send("api/webhooks/secret", ask);
        if (!made.ok) {
          sayProblem(said, made.body, `The server said ${made.status}.`);
          return;
        }
        const box = element("div", "temporary-password");
        box.append(element("p", "small", "Shown only now. Put them where the webhook is sent from:"),
                   element("p", "small", "Address"), element("code", "mono", `${location.origin}${made.body.address}`),
                   element("p", "small", "Secret"), element("code", "mono", made.body.secret),
                   element("p", "small muted", WHERE[hook.provider] ?? ""));
        panel.replaceChildren(box);
      });
    });
    holder.append(" ", open, panel);
  }
  addFact(facts, "Webhook", holder);
}
