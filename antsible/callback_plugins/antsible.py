"""Ansible callback plugin that records a run for Antsible."""

# =============================================================================
# Imports
# =============================================================================

from __future__ import annotations

import atexit
import getpass
import functools
import json
import os
import sys

from pathlib import Path
from typing  import Any

# Lets the plugin work when Ansible is simply pointed at this folder, without the package
# being installed into Ansible's own Python environment.
sys.path.append(str(Path(__file__).resolve().parents[2]))

from ansible                  import context
from ansible.plugins.callback import CallbackBase
from ansible.playbook.handler import Handler
from ansible.release          import __version__ as ansible_version
from ansible.utils.display    import Display

from antsible                      import debug_capture
from antsible.events               import RUN_ID, EventWriter, new_run_id
from antsible.host_facts           import GATHERING, safe_facts
from antsible.log_writer           import write_ordered_log
from antsible.redaction            import (MIN_KNOWN_LENGTH, MIN_LEARNED_LENGTH, Redactor,
                                           leaf_values)
from antsible.ansible_vault_values import VaultScanner


# =============================================================================
# Constants
# =============================================================================

# What a registered result's secret is in: a command's output, a file's content, a value.
REGISTERED_SECRET_FIELDS = ("stdout", "stdout_lines", "content", "value", "secret", "token")

DOCUMENTATION = """
    name: antsible
    type: notification
    short_description: Record a run for Antsible
    description:
      - Records every event of a run, with secrets masked, for live viewing.
      - Writes a log in playbook order when the run ends.
    requirements:
      - Enable with C(callbacks_enabled = antsible).
    options:
      run_dir:
        description: Folder that holds one subfolder per run.
        type: path
        default: ~/.local/share/antsible/runs
        env: [{name: ANTSIBLE_RUN_DIR}]
        ini: [{section: callback_antsible, key: run_dir}]
      capture_debug:
        description: Record -vvv level messages, shown only when a result is opened.
        type: bool
        default: true
        env: [{name: ANTSIBLE_DEBUG}]
        ini: [{section: callback_antsible, key: capture_debug}]
      extra_secret_keys:
        description: More variable or field names whose values are always masked.
        type: list
        elements: str
        default: []
        env: [{name: ANTSIBLE_SECRET_KEYS}]
        ini: [{section: callback_antsible, key: extra_secret_keys}]
      extra_secret_patterns:
        description: Regular expressions whose matches are always masked.
        type: list
        elements: str
        default: []
        env: [{name: ANTSIBLE_SECRET_PATTERNS}]
        ini: [{section: callback_antsible, key: extra_secret_patterns}]
      safe_keys:
        description: Field names that look secret but should be shown.
        type: list
        elements: str
        default: []
        env: [{name: ANTSIBLE_SAFE_KEYS}]
        ini: [{section: callback_antsible, key: safe_keys}]
"""

# Playbook keywords and connection settings that hold passwords by definition.
PASSWORD_VARIABLES = (
    "ansible_password", "ansible_ssh_pass", "ansible_become_password",
    "ansible_become_pass", "ansible_sudo_pass", "ansible_su_pass",
)

ORGANIZATION_VARIABLE = "ANTSIBLE_ORGANIZATION"
PROJECT_VARIABLE      = "ANTSIBLE_PROJECT"


def _shell_user() -> str:
    """Who started a run from a shell, as ``shell:<user>``; empty when that cannot be told."""
    try:
        return f"shell:{getpass.getuser()}"
    except (KeyError, OSError):
        return ""
RUN_ID_VARIABLE       = "ANTSIBLE_RUN_ID"


# =============================================================================
# Helpers
# =============================================================================

def never_break_the_playbook(method: Any) -> Any:
    """Report an unexpected recording error once instead of disturbing the run."""
    @functools.wraps(method)
    def guarded(self: CallbackModule, *args: Any, **kwargs: Any) -> None:
        try:
            method(self, *args, **kwargs)
        except Exception as error:
            self.report_problem(method.__name__, error)
    return guarded


def task_of(result: Any) -> Any:
    """Return a result's task on any ansible-core version."""
    return result.task if hasattr(result, "task") else result._task


def host_of(result: Any) -> str:
    """Return a result's host name on any ansible-core version."""
    host = result.host if hasattr(result, "host") else result._host
    return host.get_name()


