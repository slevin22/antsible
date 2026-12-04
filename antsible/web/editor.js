// Editing a config file in the GUI. The text is checked on the server as it is typed, with every
// problem it would cause listed (and, for a workflow, its graph drawn beside it). Saving first
// shows what changes, line by line, and asks to go ahead.

// =============================================================================
// Imports
// =============================================================================

import { reviewFiles } from "./filereview.js";
import { backBar, input, labelled } from "./forms.js";
import { confirmAction }    from "./confirm.js";
import { exampleKindOf, fillExample, nameIn, readExample, slugOf } from "./examples.js";
import { withGuides, yamlParts } from "./configview.js";
import { element, setText, sayProblem } from "./dom.js";
import { diffFold, opensDiff, summaryList } from "./changesummary.js";
import { drawGraph }        from "./graph.js";
import { send }             from "./session.js";
import { statusShape }      from "./shapes.js";
import { plural }           from "./format.js";


// =============================================================================
// Constants
// =============================================================================

const CHECK_DELAY_MS = 700;
const MAX_DIFF_LINES = 4000;


// =============================================================================
// Helpers
// =============================================================================

// Lines removed and added, by the longest common run of lines. Unchanged lines far from a change
// are folded away.
export function lineDiff(before, after) {
  const a = before.split("\n");
  const b = after.split("\n");
  if (a.length * b.length > MAX_DIFF_LINES * MAX_DIFF_LINES) return [{ kind: "note", text: "Too long to compare line by line." }];
  const common = Array.from({ length: a.length + 1 }, () => new Uint32Array(b.length + 1));
  for (let i = a.length - 1; i >= 0; i -= 1) {
    for (let j = b.length - 1; j >= 0; j -= 1) {
      common[i][j] = a[i] === b[j] ? common[i + 1][j + 1] + 1 : Math.max(common[i + 1][j], common[i][j + 1]);
    }
  }
  const lines = [];
  let i = 0, j = 0;
  while (i < a.length || j < b.length) {
    if (i < a.length && j < b.length && a[i] === b[j]) {
      lines.push({ kind: "same", text: a[i] });
      i += 1;
      j += 1;
    } else if (j < b.length && (i === a.length || common[i][j + 1] > common[i + 1][j])) {
      lines.push({ kind: "added", text: b[j] });
      j += 1;
    } else {
      lines.push({ kind: "removed", text: a[i] });
      i += 1;
    }
  }
  return lines.filter((line, index) => line.kind !== "same"
    || lines.slice(Math.max(0, index - 2), index + 3).some((near) => near.kind !== "same"));
}

// YAML text as coloured spans, line by line.
export function colourLines(text) {
  return text.split("\n").flatMap((line, index) => [
    ...(index ? ["\n"] : []),
    ...withGuides(yamlParts(line)).map((part) => element("span", `yaml-${part.kind}`, part.text)),
  ]);
}

// Problems listed under the editor; one in this file jumps to its line when chosen.
function problemList(problems, path, jump) {
  const list = element("div", "editor-problems");
  for (const found of problems) {
    const here = found.file === path;
    const row  = element(here ? "button" : "div", "code-problem");
    if (here) {
      row.type = "button";
      row.addEventListener("click", () => jump(found.line));
    }
    const where = here ? `Line ${found.line}` : `${found.file}, line ${found.line}`;
    row.append(statusShape("failed"), element("span", "", `${where}: ${found.message}`));
    list.append(row);
  }
  return list;
}


// =============================================================================
// Core logic
// =============================================================================

