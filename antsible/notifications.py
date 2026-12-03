"""Telling people how runs went, and the workflow steps that write or call out.

A template or workflow may say who hears about its runs and when (``notify: {when, to}``):
on failure, when it works again after failing (fixed), or always. Each person may also
subscribe to a template or workflow in their Profile. Mail goes to people by their accounts'
addresses and to the addresses an organization allows (``outbound: email`` in org.yml); it says
how the run went, which hosts were in trouble and where to see it, and never holds secrets or
log text.

A workflow's ``email`` step writes to the same allowed recipients, and its ``webhook`` step calls
an address through the checked fetcher, optionally with a credential's token.
"""

# =============================================================================
# Imports
# =============================================================================

import json
import logging
import threading
import urllib.parse

from pathlib import Path
from typing  import Any

import yaml

from antsible.access        import is_named
from antsible.atomic        import write_private
from antsible.auth          import mail
from antsible.auth.identity import Identity
from antsible.config.model  import Organization
from antsible.fetcher       import FetchRefused, fetch
from antsible.runs          import read_ends
from antsible.templating    import ConditionFailed, render, render_value


# =============================================================================
# Constants
# =============================================================================

FAILED_STATES = frozenset({"failed", "timed out", "interrupted"})
GOOD_STATES   = frozenset({"finished", "succeeded"})
STATE_FILE    = "notified.json"
PREFERENCES   = "preferences"
EVENTS_FILE   = "events.jsonl"
MAX_RECIPIENTS = 50

LOGGER = logging.getLogger(__name__)


# =============================================================================
# Helpers
# =============================================================================

def should_tell(when: str, state: str, previous: str | None) -> bool:
    """Whether a rule asks to hear about a run that ended ``state`` (after ``previous``)."""
    if when == "always":
        return state != "cancelled"
    if when == "fixed":
        return state in GOOD_STATES and previous in FAILED_STATES
    return state in FAILED_STATES


def allowed_address(organization: Organization, address: str) -> bool:
    """Whether the organization lets its workflows and notifications write to ``address``."""
    address = address.lower()
    return any(address == entry.lower()
               or (entry.startswith("@") and address.endswith(entry.lower()))
               for entry in organization.outbound_email)


def trouble_hosts(run_folder: Path) -> list[str]:
    """The hosts that failed or could not be reached, from a run's final totals."""
    try:
        _, tail = read_ends(run_folder / EVENTS_FILE)
    except (OSError, ValueError):
        return []
    stats = next((event for event in tail if event.get("type") == "stats"), None)
    totals = stats.get("totals", {}) if stats else {}
    return sorted(host for host, counts in totals.items()
                  if counts.get("failures") or counts.get("unreachable"))


# =============================================================================
# Core Logic
# =============================================================================

