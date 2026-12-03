// A YAML code editor built on CodeMirror (vendored in vendor/codemirror.js): line numbers,
// folding, auto-indent, comment toggling (Ctrl+/), search (Ctrl+F), bracket matching, multiple
// cursors, undo history, indent guides, {{ templating }} picked out, problems marked on their
// lines, and Ctrl+S to save. Colours come from the page's own scheme.

// =============================================================================
// Imports
// =============================================================================

import {
  Compartment, Decoration, EditorState, StateEffect, EditorView, HighlightStyle, MatchDecorator, ViewPlugin,
  bracketMatching, crosshairCursor, defaultKeymap, drawSelection, dropCursor, foldGutter,
  foldKeymap, highlightActiveLine, highlightActiveLineGutter, highlightSelectionMatches,
  highlightSpecialChars, history, historyKeymap, indentOnInput, indentUnit, indentWithTab, keymap,
  lineNumbers, lintGutter, rectangularSelection, searchKeymap, setDiagnostics, syntaxHighlighting,
  tags, vim, Vim, yaml,
} from "./vendor/codemirror.js";
import { send } from "./session.js";


// =============================================================================
// Constants
// =============================================================================

const INDENT       = "  ";
const WRAP_STORAGE = "antsible-editor-wrap";
const VIM_STORAGE  = "antsible-editor-vim";

// Vim's :w saves, as Ctrl+S does. Each editor's save is found by its view.
const SAVES = new WeakMap();
let vimReady = false;

function readFlag(key) {
  try {
    return localStorage.getItem(key) === "true";
  } catch {
    return false;
  }
}

function keepFlag(key, on) {
  try {
    localStorage.setItem(key, String(on));
  } catch {
    // Not kept, then.
  }
}

function vimKeys() {
  if (!vimReady) {
    vimReady = true;
    Vim.defineEx("write", "w", (cm) => SAVES.get(cm.cm6)?.());
  }
  return vim({ status: true });
}

// The same colours as the Config viewer's YAML.
const COLOURS = HighlightStyle.define([
  { tag: [tags.propertyName, tags.definition(tags.propertyName)], color: "var(--live)" },
  { tag: [tags.string, tags.special(tags.string)], color: "var(--brand)" },
  { tag: [tags.number, tags.bool, tags.null, tags.atom, tags.keyword], color: "var(--ignored)" },
  { tag: [tags.comment, tags.lineComment], color: "var(--muted)", fontStyle: "italic" },
  { tag: [tags.punctuation, tags.separator, tags.brace, tags.squareBracket, tags.meta], color: "var(--muted)" },
]);

const THEME = EditorView.theme({
  "&"                       : { height: "100%", backgroundColor: "var(--panel)", color: "var(--text)",
                                fontSize: "0.8125rem" },
  ".cm-scroller"            : { fontFamily: "var(--mono)", lineHeight: "1.6" },
  ".cm-content"             : { caretColor: "var(--text)", padding: "8px 0" },
  ".cm-gutters"             : { backgroundColor: "var(--panel)", color: "var(--muted)", border: "none",
                                borderRight: "1px solid var(--line)" },
  ".cm-activeLine"          : { backgroundColor: "color-mix(in oklab, var(--text) 5%, transparent)" },
  ".cm-activeLineGutter"    : { backgroundColor: "color-mix(in oklab, var(--text) 8%, transparent)",
                                color: "var(--text)" },
  ".cm-selectionBackground, &.cm-focused .cm-selectionBackground, ::selection":
                              { backgroundColor: "color-mix(in oklab, var(--live) 28%, transparent) !important" },
  ".cm-cursor"              : { borderLeftColor: "var(--text)" },
  ".cm-matchingBracket"     : { outline: "1px solid var(--muted)", backgroundColor: "transparent" },
  ".cm-searchMatch"         : { backgroundColor: "color-mix(in oklab, var(--brand) 25%, transparent)" },
  ".cm-panels"              : { backgroundColor: "var(--raised)", color: "var(--text)" },
  ".cm-panels input, .cm-panels button": { font: "inherit" },
  ".cm-lintRange-error"     : { backgroundImage: "none", textDecoration: "underline wavy var(--failed)" },
  ".cm-tooltip"             : { backgroundColor: "var(--raised)", border: "1px solid var(--edge)" },
  ".cm-template"            : { color: "var(--changed, var(--live))", fontWeight: "600" },
  ".cm-guide"               : { backgroundImage: "linear-gradient(var(--edge) 50%, transparent 0)",
                                backgroundSize: "1px 4px", backgroundRepeat: "repeat-y" },
});

const TEMPLATE = Decoration.mark({ class: "cm-template" });
const GUIDE    = Decoration.mark({ class: "cm-guide" });