def data_of(result: Any) -> dict[str, Any]:
    """Return a result's data on any ansible-core version."""
    return dict(result.result if hasattr(result, "result") else result._result)


def include_chain(task: Any) -> list[str]:
    """Return locations of the includes and roles enclosing a task, outermost first."""
    chain  = []
    parent = getattr(task, "_parent", None)
    while parent is not None:
        if hasattr(parent, "get_path") and type(parent).__name__ != "Block":
            chain.append(str(parent.get_path()))
        parent = getattr(parent, "_parent", None)
    return chain[::-1]


# =============================================================================
# Core Logic
# =============================================================================

class CallbackModule(CallbackBase):
    """Translates Ansible callbacks into Antsible's run events."""

    CALLBACK_VERSION       = 2.0
    CALLBACK_TYPE          = "notification"
    CALLBACK_NAME          = "antsible"
    CALLBACK_NEEDS_ENABLED = True

    def __init__(self) -> None:
        super().__init__()
        self._owner_pid   = os.getpid()
        self._writer      : EventWriter | None  = None
        self._scanner     : VaultScanner | None = None
        self._redactor    = Redactor()
        self._playbook    = "playbook"
        self._base_dir    = Path.cwd()
        self._known_tasks : set[str] = set()
        self._finished    = False
        self._reported    = False
        self._typed_checked = False
        # Each host's gathered facts, cut to the allowlist, saved when the run ends.
        self._facts       : dict[str, dict[str, Any]] = {}

    def report_problem(self, where: str, error: Exception) -> None:
        """Warn on the terminal the first time recording fails."""
        if self._reported:
            return
        self._reported = True
        detail         = self._redactor.text(str(error))
        self._display.warning(f"antsible: {where}: {type(error).__name__}: {detail}")

    # -- run lifecycle --------------------------------------------------------

    @never_break_the_playbook
    def v2_playbook_on_start(self, playbook: Any) -> None:
        self._base_dir = Path(playbook._basedir)
        if self._writer is None:
            self._playbook = playbook._file_name

    @never_break_the_playbook
    def v2_playbook_on_play_start(self, play: Any) -> None:
        # The run is created at the first play so --syntax-check leaves nothing behind.
        if self._writer is None:
            self._open_run()
        self._learn_secrets(play)

        hosts = self._inventory_order(play)
        # How the play's hosts go through its tasks (linear, free, host_pinned): the page tells a
        # host that has finished its tasks from one that waits for the others by it.
        strategy = getattr(play, "strategy", "") or "linear"
        self._emit("play_start", uuid=play._uuid, name=play.get_name().strip(), hosts=hosts,
                   strategy=str(strategy))

    @never_break_the_playbook
    def v2_playbook_on_no_hosts_matched(self) -> None:
        self._emit("notice", text="skipping: no hosts matched")

    @never_break_the_playbook
    def v2_playbook_on_no_hosts_remaining(self) -> None:
        self._emit("notice", text="NO MORE HOSTS LEFT")

    @never_break_the_playbook
    def v2_playbook_on_stats(self, stats: Any) -> None:
        totals = {host: stats.summarize(host) for host in sorted(stats.processed)}
        # What set_stats gave for the whole run (not per host): a workflow hands it on to the
        # steps after this one. Masked like everything else written.
        custom = (getattr(stats, "custom", None) or {}).get("_run") or {}
        if custom:
            self._emit("stats", totals=totals, custom=custom)
        else:
            self._emit("stats", totals=totals)
        self._finish("finished")

    def _open_run(self) -> None:
        self._redactor = Redactor(
            extra_keys     = self.get_option("extra_secret_keys"),
            extra_patterns = self.get_option("extra_secret_patterns"),
            safe_keys      = self.get_option("safe_keys"),
        )
        root         = Path(self.get_option("run_dir")).expanduser()
        # Antsible names runs it starts, so that it can link to them before they begin.
        given        = os.environ.get(RUN_ID_VARIABLE, "")
        run_id       = given if RUN_ID.match(given) else new_run_id(self._playbook)
        self._writer = EventWriter(root / run_id, self._redactor)
        # Antsible sets these when it starts a run; for a run started by hand, they say where it
        # belongs, and without them only instance administrators see it.
        self._writer.write_start(self._playbook, ansible_version,
                                 organization = os.environ.get(ORGANIZATION_VARIABLE, ""),
                                 project      = os.environ.get(PROJECT_VARIABLE, ""),
                                 # A run Antsible did not start (ants-playbook): who ran it.
                                 launched_by  = "" if given else _shell_user())

        atexit.register(self._finish_if_interrupted)
        if self.get_option("capture_debug"):
            debug_capture.install(Display, self._record_debug)

    def _finish(self, outcome: str) -> None:
        if self._finished or self._writer is None:
            return
        self._finished = True
        self._emit("run_end", outcome=outcome)
        if self._facts:
            try:
                self._writer.write_facts(self._facts)
            except OSError as error:
                self.report_problem("saving facts", error)
        log_path = write_ordered_log(self._writer.run_dir)
        self._display.display(f"Ordered log: {log_path}")

    @never_break_the_playbook
    def _finish_if_interrupted(self) -> None:
        # Forked children inherit exit handlers; only the process that opened the run
        # may close it.
        if os.getpid() == self._owner_pid:
            self._finish("interrupted")

    # -- tasks and results ----------------------------------------------------

    @never_break_the_playbook
    def v2_runner_on_start(self, host: Any, task: Any) -> None:
        self._describe_task(task)
        self._emit("host_start", uuid=task._uuid, host=host.get_name())

    @never_break_the_playbook
    def v2_runner_on_ok(self, result: Any) -> None:
        self._host_result(result, "changed" if result.is_changed() else "ok")

    @never_break_the_playbook
    def v2_runner_on_failed(self, result: Any, ignore_errors: bool = False) -> None:
        self._host_result(result, "ignored" if ignore_errors else "failed")

    @never_break_the_playbook
    def v2_runner_on_skipped(self, result: Any) -> None:
        self._host_result(result, "skipped")

    @never_break_the_playbook
    def v2_runner_on_unreachable(self, result: Any) -> None:
        self._host_result(result, "unreachable")

    @never_break_the_playbook
    def v2_runner_item_on_ok(self, result: Any) -> None:
        self._item_result(result, "changed" if result.is_changed() else "ok")

    @never_break_the_playbook
    def v2_runner_item_on_failed(self, result: Any) -> None:
        self._item_result(result, "failed")

    @never_break_the_playbook
    def v2_runner_item_on_skipped(self, result: Any) -> None:
        self._item_result(result, "skipped")

    @never_break_the_playbook
    def v2_runner_retry(self, result: Any) -> None:
        data = data_of(result)
        left = int(data.get("retries", 0)) - int(data.get("attempts", 0))
        self._emit("retry", uuid=task_of(result)._uuid, host=host_of(result), left=left)

    @never_break_the_playbook
    def v2_playbook_on_include(self, included_file: Any) -> None:
        self._emit(
            "include",
            uuid  = included_file._task._uuid,
            file  = str(included_file._filename),
            hosts = [host.get_name() for host in included_file._hosts],
        )

    def _learn_registered(self, task: Any, data: dict[str, Any]) -> None:
        """A result registered under a secret-looking name (``register: db_password``) holds
        a secret the run made itself: its output is learned, so it is masked here and from
        now on. Facts set under such names are learned by the redactor already."""
        registered = getattr(task, "register", None)
        # A name on older ansible-core; newer ones map each name to where its value comes from.
        names = [registered] if isinstance(registered, str) else \
                [*registered] if isinstance(registered, dict) else []
        if not any(isinstance(name, str) and self._redactor.is_sensitive_key(name)
                   for name in names):
            return
        for field in REGISTERED_SECRET_FIELDS:
            if data.get(field) not in (None, "", []):
                self._redactor.learn(data[field], MIN_LEARNED_LENGTH)

    def _host_result(self, result: Any, status: str) -> None:
        self._describe_task(task_of(result))
        data      = data_of(result)
        self._learn_registered(task_of(result), data)
        if str(task_of(result).action) in GATHERING and "ansible_facts" in data:
            gathered = safe_facts(data.get("ansible_facts"))
            if status in ("ok", "changed"):
                self._facts.setdefault(host_of(result), {}).update(gathered)
            # The result keeps only the allowed facts too: the full set holds the host's
            # environment, command lines and more, which anyone who can see the run would read.
            data = {**data, "ansible_facts": gathered}
        delegated = (data.get("_ansible_delegated_vars") or {}).get("ansible_host")
        self._emit(
            "host_result",
            uuid      = task_of(result)._uuid,
            host      = host_of(result),
            status    = status,
            delegated = delegated,
            verbose   = bool(data.get("_ansible_verbose_always")),
            result    = data,
        )

    def _item_result(self, result: Any, status: str) -> None:
        data  = data_of(result)
        label = data.get("_ansible_item_label", data.get("item"))
        self._emit(
            "item_result",
            uuid   = task_of(result)._uuid,
            host   = host_of(result),
            status = status,
            label  = label,
            result = data,
        )

    def _describe_task(self, task: Any) -> None:
        if task._uuid in self._known_tasks:
            return
        self._known_tasks.add(task._uuid)
        self._emit(
            "task",
            uuid    = task._uuid,
            name    = task.get_name().strip(),
            action  = str(task.action),
            path    = str(task.get_path() or ""),
            chain   = include_chain(task),
            handler = isinstance(task, Handler),
        )

    def _record_debug(self, host: str, uuid: str, message: str) -> None:
        self._emit("debug", uuid=uuid, host=host, text=message)

    def _emit(self, kind: str, **fields: Any) -> None:
        if self._writer is not None:
            self._writer.write(kind, **fields)

    # -- inventory and secrets ------------------------------------------------

    def _inventory_order(self, play: Any) -> list[str]:
        inventory = play.get_variable_manager()._inventory
        hosts     = inventory.get_hosts(play.hosts, order=play.order)
        return [host.get_name() for host in hosts]

    def _learn_secrets(self, play: Any) -> None:
        manager   = play.get_variable_manager()
        inventory = manager._inventory

        self._learn_vaulted(play, inventory)

        # Survey passwords, whatever they are called. Antsible names them; never their values.
        for name in os.environ.get("ANTSIBLE_SECRET_VARIABLES", "").split(","):
            if name:
                # As typed: a password may hold "{{" and is still a password.
                self._redactor.learn(manager.extra_vars.get(name), literal=True)

        # Every secret field of a credential handed to this run, however it was given (an extra
        # variable, an environment variable or a file): Antsible lists their values in a
        # private file that only this run can read.
        listed = os.environ.get("ANTSIBLE_SECRET_VALUES_FILE", "")
        if listed:
            try:
                with open(listed, encoding="utf-8") as handle:
                    for value in json.load(handle):
                        self._redactor.learn(value, literal=True)
            except (OSError, ValueError):
                pass

        for prompt in play.vars_prompt or []:
            if prompt.get("private", True):
                self._redactor.learn(play.vars.get(prompt["name"]))

        for host in inventory.get_hosts(play.hosts):
            variables = manager.get_vars(play=play, host=host, include_hostvars=False)
            self._redactor.learn_sensitive_keys(variables)
            for name in PASSWORD_VARIABLES:
                self._redactor.learn(variables.get(name))

        # Before the typed values are learned themselves (a typed api_token is masked too):
        # does any of them hold a secret this run knows from elsewhere?
        self._check_typed(manager.extra_vars)
        self._redactor.learn_sensitive_keys(dict(manager.extra_vars))

    def _check_typed(self, extra_vars: Any) -> None:
        """Note, once, how many of the launching person's values hold a known secret. Only the
        count is written, never which values."""
        if self._typed_checked:
            return
        self._typed_checked = True
        names  = [name for name in os.environ.get("ANTSIBLE_TYPED_VARIABLES", "").split(",")
                  if name]
        typed  = [leaf for name in names for leaf in leaf_values(extra_vars.get(name))]
        typed += [context.CLIARGS.get("subset") or ""]
        hits   = sum(1 for value in typed if isinstance(value, str)
                     and len(value.strip()) >= MIN_KNOWN_LENGTH
                     and self._redactor.holds_known(value))
        if hits:
            self._emit("probe", values=hits)

    def _learn_vaulted(self, play: Any, inventory: Any) -> None:
        loader = play.get_loader()
        if self._scanner is None:
            self._scanner = VaultScanner(loader)

        roots  = [self._base_dir]
        roots += [Path(role._role_path) for role in play.get_roles()]
        for source in inventory._sources or []:
            path = Path(str(source))
            if path.exists():
                roots.append(path if path.is_dir() else path.parent)
        roots += [Path(name) for name in loader._FILE_CACHE if Path(name).is_file()]

        for secret in self._scanner.scan(roots):
            self._redactor.learn(secret)
