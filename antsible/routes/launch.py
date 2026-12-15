"""Web routes for launching: the templates a person may see, previewing and launching one, and
cancelling or running again a run Antsible started.

Values a template does not let people change are its own, whatever a request says. Everything a
request may change is checked here before the runner sees it.
"""

# =============================================================================
# Imports
# =============================================================================

import json
import re

from dataclasses import replace

from http   import HTTPStatus
from typing import Any

from antsible.access              import WHOLE_ORGANIZATION, Thing
from antsible.activity            import who
from antsible.auth.identity       import Identity
from antsible.routes.auth         import Reply, problem
from antsible.config.kinds        import TAG, VARIABLE
from antsible.config.model        import Organization, Project, Question, Template
from antsible.config.schema       import Plain
from antsible.config.survey       import answers_problem, references_in, with_defaults
from antsible.config.yaml_lines   import YamlProblem, read_yaml
from antsible.routes.orgs         import NOT_FOUND, OrgRoutes
from antsible.probes              import PAUSED, REFUSED, TOO_MANY, ProbeGuard, matches_secret
from antsible.running.ansible_cfg import read_project_config
from antsible.templating          import ConditionFailed, launch_context, names_of, render
from antsible.running             import Launch, LaunchRefused, Runner
from antsible.running.launches    import refused_variables
from antsible.runs                import failed_hosts
from antsible.survey_options      import SurveyOptions


# =============================================================================
# Constants
# =============================================================================

MAX_LIMIT_CHARACTERS = 500
MAX_TAGS             = 50
MAX_VARIABLES_BYTES  = 32 * 1024
RUN_ID               = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,150}$")
# Inventories or credentials chosen at launch: at most this many, each a folder or credential
# name.
MAX_CHOSEN           = 50
CHOSEN_NAME          = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,62}")


# =============================================================================
# Helpers
# =============================================================================

def thing_of(project: Project, template: Template) -> Thing:
    return Thing("template", template.name, project=project.name)


def _tags_problem(name: str, value: Any) -> str | None:
    if not isinstance(value, list) or len(value) > MAX_TAGS:
        return f"{name} should be a list of up to {MAX_TAGS} tags."
    wrong = [tag for tag in value if not isinstance(tag, str) or TAG.check(tag, ())]
    return f"These are not tags: {', '.join(map(str, wrong))}." if wrong else None


def value_problem(name: str, value: Any) -> str | None:
    """Why one changed launch value is not acceptable, or ``None`` when it is."""
    if name == "limit":
        # One line of printable text: a control character (a NUL, say) cannot go on a command
        # line at all.
        ok = (isinstance(value, str) and len(value) <= MAX_LIMIT_CHARACTERS
              and not any(ord(character) < 32 or ord(character) == 127 for character in value))
        if ok and value.lstrip().startswith(("-", "@")):
            # "@file" reads hosts from a file on the server; "-" would read as an option.
            return "A limit may not start with - or @."
        return None if ok else "The limit should be hosts or groups on one line."
    if name in ("tags", "skip_tags"):
        return _tags_problem(name, value)
    if name in ("check", "diff"):
        return None if isinstance(value, bool) else f"{name} should be true or false."
    if name in ("inventories", "credentials"):
        ok = (isinstance(value, list) and len(value) <= MAX_CHOSEN
              and all(isinstance(item, str) and CHOSEN_NAME.fullmatch(item) for item in value)
              and len(set(value)) == len(value))
        if not ok:
            return f"{name.capitalize()} should be a list of names, each once."
        return "Choose at least one inventory." if name == "inventories" and not value else None
    if name == "verbosity":
        ok = isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= 4
        return None if ok else "Verbosity should be 0 to 4."
    if not isinstance(value, dict):
        return "Variables should be a mapping of names to values."
    if len(json.dumps(value)) > MAX_VARIABLES_BYTES:
        return "Variables are larger than 32 KiB."
    wrong = [key for key in value if not isinstance(key, str) or VARIABLE.check(key, ())]
    if wrong or Plain().check(value, ()):
        return "Variables need plain names and plain values."
    return None


