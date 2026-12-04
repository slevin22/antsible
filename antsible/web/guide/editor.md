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

## Settings as you type

For every kind of file the [Config file reference](config-reference.md) covers, the editor knows
which settings go where. Ansible's own files (an inventory's `hosts.yml`, its variables) are left
to you.

- **Add a setting**, above the text, lists the settings that go where the cursor is: at the top
  of the file, in one of the `sources:` items, inside `source:`, and so on, each with a word on
  what it does. Choosing one that is already there jumps to it; choosing a new one writes
  `setting: ` with its default (chosen, so typing replaces it) after the setting the cursor is on,
  or on the cursor's line when it is empty. Escape goes back to the text.
- As you type a setting's name at the start of a line, a small list under the cursor offers the
  ones that fit there and are not set yet. Up and Down choose, Enter or Tab writes it, Escape
  closes the list. Ctrl+Space opens it on an empty line.
- The line under **Add a setting** says what the setting under the cursor (or the mouse) is:
  its type, whether it is required, its values, its default and what it does.

**Reference for this file** opens that kind's part of the reference beside the text (at the right
when there is room, else under it), with the row of the setting under the cursor marked. The ×
or Escape closes it, and the editor is as it was. Whether it is open is remembered in your
browser. Links in it to other Guide pages open in a new tab, so your text stays.

| Keys | Do |
|---|---|
| Ctrl+Space | List the settings that go here |
| Up, Down, Enter, Tab | Choose from that list and write the setting |
| Esc | Close the list, the reference, or **Add a setting** |

## Elsewhere

- Delete or Backspace removes the chosen connection in the workflow builder.
- Enter or Space chooses a row in the host tables.
- Escape closes a dialog, answering no.
