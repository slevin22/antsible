"""Templates' files: the spec, surveys and presets, and the rules an answer must follow.

A survey question's answer becomes a variable for the run. Everything that can be checked
without reaching out (types, limits, patterns, fixed options, required answers) is checked here,
both when the file loads (for defaults and presets) and when someone launches. Options worked out
at launch (from an inventory, Git or a file) are checked by the launch code, which has them.
"""

# =============================================================================
# Imports
# =============================================================================

import math
import re

from typing import Any

from antsible.config.kinds      import (ASKABLE, CONNECTION_VARIABLE, DESCRIPTION,
                                        CREDENTIAL_NAME, NAME, RELATIVE_PATH, REPOSITORY_NAME,
                                        NOTIFY, SERVER_PATH, STRATEGIES, TAG, VARIABLE,
                                        WEBHOOK)
from antsible.config.model      import Preset, Question
from antsible.config.schema     import (Choice, Flag, ListOf, MapOf, Number, OneOf, Plain,
                                        Problem, Record, Spec, Text, Whole)
from antsible.config.yaml_lines import Path


# =============================================================================
# Constants
# =============================================================================

TEXT_TYPES   = ("text", "long text", "password")
CHOICE_TYPES = ("choice", "multiple choice")
NUMBER_TYPES = ("whole number", "decimal")
LIST_TYPE    = "list"
BOOLEAN_TYPE = "yes or no"
TYPES        = (*TEXT_TYPES, LIST_TYPE, *CHOICE_TYPES, *NUMBER_TYPES, BOOLEAN_TYPE)

# A list answer is any number of one-line items, each following the question's pattern.
MAX_LIST_ITEMS  = 200
MAX_ITEM_LENGTH = 500

MAX_ANSWER_LENGTH = {"text": 1000, "long text": 20000, "password": 1000}
MIN_PASSWORD_LENGTH = 4
MAX_OPTION_LENGTH = 200
MAX_PATTERN       = 200
MAX_QUESTIONS     = 50

# ``{{ answers.name }}`` in an option source is filled with an earlier answer.
ANSWER_REFERENCE = re.compile(r"\{\{\s*answers\.([A-Za-z_][A-Za-z0-9_]*)\s*\}\}")

# Fields in an option source that may refer to earlier answers.
REFERRING_FIELDS = ("of", "matching", "url", "args")

SOURCE_KINDS = ("inventory", "git", "file", "url", "command")

DOTTED = Text(r"[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)*",
              "names separated by dots, such as sites.names")


# A web address for options, which may hold earlier answers. The host is written out: answers may
# fill in only the path and query, since a token credential may be sent to the address.
WEB_ADDRESS = (r"https?://[^\s{}/?#]+"
               r"(?:[/?#](?:[^\s{}]|\{\{ *answers\.[A-Za-z_][A-Za-z0-9_]* *\}\})*)?")

# Where a choice's options may come from, each with its own fields.
SOURCES = {
    "inventory": Record(
        fields   = {"inventory": Choice(("hosts", "groups")),
                    "of"       : Text(max_length=200),
                    "matching" : Text(max_length=200)},
        required = frozenset({"inventory"})),
    "git": Record(
        fields   = {"git"         : Choice(("branches", "tags")),
                    "repository"  : REPOSITORY_NAME,
                    "newest_first": Flag(),
                    "limit"       : Whole(1, 500)},
        required = frozenset({"git"})),
    "file": Record(
        fields   = {"file"      : Text(RELATIVE_PATH, "a file's path in the repository"),
                    "repository": REPOSITORY_NAME,
                    "key"       : Text(r"[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)*",
                                       "names separated by dots, such as sites.names")},
        required = frozenset({"file"})),
    # A list from a web address (JSON, or one option per line), through Antsible's checked
    # fetcher; ``token`` names one of the template's token credentials, sent as the bearer.
    "url": Record(
        fields   = {"url"  : Text(WEB_ADDRESS,
                                  "an https:// address; {{ answers.name }} may fill in its "
                                  "path and query, never its host", 500),
                    "key"  : DOTTED,
                    "token": Text(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,62}",
                                  "one of the template's token credentials")},
        required = frozenset({"url"})),
    # A list a script in the template's repository prints (JSON, or one option per line), run
    # in the project's environment with a time limit and none of the template's secrets.
    "command": Record(
        fields   = {"command"   : Text(RELATIVE_PATH, "a script's path in the repository"),
                    "args"      : ListOf(Text(r"[^\n]{0,200}", "one argument")),
                    "key"       : DOTTED},
        required = frozenset({"command"})),
}