// {{ templating }} anywhere, picked out the same in every kind of value.
const templates = ViewPlugin.fromClass(class {
  constructor(view) {
    this.finder = new MatchDecorator({ regexp: /\{\{.*?\}\}/g, decoration: TEMPLATE });
    this.decorations = this.finder.createDeco(view);
  }
  update(update) {
    this.decorations = this.finder.updateDeco(update, this.decorations);
  }
}, { decorations: (plugin) => plugin.decorations });

// A faint dotted line at each indent step of a line's leading spaces.
const guides = ViewPlugin.fromClass(class {
  constructor(view) {
    this.finder = new MatchDecorator({
      regexp: /^ {2,}/gm,
      decorate: (add, from, to) => {
        for (let at = from; at + INDENT.length <= to; at += INDENT.length) add(at, at + INDENT.length, GUIDE);
      },
    });
    this.decorations = this.finder.createDeco(view);
  }
  update(update) {
    this.decorations = this.finder.updateDeco(update, this.decorations);
  }
}, { decorations: (plugin) => plugin.decorations });


// =============================================================================
// Core logic
// =============================================================================

// Make an editor in ``parent``. ``onChange()`` is called after each change, ``onSave()`` on
// Ctrl+S (or :w with Vim keys). ``options`` holds Vim keys when they are on.
export function createCodeEditor(parent, text, { label, onChange, onSave }) {
  const options = new Compartment();
  const view = new EditorView({
    parent,
    state: EditorState.create({
      doc: text,
      extensions: [
        options.of([]),
        // The page's nonce lets the styles CodeMirror adds pass the page's security policy.
        EditorView.cspNonce.of(document.querySelector('meta[name="csp-nonce"]')?.content ?? ""),
        lineNumbers(), highlightActiveLineGutter(), foldGutter(), lintGutter(),
        highlightSpecialChars(), history(), drawSelection(), dropCursor(),
        EditorState.allowMultipleSelections.of(true), indentOnInput(), indentUnit.of(INDENT),
        EditorState.tabSize.of(2), bracketMatching(), rectangularSelection(), crosshairCursor(),
        highlightActiveLine(), highlightSelectionMatches(),
        yaml(), syntaxHighlighting(COLOURS), templates, guides, THEME,
        keymap.of([
          { key: "Mod-s", preventDefault: true, run: () => { onSave?.(); return true; } },
          ...defaultKeymap, ...historyKeymap, ...foldKeymap, ...searchKeymap, indentWithTab,
        ]),
        EditorView.updateListener.of((update) => { if (update.docChanged) onChange?.(); }),
        EditorView.contentAttributes.of({ "aria-label": label, spellcheck: "false" }),
      ],
    }),
  });

  // Long lines wrap or scroll sideways; the choice is kept in this browser.
  const wrapping = new Compartment();
  let wrapped = readFlag(WRAP_STORAGE);
  view.dispatch({ effects: StateEffect.appendConfig.of(wrapping.of(wrapped ? EditorView.lineWrapping : [])) });

  // Vim keys, for those who want them: also kept in this browser. They come first, so Vim's
  // own keys win over the editor's.
  SAVES.set(view, () => onSave?.());
  let vimOn = readFlag(VIM_STORAGE);
  if (vimOn) view.dispatch({ effects: options.reconfigure(vimKeys()) });

  return {
    view,
    options,
    wrapped: () => wrapped,
    setWrap(on) {
      wrapped = on;
      view.dispatch({ effects: wrapping.reconfigure(on ? EditorView.lineWrapping : []) });
      keepFlag(WRAP_STORAGE, on);
    },
    vim: () => vimOn,
    setVim(on) {
      vimOn = on;
      view.dispatch({ effects: options.reconfigure(on ? vimKeys() : []) });
      keepFlag(VIM_STORAGE, on);
      // Kept in the person's preferences too, so every browser opens the editor the same way.
      send("api/preferences/options", { options: { vim_keys: on || null } }).catch(() => {});
      view.focus();
    },
    text: () => view.state.doc.toString(),
    // Put other text in place of all of it, as one change that Undo takes back.
    replace(text) {
      view.dispatch({ changes: { from: 0, to: view.state.doc.length, insert: text }, selection: { anchor: 0 },
                      scrollIntoView: true, userEvent: "input.replace" });
      view.focus();
    },
    focus: () => view.focus(),
    // Mark each problem (``{line, message}``) on its line.
    showProblems(problems) {
      const doc = view.state.doc;
      const diagnostics = problems.filter((found) => found.line >= 1 && found.line <= doc.lines).map((found) => {
        const line = doc.line(found.line);
        return { from: line.from, to: Math.max(line.from, line.to), severity: "error", message: found.message };
      });
      view.dispatch(setDiagnostics(view.state, diagnostics));
    },
    // Put the cursor at the start of a line and show it.
    jumpTo(number) {
      const line = view.state.doc.line(Math.min(Math.max(1, number), view.state.doc.lines));
      view.dispatch({ selection: { anchor: line.from }, effects: EditorView.scrollIntoView(line.from, { y: "center" }) });
      view.focus();
    },
  };
}