def placed(message: str, line: int | None) -> Reply:
    """A problem with typed variables, led by its line when it has one."""
    return Reply({"problem": f"Line {line}: {message}" if line else message, "line": line})


def variables_from_yaml(text: str) -> dict[str, Any] | str:
    """Variables typed as YAML, as the launch form sends them, or why they cannot be read.
    They are read as config is (no tags, anchors or merges); value_problem checks them after."""
    if len(text.encode("utf-8")) > MAX_VARIABLES_BYTES:
        return "Variables are larger than 32 KiB."
    try:
        value = read_yaml(text).value
    except YamlProblem as unreadable:
        return f"Variables, line {unreadable.line}: {unreadable.message}"
    if not isinstance(value, dict):
        return "Variables should be YAML names and values, one per line, as name: value."
    return value


def question_view(question: Question) -> dict[str, Any]:
    """A survey question as the launch form draws it."""
    return {"name": question.name, "label": question.label, "help": question.help,
            "type": question.type, "default": question.default, "required": question.required,
            "required_when": question.required_when, "min": question.minimum,
            "max": question.maximum, "pattern": question.pattern,
            "options": list(question.options) if question.options is not None else None,
            "worked_out": question.source is not None, "source": question.source,
            "depends_on": references_in(question)}


def launch_values(template: Template, asked: Any) -> dict[str, Any] | str:
    """The template's defaults with the asked changes, or why the changes are refused."""
    values: dict[str, Any] = {
        "limit": template.limit, "tags": list(template.tags), "skip_tags": list(template.skip_tags),
        "check": template.check, "diff": template.diff, "verbosity": template.verbosity,
        "vars" : dict(template.vars),
        "inventories": list(template.inventories), "credentials": list(template.credentials),
    }
    if asked is None:
        return values
    if not isinstance(asked, dict):
        return "Launch values should be a mapping."
    for name, value in asked.items():
        if name not in values:
            return f"There is no launch value “{name}”."
        if name == "vars" and isinstance(value, str):
            value = variables_from_yaml(value)
            if isinstance(value, str):
                return value
        if value == values[name]:
            continue
        if name not in template.ask:
            return f"This template does not let “{name}” be changed at launch."
        wrong = value_problem(name, value)
        if wrong:
            return wrong
        values[name] = {**values["vars"], **value} if name == "vars" else value
    return values


def chosen_template(template: Template, values: dict[str, Any]) -> Template:
    """The template a launch runs: its own, with the inventories and credentials chosen at
    launch in place of its defaults when it lets them be chosen. Named inventories chosen
    replace a file it names."""
    inventories = tuple(values.get("inventories", template.inventories))
    credentials = tuple(values.get("credentials", template.credentials))
    if inventories == template.inventories and credentials == template.credentials:
        return template
    return replace(template, inventories=inventories, credentials=credentials,
                   inventory="" if inventories else template.inventory)


def _plain_answers(template: Template, given: Any) -> dict[str, Any]:
    """Answers given for a selection check, as they are, leaving out passwords."""
    if not isinstance(given, dict):
        return {}
    return {name: value for name, value in given.items()
            if (found := template.question(name)) is not None and found.type != "password"}


def fill_values(values: dict[str, Any], template: Template, project: Project,
                answers: dict[str, Any], person: str) -> dict[str, Any] | str:
    """Launch values with {{ }} filled in (the limit and tags; answers are never filled), then
    checked again, so nothing {{ }} gives can get past the rules a typed value meets."""
    if not any("{{" in text for text in [values["limit"], *values["tags"], *values["skip_tags"]]):
        return values
    context = launch_context(template.name, project.name, answers, person)
    try:
        filled = {**values, "limit": render(values["limit"], context),
                  "tags": [render(tag, context) for tag in values["tags"]],
                  "skip_tags": [render(tag, context) for tag in values["skip_tags"]]}
    except ConditionFailed as unreadable:
        return f"A launch value could not be filled in: {unreadable}"
    if values["limit"].strip() and not filled["limit"].strip():
        return "The limit came out empty when filled in, so the run would reach every host."
    for name in ("limit", "tags", "skip_tags"):
        wrong = value_problem(name, filled[name])
        if wrong:
            return f"Filled in, {wrong[0].lower()}{wrong[1:]}"
    return filled