# =============================================================================
# Types
# =============================================================================

class Options(Spec):
    """A fixed list of options, or a mapping naming where options come from."""

    def check(self, value: Any, path: Path) -> list[Problem]:
        if isinstance(value, list):
            return ListOf(Text(r"[^\n]+", "one line of text", MAX_OPTION_LENGTH),
                          allow_single=False).check(value, path)
        if isinstance(value, dict):
            kinds = [kind for kind in SOURCE_KINDS if kind in value]
            if len(kinds) == 1:
                return SOURCES[kinds[0]].check(value, path)
        return [Problem(path, f"This should be {self.describe()}.")]

    def describe(self) -> str:
        return "a list of options, or where they come from: inventory, git, file, url or command"


# =============================================================================
# Helpers
# =============================================================================

def _empty(value: Any) -> bool:
    return value is None or value == "" or value == []


def _within(question: Question, amount: float, unit: str) -> str | None:
    if question.minimum is not None and amount < question.minimum:
        return f"{question.label} needs at least {_number(question.minimum)}{unit}."
    if question.maximum is not None and amount > question.maximum:
        return f"{question.label} allows at most {_number(question.maximum)}{unit}."
    return None


def _number(value: float) -> str:
    return str(int(value)) if float(value).is_integer() else str(value)


def _text_problem(question: Question, value: Any) -> str | None:
    if not isinstance(value, str):
        return f"{question.label} should be text."
    if len(value) > MAX_ANSWER_LENGTH[question.type]:
        return f"{question.label} is longer than {MAX_ANSWER_LENGTH[question.type]} characters."
    if question.type != "long text" and "\n" in value:
        return f"{question.label} should be one line."
    if question.pattern and not re.fullmatch(question.pattern, value):
        return f"{question.label} is not in the expected form."
    if question.type == "password" and len(value.strip()) < MIN_PASSWORD_LENGTH:
        # The log hides a password only from this length, so a shorter one would show.
        return (f"{question.label} must be {MIN_PASSWORD_LENGTH} characters or more, so it can "
                f"be hidden in the run's log.")
    return _within(question, len(value), " characters")


def _choice_problem(question: Question, value: Any) -> str | None:
    several = question.type == "multiple choice"
    chosen  = value if several else [value]
    if not isinstance(chosen, list) or not all(isinstance(item, str) for item in chosen):
        return f"{question.label} should be {'a list of options' if several else 'one option'}."
    if len(set(chosen)) != len(chosen):
        return f"{question.label} names an option twice."
    if question.options is not None:
        wrong = [item for item in chosen if item not in question.options]
        if wrong:
            return f"{question.label}: “{wrong[0]}” is not one of the options."
    return _within(question, len(chosen), " choices") if several else None


def _list_problem(question: Question, value: Any) -> str | None:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        return f"{question.label} should be a list of text."
    if len(value) > MAX_LIST_ITEMS:
        return f"{question.label} has more than {MAX_LIST_ITEMS} items."
    for item in value:
        if not item.strip() or "\n" in item or len(item) > MAX_ITEM_LENGTH:
            return f"{question.label}: each item should be one line of up to {MAX_ITEM_LENGTH} " \
                   f"characters."
        if question.pattern and not re.fullmatch(question.pattern, item):
            return f"{question.label}: “{item}” is not in the expected form."
    return _within(question, len(value), " items")


def _number_problem(question: Question, value: Any) -> str | None:
    whole = question.type == "whole number"
    if isinstance(value, bool) or not isinstance(value, (int, float)) or (
            whole and not isinstance(value, int)) or not math.isfinite(value):
        return f"{question.label} should be {'a whole number' if whole else 'a number'}."
    return _within(question, value, "")


def _boolean_problem(question: Question, value: Any) -> str | None:
    # Only a real true or false: a "true" in text, or a 1, is more likely a mistake than a choice.
    if not isinstance(value, bool):
        return f"{question.label} should be yes or no (true or false)."
    return None