class Notifier:
    """Sends notifications and the workflow steps' emails and webhooks."""

    def __init__(self, state_dir: Path, auth: Any, config_root: Path, run_dir: Path) -> None:
        self._state  = state_dir
        self._auth   = auth
        self._prefs  = config_root / PREFERENCES
        self.run_dir = run_dir
        self._lock   = threading.Lock()

    # -- who --------------------------------------------------------------------

    def _accounts(self) -> list[Any]:
        accounts = getattr(self._auth, "accounts", None)
        return [account for account in (accounts.accounts() if accounts else [])
                if account.email and not account.disabled]

    def recipients(self, organization: Organization, to: list[str]) -> list[str]:
        """Addresses for ``to``: people, groups and teams by their local accounts' addresses,
        and addresses the organization allows. Anything else is left out."""
        found: list[str] = []
        accounts = self._accounts()
        for entry in to:
            if "@" in entry and ":" not in entry.split("@", 1)[0]:
                if allowed_address(organization, entry) or any(
                        account.email.lower() == entry.lower() for account in accounts):
                    found.append(entry)
                continue
            found += [account.email for account in accounts
                      if is_named(organization, (entry,), Identity("local", account.username))]
        return list(dict.fromkeys(found))[:MAX_RECIPIENTS]

    def subscribers(self, thing: str, state: str, previous: str | None) -> list[str]:
        """People who subscribed to ``thing`` in their Profile and want to hear of this."""
        emails = {account.username: account.email for account in self._accounts()}
        found = []
        for path in sorted((self._prefs / "local").glob("*.yml")) if self._prefs.is_dir() else []:
            try:
                kept = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
            except (OSError, yaml.YAMLError):
                continue
            wanted = (kept.get("options") or {}).get("subscriptions") or []
            for item in wanted if isinstance(wanted, list) else []:
                if isinstance(item, dict) and item.get("thing") == thing \
                        and should_tell(str(item.get("when", "failure")), state, previous) \
                        and path.stem in emails:
                    found.append(emails[path.stem])
        return found

    # -- runs -------------------------------------------------------------------

    def _previous(self, organization: str, thing: str, state: str) -> str | None:
        """The state ``thing``'s last run ended in, keeping this one for next time."""
        path = self._state / "orgs" / organization / STATE_FILE
        with self._lock:
            try:
                kept = json.loads(path.read_text())
            except (OSError, ValueError):
                kept = {}
            previous = kept.get(thing)
            if state != "cancelled":
                kept[thing] = state
                path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                write_private(path, json.dumps(kept))
        return previous if isinstance(previous, str) else None

    def ended(self, organization: Organization, thing: str, name: str, state: str, who: str,
              link: str, rule: dict[str, Any], run_folder: Path | None = None) -> None:
        """A run of ``thing`` (template:project/slug or workflow:project/slug) ended."""
        previous = self._previous(organization.slug, thing, state)
        to = []
        if rule.get("to") and should_tell(rule.get("when", "failure"), state, previous):
            to += self.recipients(organization, list(rule["to"]))
        to += self.subscribers(thing, state, previous)
        to = list(dict.fromkeys(to))
        if not to or not mail.is_ready(self._auth.settings["smtp"]):
            return
        trouble = trouble_hosts(run_folder) if run_folder is not None else []
        word = "works again" if state in GOOD_STATES and previous in FAILED_STATES else state
        subject = f"[Antsible] {name} {word}"
        lines = [f"{name} {word}, in {organization.name}. Started by {who}."]
        if trouble:
            lines.append(f"Hosts in trouble ({len(trouble)}): {', '.join(trouble[:30])}"
                         + (" and more." if len(trouble) > 30 else ""))
        if link:
            lines.append(f"See it: {link}")
        lines.append("\nYou get this because of a notify rule or your subscription in Profile.")
        self._send(to, subject, "\n".join(lines))

    def _send(self, to: list[str], subject: str, text: str) -> None:
        settings = self._auth.settings["smtp"]

        def deliver() -> None:
            for address in to:
                try:
                    mail.send(settings, address, subject, text)
                except Exception as error:  # Mail trouble never stops a run's ending.
                    LOGGER.warning("Notification to %s failed: %s", address, type(error).__name__)
        threading.Thread(target=deliver, daemon=True, name="notify").start()

    # -- workflow steps ---------------------------------------------------------

    def email_step(self, organization: Organization, call: dict[str, Any],
                   context: dict[str, Any]) -> tuple[bool, str]:
        """A workflow's email step: to allowed recipients only, with {{ }} filled in."""
        if not mail.is_ready(self._auth.settings["smtp"]):
            return False, "Email is not set up on this server (Server settings, Email)."
        to = self.recipients(organization, list(call.get("to", [])))
        if not to:
            return False, ("None of its recipients may be written to: people need accounts "
                           "with addresses, and other addresses must be allowed in org.yml.")
        try:
            subject = render(str(call.get("subject", "")), context)[:200]
            text    = render(str(call.get("text", "")), context)
        except ConditionFailed as unreadable:
            return False, str(unreadable)
        settings = self._auth.settings["smtp"]
        sent = 0
        for address in to:
            try:
                mail.send(settings, address, subject, text)
                sent += 1
            except Exception as error:  # Said in the step's message, never raised.
                LOGGER.warning("Workflow email to %s failed: %s", address, type(error).__name__)
        return sent > 0, f"Sent to {sent} of {len(to)}."

    def webhook_step(self, organization: Organization, call: dict[str, Any],
                     context: dict[str, Any], token: str | None) -> tuple[bool, str]:
        """A workflow's webhook step, through the checked fetcher."""
        try:
            url  = render(str(call["url"]), context)
            body = render_value(call.get("body"), context) if "body" in call else None
        except ConditionFailed as unreadable:
            return False, str(unreadable)
        # The host is the one written in the step: {{ }} filling it in could send the step's
        # token anywhere the person launching chose.
        written = urllib.parse.urlsplit(str(call["url"])).netloc
        if "{" in written or urllib.parse.urlsplit(url).netloc != written:
            return False, "{{ }} may fill in a webhook's path and query, never its host."
        headers = {"Content-Type": "application/json"} if body is not None else {}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        try:
            answer = fetch(url, method=str(call.get("method", "POST")),
                           body=json.dumps(body).encode() if body is not None else None,
                           headers=headers, allowed=frozenset(organization.outbound_hosts))
        except FetchRefused as refused:
            return False, str(refused)
        ok = 200 <= answer.status < 300
        return ok, f"{url.split('?')[0]} answered {answer.status}."


# =============================================================================
# Wiring
# =============================================================================

def wire(notifier: Notifier, runner: Any, engine: Any, orgs: Any) -> None:
    """Tell ``notifier`` of every run's and workflow run's ending, and let the workflow engine
    send its email and webhook steps through it."""
    def link(page: str, organization: str, run_id: str) -> str:
        public = str(orgs.auth.settings["https"].get("public_url") or "").rstrip("/")
        return f"{public}/{page}?org={organization}#{run_id}" if public else ""

    def run_ended(launch: Any, record: Any) -> None:
        organization = orgs.watcher.config.organizations.get(launch.organization)
        if organization is None:
            return
        template = launch.template
        notifier.ended(organization, f"template:{launch.project.slug}/{template.slug}",
                       template.name, record.state, record.who,
                       link("run.html", organization.slug, record.run_id), template.notify,
                       notifier.run_dir / record.run_id)

    def workflow_ended(record: Any, workflow: Any) -> None:
        organization = orgs.watcher.config.organizations.get(record.organization)
        if organization is None:
            return
        notifier.ended(organization, f"workflow:{record.project}/{workflow.slug}", workflow.name,
                       record.state, record.who,
                       link("workflow.html", organization.slug, record.run_id), workflow.notify)

    def call_out(record: Any, step: Any, readable: dict[str, Any]) -> tuple[bool, str]:
        organization = orgs.watcher.config.organizations.get(record.organization)
        if organization is None:
            return False, "The organization could not be read."
        if step.action == "email":
            ok, said = notifier.email_step(organization, step.call, readable)
        else:
            name  = step.call.get("credential")
            token = runner.token_of(organization.slug, name) if name else None
            if name and token is None:
                return False, f"The credential {name} is not a token credential with a secret."
            ok, said = notifier.webhook_step(organization, step.call, readable, token)
        orgs.activity.record(organization.slug, "antsible", f"workflow.{step.action}",
                             thing=f"workflow:{record.project}/{record.workflow}",
                             outcome="done" if ok else "failed", detail=f"step {step.name}: {said}")
        return ok, said

    runner.on_end   = run_ended
    engine.on_end   = workflow_ended
    engine.call_out = call_out