// Open an editor in ``container`` for ``file`` ({path, text, base}), starting from ``draft`` when
// given (a builder's output) or the file's own text. ``done(saved)`` is called when it closes.
// ``visual(workflow)``, when given, offers a way back to the builder with what the text says.
//
// With ``review`` (a form's Review the change), the change goes straight to the review: its
// summary, its lines, any problems, and Save. Back to the form puts the form back as it was
// left (or calls ``onBack``, for a form drawn elsewhere); Edit as text opens this editor with
// the same text. With ``direct`` as well (a form's Save), a change with no problem is saved at
// once, and the review is shown only to say what stands in the way.
//
// With ``endpoints`` ({check, save, extra}), the file is not a config file (a project's file an
// inventory reads, say): it is checked and saved through those addresses, sent ``extra`` beside
// the text, instead of api/config/check and api/config/save.
// With ``newFile`` ({place, name, pattern, explain, follow, problem}), the file is new and its
// name can be changed above the text: ``place(name)`` is its path, ``pattern`` what a name must
// match on saving (``explain`` says it in words), and with ``follow`` the name follows the text's name: line until it is typed
// itself. ``done(true, name)`` is then told the name it was saved under.
//
// Whenever Antsible has an example of the kind of file being edited, "Start from the example"
// puts it in place of the text (asking first if the text was changed), as one change Undo
// takes back.
// A form writes a file from its values, which hold no comments; the comment lines at the top of
// the file as it was (what it is for, say) are kept above what the form wrote. Text that starts
// with its own comment (an example, say) is left as it is.
export function keepHeading(original, written) {
  if (!original || /^\s*#/.test(written)) return written;
  const lines   = original.split("\n");
  const content = lines.findIndex((line) => line.trim() && !/^\s*#/.test(line));
  const heading = lines.slice(0, content === -1 ? lines.length : content);
  while (heading.length && !heading.at(-1).trim()) heading.pop();
  return heading.length ? `${heading.join("\n")}\n${written}` : written;
}

// ``within`` opens the file as part of a form that saves several files together (the Groups
// editor's rules): ``files()`` gives the form's other files ({path, text}), checked with this
// one; ``save(text)`` takes over saving; ``shapes(text)`` is what to hand ``visual`` when the
// text can go back to the form (null when not), with ``back`` the button's words; and
// ``text(text)`` hears every change.
export async function openEditor(container, organization, file, done, draft = null, visual = null,
                                 { review: reviewFirst = false, newFile = null, endpoints = null, onBack = null, direct = false,
                                   within = null } = {}) {
  if (draft !== null) draft = keepHeading(file.text, draft);
  if (reviewFirst && draft !== null) {
    const form = [...container.childNodes];
    return reviewFiles(container, organization, {
      wanted: [[file.path, draft]], focus: file.path, done, saveText: "Save", direct,
      back: onBack ?? (() => container.replaceChildren(...form)),
      edit: () => openEditor(container, organization, file, done, draft, visual),
    });
  }
  file          = { ...file };
  const opened  = draft ?? file.text;
  const code    = element("div", "editor-code");
  let editor    = null;
  const status  = element("p", "small muted editor-status", "Checking…");
  status.setAttribute("role", "status");
  const found   = element("div");
  const graph   = element("div", "wf-holder editor-graph");
  graph.hidden  = true;
  const review  = element("div", "editor-review");
  review.hidden = true;
  const save    = element("button", "button-primary", "Review the change");
  const cancel  = element("button", "button", "Cancel");
  const wrap    = element("button", "button", "Wrap lines");
  wrap.setAttribute("aria-pressed", "false");
  const vimKeys = element("button", "button", "Vim keys");
  vimKeys.title = "Edit with Vim's keys; :w saves, as Ctrl+S does";
  const back    = element("button", "button", within?.back ?? "Visual editor");
  back.hidden   = true;
  const kind    = exampleKindOf(file.path, opened);
  const example = element("button", "button", "Start from the example");
  example.hidden = !kind;
  const actions = element("div", "form-actions");
  actions.append(save, back, example, wrap, vimKeys, cancel);
  for (const button of actions.children) button.type = "button";
  const hint    = element("p", "small muted editor-hint");
  hint.hidden   = true;
  let parsed    = null;
  const body    = element("div", "editor-body");
  body.append(code, graph);
  // "Add a setting" and the reference, with a line on the setting under the cursor: only for
  // the kinds of file the config reference covers (reference.js).
  const tools   = element("div", "editor-tools");
  tools.hidden  = true;
  const keyLine = element("p", "small editor-key");
  keyLine.hidden = true;
  keyLine.setAttribute("aria-live", "polite");
  const naming  = newFile ? fileName() : null;
  container.replaceChildren(backBar(() => done(false)), ...(naming ? [naming.field] : []),
                            ...(newFile?.problem ? [element("p", "small failed", newFile.problem)] : []),
                            status, tools, keyLine, body, found, review, actions, hint);

  // A new file's name, above the text, with the path it is saved as.
  function fileName() {
    let named = false;
    const box = input(newFile.name, "file name", { label: "File name" });
    const field = labelled("File name", box, "", { required: true });
    const where = field.querySelector(".help");
    const rename = (name) => {
      newFile.name = name;
      file.path = newFile.place(name || "…");
      setText(where, `Saved as ${file.path}`);
    };
    rename(newFile.name);
    box.addEventListener("input", () => {
      named = true;
      rename(box.value.trim());
      checkSoon();
    });
    // While the name was not typed, it follows the name: line.
    const follow = (text) => {
      const fresh = slugOf(nameIn(text));
      if (!newFile.follow || named || !fresh || fresh === newFile.name) return;
      box.value = fresh;
      rename(fresh);
    };
    return { field, follow };
  }
  // The editor (CodeMirror, about 170 KB) loads the first time one is opened, not with every
  // page that might open one.
  const [{ createCodeEditor }, { attachReference }] = await Promise.all([import("./codeeditor.js"), import("./reference.js")]);
  let reference = null;
  editor = createCodeEditor(code, opened, {
    label: `Text of ${file.path}`,
    onChange: () => {
      naming?.follow(editor.text());
      within?.text?.(editor.text());
      checkSoon();
    },
    onSave: () => save.click(),
    onCursor: () => reference?.cursor(),
    onType: () => reference?.typed(),
    onKey: (name) => reference?.key(name) ?? false,
    onHover: (place) => reference?.hover(place),
    onBlur: () => reference?.blur(),
  });
  editor.focus();
  attachReference({ editor, path: file.path, text: opened, tools, keyLine, body })
    .then((hooks) => { reference = hooks; }).catch(() => {});
  wrap.setAttribute("aria-pressed", String(editor.wrapped()));
  wrap.addEventListener("click", () => {
    editor.setWrap(!editor.wrapped());
    wrap.setAttribute("aria-pressed", String(editor.wrapped()));
  });
  vimKeys.setAttribute("aria-pressed", String(editor.vim()));
  vimKeys.addEventListener("click", () => {
    editor.setVim(!editor.vim());
    vimKeys.setAttribute("aria-pressed", String(editor.vim()));
  });

  let timer   = null;
  let asked   = 0;
  let clean   = false;
  let summary = [];

  async function check() {
    const mine  = ++asked;
    const others = within?.files?.() ?? [];
    const reply = others.length
      ? await send("api/config/check-many", { org: organization, files: [{ path: file.path, text: editor.text() }, ...others], focus: file.path })
      : await send(endpoints?.check ?? "api/config/check", { org: organization, path: file.path, text: editor.text(), ...endpoints?.extra });
    if (mine !== asked) return;
    if (!reply.ok) {
      clean = false;
      setText(status, reply.status === 404 ? "You may not change this file." : reply.body.error ?? "This file cannot be checked.");
      status.className = "small failed editor-status";
      return;
    }
    const problems = reply.body.problems;
    summary = reply.body.summary ?? [];
    clean = !problems.length;
    setText(status, clean ? "No problems. Antsible would load this." : `${plural(problems.length, "problem")}; it would not be saved.`);
    status.className = `small ${clean ? "muted" : "failed"} editor-status`;
    found.replaceChildren(problemList(problems, file.path, (line) => editor.jumpTo(line)));
    editor.showProblems(problems.filter((item) => item.file === file.path));
    const workflow = reply.body.workflow;
    graph.hidden = !workflow;
    if (workflow) drawGraph(graph, workflow.steps);
    parsed       = within?.shapes ? within.shapes(editor.text()) : workflow;
    back.hidden  = !visual || !parsed || !clean;
    save.disabled = !clean;
  }

  function checkSoon() {
    review.hidden = true;
    save.textContent = "Review the change";
    clearTimeout(timer);
    timer = setTimeout(() => check().catch(() => {}), CHECK_DELAY_MS);
  }

  cancel.addEventListener("click", () => done(false));
  example.addEventListener("click", async () => {
    const current = editor.text();
    if (current !== file.text && current !== opened && !await confirmAction("Replace the text with the example?",
      "What the editor holds now is replaced by Antsible's example of this kind of file. Undo (Ctrl+Z) brings it back.",
      "Replace it", "Keep it", false)) return;
    let text;
    try {
      text = await readExample(kind);
    } catch (error) {
      hint.hidden = false;
      setText(hint, error.message);
      return;
    }
    // An existing file keeps its own name.
    const name = nameIn(current);
    editor.replace(fillExample(text, name ? { name } : {}));
    hint.hidden = false;
    setText(hint, "The example is in the editor, with a word on each setting. Undo (Ctrl+Z) brings back what was there.");
  });
  back.addEventListener("click", () => visual(parsed, editor.text()));

  save.addEventListener("click", async () => {
    if (within?.save) {
      within.save(editor.text());
      return;
    }
    if (newFile && !newFile.pattern.test(newFile.name)) {
      setText(status, `Give the file a name of ${newFile.explain ?? "lowercase letters, digits, dashes and underscores"}.`);
      status.className = "small failed editor-status";
      return;
    }
    if (review.hidden) {
      const lines = lineDiff(file.text, editor.text());
      const changed = lines.filter((line) => line.kind !== "same").length;
      const rows = lines.map((line) => {
        const row = element("div", `diff-line ${line.kind}`, { added: "+ ", removed: "- ", same: "  ", note: "" }[line.kind]);
        row.append(...(line.kind === "note" ? [line.text] : colourLines(line.text)));
        return row;
      });
      // What it does in words first; the lines themselves folded, unless chosen open.
      const words = summaryList(summary);
      review.replaceChildren(element("p", "small", changed ? `${plural(changed, "line")} change${words ? ". It:" : ":"}` : "Nothing has changed."),
        ...(words ? [words, diffFold(rows, await opensDiff())] : rows));
      review.hidden = false;
      save.textContent = "Save";
      save.disabled = !changed || !clean;
      return;
    }
    save.disabled = true;
    const reply = await send(endpoints?.save ?? "api/config/save", { org: organization, path: file.path, text: editor.text(), base: file.base, ...endpoints?.extra });
    if (reply.ok) {
      if (newFile) done(true, newFile.name);
      else done(true);
      return;
    }
    save.disabled = false;
    sayProblem(status, reply.body, `The server said ${reply.status}.`);
    status.className = "small failed editor-status";
    if (reply.body.problems) found.replaceChildren(problemList(reply.body.problems, file.path));
  });

  check().catch(() => {});
}