def answer_problem(question: Question, value: Any) -> str | None:
    """Why a given (non-empty) answer breaks the question's own rules, or ``None``."""
    if question.type in TEXT_TYPES:
        return _text_problem(question, value)
    if question.type in CHOICE_TYPES:
        return _choice_problem(question, value)
    if question.type == LIST_TYPE:
        return _list_problem(question, value)
    if question.type == BOOLEAN_TYPE:
        return _boolean_problem(question, value)
    return _number_problem(question, value)


def is_required(question: Question, answers: dict[str, Any]) -> bool:
    """Whether a question needs an answer, given the other answers."""
    if question.required:
        return True
    for name, wanted in question.required_when.items():
        given = answers.get(name)
        if given == wanted or (isinstance(given, list) and wanted in given):
            return True
    return False


def answers_problem(survey: tuple[Question, ...], answers: Any) -> str | None:
    """Why a full set of answers is refused, before options worked out at launch are checked."""
    if not isinstance(answers, dict):
        return "Survey answers should be a mapping."
    known = {question.name for question in survey}
    unknown = [name for name in answers if name not in known]
    if unknown:
        return f"There is no survey question “{unknown[0]}”."
    for question in survey:
        value = answers.get(question.name)
        if _empty(value):
            if is_required(question, answers):
                return f"{question.label} needs an answer."
            continue
        wrong = answer_problem(question, value)
        if wrong:
            return wrong
    return None


def with_defaults(survey: tuple[Question, ...], answers: dict[str, Any]) -> dict[str, Any]:
    """Answers with each unanswered question's default filled in, and empty answers left out.
    A yes or no question left unanswered with no default is no."""
    filled: dict[str, Any] = {}
    for question in survey:
        value = answers.get(question.name, question.default)
        if value is None and question.type == BOOLEAN_TYPE:
            value = False
        if not _empty(value):
            filled[question.name] = value
    return filled


def references_in(question: Question) -> list[str]:
    """The earlier answers a question's option source refers to."""
    if question.source is None:
        return []
    return [match for field in REFERRING_FIELDS
            for match in ANSWER_REFERENCE.findall(str(question.source.get(field, "")))]


def fill_references(text: str, answers: dict[str, Any], quote: Any = None) -> str:
    """Put earlier answers into ``{{ answers.name }}``. A list answer is joined with commas;
    ``quote`` (for a web address) escapes each answer first."""
    def answer(match: re.Match[str]) -> str:
        value = answers.get(match.group(1), "")
        text  = ",".join(map(str, value)) if isinstance(value, list) else str(value)
        return quote(text) if quote else text
    return ANSWER_REFERENCE.sub(answer, text)


# =============================================================================
# Checks on a whole template
# =============================================================================

def _question_problems(name: str, value: dict[str, Any], path: Path) -> list[Problem]:
    kind     = value["type"]
    problems = []
    if kind in CHOICE_TYPES and "options" not in value:
        problems.append(Problem((*path, "type"), "A choice needs “options”."))
    if kind not in CHOICE_TYPES and "options" in value:
        problems.append(Problem((*path, "options"), "Only a choice has options."))
    if "pattern" in value:
        if kind not in (*TEXT_TYPES, LIST_TYPE):
            problems.append(Problem((*path, "pattern"), "Only text and list answers have a "
                                                        "pattern."))
        else:
            try:
                re.compile(value["pattern"])
            except re.error as error:
                problems.append(Problem((*path, "pattern"), f"This pattern is not valid: {error}."))
    if kind == BOOLEAN_TYPE:
        problems += [Problem((*path, side), "A yes or no question has no limits.")
                     for side in ("min", "max") if side in value]
        problems += [Problem((*path, key), "A yes or no question always has an answer, so it "
                                           "cannot be required.")
                     for key in ("required", "required_when") if value.get(key)]
    if kind == "whole number":
        problems += [Problem((*path, side), "This should be a whole number.")
                     for side in ("min", "max")
                     if side in value and not isinstance(value[side], int)]
    if kind == "choice":
        problems += [Problem((*path, side), "A single choice has no limits.")
                     for side in ("min", "max") if side in value]
    if value.get("min", -math.inf) > value.get("max", math.inf):
        problems.append(Problem((*path, "min"), "“min” is larger than “max”."))
    if kind == "password" and "default" in value:
        problems.append(Problem((*path, "default"), "A password has no default, so none is ever "
                                                    "written in a file."))
    if CONNECTION_VARIABLE.match(name):
        problems.append(Problem(path, f"“{name}” changes how Ansible connects; a survey "
                                      f"cannot ask for it."))
    return problems


