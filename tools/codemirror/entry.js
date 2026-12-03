// What Antsible's editor uses from CodeMirror 6, bundled into one file.
export { EditorState, Compartment, StateEffect } from "@codemirror/state";
export { EditorView, keymap, lineNumbers, highlightActiveLine, highlightActiveLineGutter,
         drawSelection, highlightSpecialChars, rectangularSelection, crosshairCursor,
         dropCursor, MatchDecorator, Decoration, ViewPlugin } from "@codemirror/view";
export { defaultKeymap, history, historyKeymap, indentWithTab, toggleComment,
         insertNewlineAndIndent } from "@codemirror/commands";
export { indentOnInput, bracketMatching, foldGutter, foldKeymap, indentUnit, syntaxHighlighting,
         HighlightStyle } from "@codemirror/language";
export { searchKeymap, highlightSelectionMatches } from "@codemirror/search";
export { linter, lintGutter, setDiagnostics } from "@codemirror/lint";
export { yaml } from "@codemirror/lang-yaml";
export { tags } from "@lezer/highlight";
export { vim, Vim } from "@replit/codemirror-vim";
