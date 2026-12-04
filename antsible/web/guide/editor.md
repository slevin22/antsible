# Keyboard and editor

## Everywhere

| Keys | Do |
|---|---|
| `Ctrl+K` (`⌘K`) | Go anywhere: type a few letters of a page, template, workflow, inventory, host, recent run or Guide page |
| `/` | Search on this page |
| `?` | List these shortcuts |
| `Esc` | Close a menu, a pop-up or the palette |
| `A`, `N`, `Delete` | In the workflow builder: add a step after the chosen one, add a note, remove the chosen step or connection |

None of them fire while you type in a field.


## The code editor

Every config file opens in the same editor: line numbers, folding, indent guides, colors by
kind of YAML, `{{ templating }}` picked out, problems marked on their lines as you type, and
search.

| Keys | Do |
|---|---|
| Ctrl+S | Review the change, then Save |
| Ctrl+/ | Comment or uncomment lines |
| Ctrl+F | Search |
| Tab, Shift+Tab | Indent, unindent |
| Alt+click | Another cursor |

**Wrap lines** wraps long lines. **Vim keys** turns on Vim's keys, with its mode line; `:w`
saves as Ctrl+S does. Both are remembered in your browser.

**Start from the example** puts Antsible's example of that kind of file in place of the text (it
asks first if you changed the text); every setting appears in it, set or commented out with a
word on what it does. Undo (Ctrl+Z) brings your text back. A new file started from an example has
its file name above the text, following the example's `name:` until you type one; see
[Config files](config-files.md#every-setting).

## Elsewhere

- Delete or Backspace removes the chosen connection in the workflow builder.
- Enter or Space chooses a row in the host tables.
- Escape closes a dialog, answering no.