def _reference_problems(survey: tuple[Question, ...], path: Path) -> list[Problem]:
    problems: list[Problem] = []
    earlier: dict[str, Question] = {}
    names = {question.name for question in survey}
    for question in survey:
        place = (*path, question.name)
        for name in question.required_when:
            if name not in names or name == question.name:
                problems.append(Problem((*place, "required_when"),
                                        f"“{name}” is not another question in this survey."))
        for name in references_in(question):
            if name not in earlier:
                problems.append(Problem((*place, "options"),
                                        f"“{name}” must be a question asked before this one."))
            elif earlier[name].type == "password":
                problems.append(Problem((*place, "options"),
                                        "Options cannot be worked out from a password."))
        earlier[question.name] = question
        if question.default is not None:
            wrong = answer_problem(question, question.default)
            if wrong:
                problems.append(Problem((*place, "default"), wrong))
    return problems


def _preset_problems(slug: str, preset: dict[str, Any], survey: tuple[Question, ...],
                     ask: tuple[str, ...], path: Path) -> list[Problem]:
    place    = (*path, slug)
    problems = [Problem((*place, name), f"This template does not let “{name}” be changed, "
                                        f"so a preset cannot set it.")
                for name in preset if name in ASKABLE and name not in ask]
    by_name = {question.name: question for question in survey}
    for name, value in preset.get("answers", {}).items():
        question = by_name.get(name)
        if question is None:
            problems.append(Problem((*place, "answers", name),
                                    f"“{name}” is not a question in this survey."))
        elif question.type == "password":
            problems.append(Problem((*place, "answers", name),
                                    "A preset never holds a password."))
        elif not _empty(value):
            wrong = answer_problem(question, value)
            if wrong:
                problems.append(Problem((*place, "answers", name), wrong))
    return problems


def survey_fits(value: dict[str, Any], path: Path) -> list[Problem]:
    """Checks across a template: questions, their references, and presets against both."""
    raw = value.get("survey", {})
    if len(raw) > MAX_QUESTIONS:
        return [Problem((*path, "survey"), f"A survey has at most {MAX_QUESTIONS} questions.")]
    problems = [problem for name, question in raw.items()
                for problem in _question_problems(name, question, (*path, "survey", name))]
    if problems:
        return problems
    survey = questions_of(raw)
    problems += _reference_problems(survey, (*path, "survey"))
    ask = tuple(value.get("ask", ())) if isinstance(value.get("ask"), list) else (value.get("ask"),)
    for slug, preset in value.get("presets", {}).items():
        problems += _preset_problems(slug, preset, survey, ask, (*path, "presets"))
    return problems


# =============================================================================
# Building
# =============================================================================

def questions_of(raw: dict[str, Any]) -> tuple[Question, ...]:
    """The survey's questions, in the file's order."""
    questions = []
    for name, value in raw.items():
        options = value.get("options")
        questions.append(Question(
            name          = name,
            label         = value.get("label", name),
            help          = value.get("help", ""),
            type          = value["type"],
            default       = value.get("default"),
            required      = value.get("required", False),
            required_when = dict(value.get("required_when", {})),
            minimum       = value.get("min"),
            maximum       = value.get("max"),
            pattern       = value.get("pattern", ""),
            options       = tuple(options) if isinstance(options, list) else None,
            source        = dict(options) if isinstance(options, dict) else None,
        ))
    return tuple(questions)


def presets_of(raw: dict[str, Any]) -> dict[str, Preset]:
    """The template's presets, by name."""
    return {slug: Preset(slug, value["label"], dict(value.get("answers", {})),
                         {name: item for name, item in value.items() if name in ASKABLE})
            for slug, value in raw.items()}


# =============================================================================
# Specs
# =============================================================================

QUESTION = Record(
    fields   = {
        "label"        : Text(r"[^\n]+", "one line of text", 120),
        "help"         : DESCRIPTION,
        "type"         : Choice(TYPES),
        "default"      : Plain(),
        "required"     : Flag(),
        "required_when": MapOf(VARIABLE, Plain()),
        "min"          : Number(),
        "max"          : Number(),
        "pattern"      : Text(max_length=MAX_PATTERN),
        "options"      : Options(),
    },
    required = frozenset({"type"}),
)