# =============================================================================
# Core Logic
# =============================================================================

class LaunchRoutes:
    """Answers the launch requests; the server only passes them on."""

    def __init__(self, orgs: OrgRoutes, runner: Runner, options: SurveyOptions | None = None,
                 ) -> None:
        self.orgs    = orgs
        self.runner  = runner
        self.options = options
        # Set by the server: what notes possible probes and pauses people.
        self.guard: ProbeGuard | None = None
        if options is not None:
            # Option sources on the web may reach only public hosts and those the
            # organization allows (org.yml, outbound: hosts).
            def allowed(slug: str) -> frozenset[str]:
                found = orgs.watcher.config.organizations.get(slug)
                return frozenset(found.outbound_hosts) if found is not None else frozenset()
            options.allowed_hosts = allowed

    def organization_for(self, person: Identity | None, slug: Any) -> Organization | None:
        return self.orgs.member_of(person, slug) if isinstance(slug, str) else None

    def _template(self, person: Identity | None, body: dict[str, Any], action: str,
                  ) -> tuple[Organization, Project, Template] | Reply:
        organization = self.organization_for(person, body.get("org"))
        project      = organization.projects.get(body.get("project", "")) if organization else None
        template     = project.templates.get(body.get("template", "")) if project else None
        if organization is None or project is None or template is None:
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        if not self.orgs.allows(organization, person, action, thing_of(project, template)):
            self.orgs.activity.record(organization.slug, who(person), "refused",
                                      thing=f"template:{project.name}/{template.name}")
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        return organization, project, template

    def _project_config(self, organization: str, project: Project,
                        repository: str) -> dict[str, list[str]]:
        """What the repository's ansible.cfg would not give a run, and what it warns of."""
        roots = self.runner.files.roots(organization, project)
        root  = roots.get(repository)
        if root is None:
            return {"ignored": [], "warnings": []}
        found = read_project_config(root, project.cfg_allowed)
        return {"ignored": found.ignored, "warnings": found.warnings}

    def _cached_config(self, cache: dict[tuple[str, str], dict[str, list[str]]],
                       organization: str, project: Project, repository: str,
                       ) -> dict[str, list[str]]:
        key = (project.slug, repository)
        if key not in cache:
            cache[key] = self._project_config(organization, project, repository)
        return cache[key]

    def templates_of(self, person: Identity | None, slug: str) -> Reply:
        """Every template a person may see in an organization, with its defaults."""
        organization = self.organization_for(person, slug)
        if organization is None:
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        listed = []
        configs: dict[tuple[str, str], dict[str, list[str]]] = {}
        for project in sorted(organization.projects.values(), key=lambda item: item.name.lower()):
            for template in sorted(project.templates.values(), key=lambda item: item.name.lower()):
                thing  = thing_of(project, template)
                allows = self.orgs.allows
                if not allows(organization, person, "template.view", thing):
                    continue
                listed.append({
                    "project"     : project.slug,  "project_name": project.name,
                    "slug"        : template.slug, "name"        : template.name,
                    "description" : template.description, "group": list(template.group),
                    "also_in"     : [list(group) for group in template.also_in],
                    "file"        : template.file,
                    "playbook"    : template.playbook, "repository": template.repository,
                    # Why its playbook cannot run (missing, or YAML that does not read), or "".
                    "problem"     : self.runner.files.playbook_problem(
                                        organization.slug, project, template.repository,
                                        template.playbook),
                    "inventory"   : template.inventory, "credentials": list(template.credentials),
                    "inventories" : list(template.inventories),
                    "ask"         : list(template.ask),
                    "require_limit": template.require_limit,
                    "defaults"    : launch_values(template, None),
                    "survey"      : [question_view(question) for question in template.survey],
                    "presets"     : [{"slug": preset.slug, "label": preset.label,
                                      "answers": preset.answers, "values": preset.values}
                                     for preset in template.presets.values()],
                    "can_launch"  : allows(organization, person, "template.launch", thing),
                    "can_edit"    : self.orgs.is_admin(person) or allows(
                                        organization, person, "config.edit", thing),
                    "forks"       : template.forks, "become": template.become,
                    "time_limit"  : template.time_limit,
                    "strategy"    : template.strategy,
                    # Which of forks, check, diff, verbosity, become, strategy and time limit
                    # its file sets, and which come from the server's template defaults.
                    "own"         : sorted(template.own),
                    "from_server" : sorted(template.from_server),
                    "webhook"     : template.webhook,
                    "notify"      : template.notify,
                    "ansible_cfg" : self._cached_config(configs, organization.slug, project,
                                                        template.repository),
                    "allow_vars"  : list(template.allow_vars),
                    # The environment its project runs in, to open or change from the page.
                    "environment" : {"slug": project.environment, "name": getattr(
                        organization.environments.get(project.environment), "name", "Default")},
                })
        return Reply(listed)

    def check_answers(self, organization: Organization, project: Project, template: Template,
                 given: Any) -> tuple[dict[str, Any], dict[str, Any]] | str:
        """Survey answers split into those kept with the run and passwords, or why refused.

        Options worked out at launch are worked out again now, so an answer must be one the
        list offers at this moment.
        """
        given = {} if given is None else given
        if not isinstance(given, dict):
            return "Survey answers should be a mapping."
        unknown = [name for name in given if template.question(name) is None]
        if unknown:
            return f"There is no survey question “{unknown[0]}”."
        answers = with_defaults(template.survey, given)
        wrong   = answers_problem(template.survey, answers)
        if wrong:
            return wrong
        for question in template.survey:
            if question.source is None or question.name not in answers:
                continue
            if self.options is None:
                return "Options cannot be worked out on this server."
            worked = self.options.options(organization.slug, project, template, question,
                                          answers, fresh=True)
            if worked.error:
                return f"{question.label}: {worked.error}"
            chosen = answers[question.name]
            for item in chosen if isinstance(chosen, list) else [chosen]:
                if item not in worked.options:
                    return f"{question.label}: “{item}” is not one of the options now."
        kept    = {name: value for name, value in answers.items()
                   if (found := template.question(name)) is not None and found.type != "password"}
        secrets = {name: value for name, value in answers.items() if name not in kept}
        return kept, secrets

    def _opened(self, person: Identity | None,
                found: tuple[Organization, Project, Template]) -> Template:
        """The template as this person may launch it. Someone who may edit it could open
        variables to launch in its file anyway, so they may give extra variables at launch even
        where it does not; Ansible's own connection variables are still refused
        (Runner.launch)."""
        organization, project, template = found
        if "vars" not in template.ask and (self.orgs.is_admin(person) or self.orgs.allows(
                organization, person, "config.edit", thing_of(project, template))):
            return replace(template, ask=(*template.ask, "vars"))
        return template

    def _launch_of(self, person: Identity | None, found: tuple[Organization, Project, Template],
                   body: dict[str, Any], with_answers: bool = True,
                   only_hosts: str = "") -> Launch | Reply:
        organization, project, template = found
        values = launch_values(self._opened(person, found), body.get("values"))
        if isinstance(values, str):
            return problem(values, HTTPStatus.UNPROCESSABLE_ENTITY)
        preset = body.get("preset") or ""
        if preset and preset not in template.presets:
            return problem("There is no such preset.", HTTPStatus.UNPROCESSABLE_ENTITY)
        answers: dict[str, Any] = {}
        secrets: dict[str, Any] = {}
        if with_answers:
            split = self.check_answers(organization, project, template, body.get("answers"))
            if isinstance(split, str):
                return problem(split, HTTPStatus.UNPROCESSABLE_ENTITY)
            answers, secrets = split
        filled = fill_values(values, template, project, answers if with_answers else
                             _plain_answers(template, body.get("answers")), who(person))
        if isinstance(filled, str):
            return problem(filled, HTTPStatus.UNPROCESSABLE_ENTITY)
        values = filled
        if only_hosts:
            # Hosts an earlier run of this template reached, so only ever fewer than it had.
            values = {**values, "limit": only_hosts}
        # Inventories and credentials chosen at launch: each must be the organization's, and
        # one the person launching may use, as for the template's own (reach.py).
        unusable = self._chosen_problem(organization, person, template, values)
        if unusable:
            return problem(unusable, HTTPStatus.UNPROCESSABLE_ENTITY)
        template = chosen_template(template, values)
        if not template.inventory and not template.inventories:
            return problem("Choose at least one inventory to run on.",
                           HTTPStatus.UNPROCESSABLE_ENTITY)
        launch = Launch(organization.slug, project, template, who(person), values["limit"],
                        tuple(values["tags"]), tuple(values["skip_tags"]), values["check"],
                        values["diff"], values["verbosity"], values["vars"], answers, secrets,
                        preset)
        # What the person typed (not the template's own defaults), checked against the secrets
        # its run would mask, so the mask cannot be used to guess them.
        given = {"values": body.get("values"),
                 "answers": answers if with_answers else _plain_answers(template,
                                                                        body.get("answers"))}
        refused = self.probe_check(organization.slug, person, given,
                                   lambda: self.runner.launch_secrets(launch),
                                   f"template:{project.name}/{template.name}")
        return refused if refused is not None else launch

    def _chosen_problem(self, organization: Organization, person: Identity | None,
                        template: Template, values: dict[str, Any]) -> str:
        """Why the inventories or credentials chosen at launch cannot be used, or ""."""
        for name in values.get("inventories", ()):
            if name in template.inventories:
                continue
            found = organization.inventories.get(name)
            if found is None:
                return f"There is no inventory “{name}”."
            if not self.orgs.allows(organization, person, "inventory.use",
                                    Thing("inventory", found.name)):
                return f"You may not use the inventory {found.name}."
        for name in values.get("credentials", ()):
            if name in template.credentials:
                continue
            if name not in organization.credentials:
                return f"There is no credential “{name}”."
            if not self.orgs.allows(organization, person, "credential.use",
                                    Thing("credential", name)):
                return f"You may not use the credential {name}."
        return ""

    def probe_check(self, organization: str, person: Identity | None, given: Any,
                    secrets: Any, where: str) -> Reply | None:
        """A refusal when the person is paused, or when what they typed matches a secret
        (which is noted as a possible probe); None otherwise."""
        if self.guard is None or person is None:
            return None
        name = who(person)
        if self.guard.is_paused(organization, name):
            return problem(PAUSED, HTTPStatus.FORBIDDEN)
        if not self.guard.spend(organization, name, given):
            return problem(TOO_MANY, HTTPStatus.TOO_MANY_REQUESTS)
        if matches_secret(given, secrets()):
            self.guard.record(organization, name, where)
            return problem(REFUSED, HTTPStatus.UNPROCESSABLE_ENTITY)
        return None

    def fill_preview(self, person: Identity | None, _age: float | None,
                     body: dict[str, Any]) -> Reply:
        """What a text with {{ }} becomes, with what {{ }} can read there: for a template's
        launch values (its survey, given answers or each question's default) or, with no
        template, the time and who is asking."""
        organization = self.organization_for(person, body.get("org"))
        text = body.get("text")
        if organization is None or not isinstance(text, str) or len(text) > 20000:
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        template_name, project_name, answers = "", "", {}
        if body.get("template"):
            found = self._template(person, body, "template.view")
            if isinstance(found, Reply):
                return found
            _, project, template = found
            template_name, project_name = template.name, project.name
            given = _plain_answers(template, body.get("answers"))
            answers = {question.name: given.get(question.name, question.default
                                                if question.default is not None
                                                else f"[{question.label}]")
                       for question in template.survey if question.type != "password"}
        context = launch_context(template_name, project_name, answers, who(person))
        try:
            return Reply({"text": render(text, context), "error": "", "names": names_of(context)})
        except ConditionFailed as unreadable:
            return Reply({"text": "", "error": str(unreadable), "names": names_of(context)})

    def preview(self, person: Identity | None, _age: float | None, body: dict[str, Any]) -> Reply:
        """Which hosts a launch would run on, and the playbook's tags."""
        found = self._template(person, body, "template.view")
        if isinstance(found, Reply):
            return found
        # Values other than the template's own are a launch being prepared, and each is checked
        # against the run's secrets: that needs the right to launch it.
        if body.get("values") and launch_values(found[2], body.get("values")) \
                != launch_values(found[2], None):
            found = self._template(person, body, "template.launch")
            if isinstance(found, Reply):
                return found
        launch = self._launch_of(person, found, body, with_answers=False)
        return launch if isinstance(launch, Reply) else Reply(self.runner.preview(launch))

    def check_variables(self, person: Identity | None, _age: float | None,
                        body: dict[str, Any]) -> Reply:
        """Whether the Variables typed on the Launch page would be taken, checked as a launch
        checks them, so the box can say what is wrong while they are typed: the problem and
        its line (null when it has none), or an empty problem."""
        found = self._template(person, body, "template.launch")
        if isinstance(found, Reply):
            return found
        text = body.get("text")
        if not isinstance(text, str):
            return problem("text should be the variables typed.", HTTPStatus.UNPROCESSABLE_ENTITY)
        if len(text.encode("utf-8")) > MAX_VARIABLES_BYTES:
            return Reply({"problem": "Variables are larger than 32 KiB.", "line": None})
        try:
            located = read_yaml(text)
        except YamlProblem as unreadable:
            return placed(unreadable.message, unreadable.line)
        opened = self._opened(person, found)
        values = launch_values(opened, {"vars": text})
        if isinstance(values, str):
            # A name that is not a plain variable name is the usual cause: point at its line.
            names = located.value if isinstance(located.value, dict) else {}
            bad   = next((name for name in names if VARIABLE.check(name, ())), None)
            return placed(values, located.line_of((bad,)) if bad is not None else None)
        refused = refused_variables(located.value, opened.allow_vars)
        if refused:
            return placed(f"These change how Ansible connects and cannot be set at launch: "
                          f"{', '.join(refused)}.", located.line_of((refused[0],)))
        return Reply({"problem": "", "line": None})

    def survey_options(self, person: Identity | None, _age: float | None,
                       body: dict[str, Any]) -> Reply:
        """One question's options, worked out now from the earlier answers."""
        found = self._template(person, body, "template.launch")
        if isinstance(found, Reply):
            return found
        organization, project, template = found
        question = template.question(body.get("question", ""))
        answers  = body.get("answers") or {}
        if question is None or not isinstance(answers, dict):
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        if self.options is None:
            return Reply({"options": [], "error": "Options cannot be worked out on this server."})
        # Only answers the question refers to reach the source, and only as plain text.
        used = {name: answers.get(name) for name in references_in(question)
                if isinstance(answers.get(name), (str, list))}
        # Retry asks again rather than taking the cached answer.
        return Reply(self.options.options(organization.slug, project, template, question,
                                          used, fresh=body.get("fresh") is True).view())

    def launch(self, person: Identity | None, _age: float | None, body: dict[str, Any],
               only_hosts: str = "") -> Reply:
        """Start a run of a template. ``only_hosts`` (never from a request's body) narrows the
        run to those hosts, as relaunching an earlier run's failed hosts does."""
        found = self._template(person, body, "template.launch")
        if isinstance(found, Reply):
            return found
        launch = self._launch_of(person, found, body, only_hosts=only_hosts)
        if isinstance(launch, Reply):
            return launch
        try:
            run_id = self.runner.launch(launch)
        except LaunchRefused as refused:
            return problem(str(refused), HTTPStatus.UNPROCESSABLE_ENTITY)
        organization, project, template = found
        self.orgs.activity.record(organization.slug, who(person), "template.launch",
                                  thing=f"template:{project.name}/{template.name}",
                                  detail=f"run {run_id}")
        return Reply({"run": run_id}, HTTPStatus.ACCEPTED)

    def _run_template(self, person: Identity | None, body: dict[str, Any], action: str,
                      ) -> tuple[Organization, Project, Template, Any] | Reply:
        organization = self.organization_for(person, body.get("org"))
        run_id       = body.get("run")
        record = (self.runner.record(organization.slug, run_id)
                  if organization and isinstance(run_id, str) and RUN_ID.match(run_id) else None)
        if organization is None or record is None:
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        found = self._template(person, {"org": organization.slug, "project": record.project,
                                        "template": record.template}, action)
        return found if isinstance(found, Reply) else (*found, record)

    def cancel(self, person: Identity | None, _age: float | None, body: dict[str, Any]) -> Reply:
        """Stop a run Antsible started."""
        found = self._run_template(person, body, "run.cancel")
        if isinstance(found, Reply):
            return found
        organization, project, template, record = found
        if not self.runner.cancel(organization.slug, record.run_id, who(person)):
            return problem("This run has already ended.", HTTPStatus.CONFLICT)
        self.orgs.activity.record(organization.slug, who(person), "run.cancel",
                                  thing=f"template:{project.name}/{template.name}",
                                  detail=f"run {record.run_id}")
        return Reply({"cancelling": record.run_id})

    def again(self, person: Identity | None, age: float | None, body: dict[str, Any]) -> Reply:
        """Run a template again with exactly what was asked last time; with ``failed``, on only
        the hosts that failed or could not be reached in that run."""
        found = self._run_template(person, body, "template.launch")
        if isinstance(found, Reply):
            return found
        organization, project, template, record = found
        asked = record.asked
        if asked.get("secret_answers"):
            return problem("This run was given a password, which is never kept. Launch it from "
                           "the Launch page instead.", HTTPStatus.CONFLICT)
        hosts = ""
        if body.get("failed") is True:
            failed = failed_hosts(self.runner.run_dir / record.run_id)
            if not failed:
                return problem("No host failed in this run.", HTTPStatus.CONFLICT)
            hosts = ",".join(failed)
        chosen = {name: asked[name] for name in ("inventories", "credentials")
                  if name in template.ask and isinstance(asked.get(name), list)}
        return self.launch(person, age, {
            "org": organization.slug, "project": project.slug, "template": template.slug,
            "values": {"limit": asked["limit"], "tags": asked["tags"],
                       "skip_tags": asked["skip_tags"], "check": asked["check"],
                       "diff": asked["diff"], "verbosity": asked["verbosity"],
                       "vars": asked["variables"], **chosen},
            "answers": asked.get("answers", {}), "preset": asked.get("preset", "")},
            only_hosts=hosts)

    def queue_of(self, person: Identity | None, slug: str) -> Reply:
        """The organization's runs waiting to start that a person may see: each with its place
        in the whole line, and why it waits."""
        organization = self.organization_for(person, slug)
        if organization is None:
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        queue  = self.runner.queue
        admin  = self.orgs.is_admin(person) or self.orgs.allows(
            organization, person, "organization.admin", WHOLE_ORGANIZATION)
        listed = []
        for waiting in queue.waiting(organization.slug):
            record   = self.runner.record(organization.slug, waiting.run_id)
            project  = organization.projects.get(record.project) if record else None
            template = project.templates.get(record.template) if project and record else None
            if record is None or project is None or template is None or not self.orgs.allows(
                    organization, person, "template.view", thing_of(project, template)):
                continue
            listed.append({"run": waiting.run_id, "place": waiting.place,
                           "template": template.name, "project": project.name,
                           "template_slug": template.slug, "project_slug": project.slug,
                           "who": record.who, "queued_at": record.queued_at,
                           "can_cancel": self.orgs.allows(organization, person, "run.cancel",
                                                          thing_of(project, template)),
                           "can_move": admin and waiting.place > 1})
        return Reply({"waiting": listed, "running": queue.running(), "slots": queue.slots})

    def run_next(self, person: Identity | None, _age: float | None, body: dict[str, Any]) -> Reply:
        """Move a waiting run forward: server administrators to the front of the line, an
        organization's administrators ahead of that organization's other waiting runs."""
        organization = self.organization_for(person, body.get("org"))
        run_id = body.get("run")
        if organization is None or not isinstance(run_id, str):
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        server_admin = self.orgs.is_admin(person)
        if not server_admin and not self.orgs.allows(organization, person, "organization.admin",
                                                     WHOLE_ORGANIZATION):
            self.orgs.activity.record(organization.slug, who(person), "refused",
                                      thing=f"run:{run_id}")
            return problem(NOT_FOUND, HTTPStatus.NOT_FOUND)
        if not any(item.run_id == run_id for item in self.runner.queue.waiting(organization.slug)):
            return problem("That run is not waiting.", HTTPStatus.CONFLICT)
        self.runner.queue.move_first(run_id, None if server_admin else organization.slug)
        self.orgs.activity.record(organization.slug, who(person), "run.moved",
                                  thing=f"run:{run_id}", detail="moved forward in the queue")
        return Reply({"moved": run_id})

    def cancellable(self, person: Identity | None, slug: str, run_ids: list[str]) -> set[str]:
        """Which of these running runs the person may cancel. Asking refuses nothing, so no
        refusal is recorded."""
        mine         = self.orgs.organizations_for(person)
        organization = self.organization_for(person, slug or (mine[0].slug if mine else ""))
        if organization is None:
            return set()
        allowed = set()
        slug    = organization.slug
        for run_id in run_ids:
            record   = self.runner.record(slug, run_id) if RUN_ID.match(run_id) else None
            project  = organization.projects.get(record.project) if record else None
            template = project.templates.get(record.template) if project and record else None
            if (project is not None and template is not None
                    and self.orgs.allows(organization, person, "run.cancel",
                                         thing_of(project, template))):
                allowed.add(run_id)
        return allowed

    def launchable(self, person: Identity | None, slug: str,
                   pairs: list[tuple[str, str]]) -> set[tuple[str, str]]:
        """Which of these (project, template) the person may launch, for the runs list's
        Relaunch buttons. Asking refuses nothing, so no refusal is recorded."""
        mine         = self.orgs.organizations_for(person)
        organization = self.organization_for(person, slug or (mine[0].slug if mine else ""))
        if organization is None:
            return set()
        allowed = set()
        for project_slug, template_slug in set(pairs):
            project  = organization.projects.get(project_slug)
            template = project.templates.get(template_slug) if project else None
            if (project is not None and template is not None
                    and self.orgs.allows(organization, person, "template.launch",
                                         thing_of(project, template))):
                allowed.add((project_slug, template_slug))
        return allowed

    def launch_of_run(self, person: Identity | None, slug: str, run_id: str) -> Reply:
        """What was asked of a run Antsible started, and whether the person may cancel or
        rerun it."""
        found = self._run_template(person, {"org": slug, "run": run_id}, "template.view")
        if isinstance(found, Reply):
            return found
        organization, project, template, record = found
        thing = thing_of(project, template)
        return Reply({
            "template"  : template.name, "project": project.name, "who": record.who,
            "template_slug": template.slug, "project_slug": project.slug,
            "workflow_run": record.extra.get("workflow_run", ""),
            "step"      : record.extra.get("step", ""),
            "asked"     : record.asked, "state": record.state, "message": record.message,
            # Before its run folder exists: reading its inventories first, or starting.
            "phase"     : self.runner.phase(record.run_id),
            "cancelled_by": record.cancelled_by,
            "labels"    : {question.name: question.label for question in template.survey},
            "preset_label": (template.presets[record.asked["preset"]].label
                             if record.asked.get("preset") in template.presets else None),
            "can_cancel": self.orgs.allows(organization, person, "run.cancel", thing),
            "can_again" : self.orgs.allows(organization, person, "template.launch", thing),
        })