# Never "@" (Ansible reads the patterns from that file on the server) or "-" (read as an option):
# neither starts a host pattern; "!", "&" and "~" are the operators.
LIMIT = Text(r"(?![@-])[^\s,][^,]*(?:,[^,]+)*",
             "hosts or groups, separated by commas, not starting with @ or -")

PRESET = Record(
    fields   = {
        "label"    : Text(r"[^\n]+", "one line of text", 120),
        "answers"  : MapOf(VARIABLE, Plain()),
        "limit"    : Text(r"[^\n]*", "hosts or groups, separated by commas", 500),
        "tags"     : ListOf(TAG, allow_single=False),
        "skip_tags": ListOf(TAG, allow_single=False),
        "check"    : Flag(),
        "diff"     : Flag(),
        "verbosity": Whole(0, 4),
        "vars"     : MapOf(VARIABLE, Plain()),
    },
    required = frozenset({"label"}),
)
# A template's preset may also choose its inventories and credentials, when the template lets
# them be chosen at launch; a workflow's steps use their templates' own.
TEMPLATE_PRESET = Record(
    fields   = {**PRESET.fields,
                "inventories": ListOf(Text(r"[a-z0-9][a-z0-9_-]{0,62}",
                                           "an inventory's folder name")),
                "credentials": ListOf(CREDENTIAL_NAME)},
    required = PRESET.required,
)

def limit_can_be_given(value: dict[str, Any], path: Path) -> list[Problem]:
    """A template that needs a limit must have one to run with: its own, or one asked at launch."""
    if value.get("require_limit") is True and not value.get("limit") \
            and "limit" not in (value.get("ask") or []):
        return [Problem((*path, "require_limit"), "A template that needs a limit gives one "
                        "(limit:) or asks for it at launch (ask: [limit]), or nothing can run.")]
    return []


TEMPLATE_FILE = Record(
    fields   = {
        "name"       : NAME,
        "description": DESCRIPTION,
        "playbook"   : Text(rf"{RELATIVE_PATH}\.ya?ml", "a playbook's path in its repository"),
        "repository" : REPOSITORY_NAME,
        "inventories": ListOf(Text(r"[a-z0-9][a-z0-9_-]{0,62}", "an inventory's folder name")),
        "inventory"  : Text(rf"{RELATIVE_PATH}|{SERVER_PATH}",
                            "an inventory's path in the repository, or a path on the server"),
        "limit"      : LIMIT,
        # Every run needs a limit; a launch with none is refused.
        "require_limit": Flag(),
        "tags"       : ListOf(TAG),
        "skip_tags"  : ListOf(TAG),
        "check"      : Flag(),
        "diff"       : Flag(),
        "verbosity"  : Whole(0, 4),
        "forks"      : Whole(1, 500),
        # How its plays go through their hosts, for plays that name no strategy of their own.
        "strategy"   : Choice(STRATEGIES),
        # Minutes a run may take before it is stopped, and its credentials with it; none for no
        # limit even when the server sets a default one.
        "time_limit" : OneOf((Whole(1, 10080), Choice(("none",))),
                             "a number of minutes from 1 to 10080, or none"),
        # Who hears how its runs went, and when.
        "notify"     : NOTIFY,
        "webhook"    : WEBHOOK,
        "become"     : Flag(),
        "credentials": ListOf(CREDENTIAL_NAME),
        "vars"       : MapOf(VARIABLE, Plain()),
        "ask"        : ListOf(Choice(ASKABLE)),
        "allow_vars" : ListOf(VARIABLE),
        "group"      : Text(r"[^/\n]{1,60}(?:/[^/\n]{1,60}){0,5}",
                            "group names separated by “/”, such as Deploys / Web"),
        "survey"     : MapOf(VARIABLE, QUESTION),
        "presets"    : MapOf(Text(r"[a-z0-9][a-z0-9_-]{0,62}", "a preset name: lowercase letters, "
                                  "digits, dashes and underscores"), TEMPLATE_PRESET),
    },
    required = frozenset({"name", "playbook"}),
    checks   = (limit_can_be_given,),
)
# Checks across the whole template (survey_fits) run once its pieces are gathered; see folders.py.
