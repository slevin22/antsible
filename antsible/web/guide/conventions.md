# Interface conventions

The same job is done the same way on every page. A new page, or a change to one, follows this
table; `tests/web/conventions.test.mjs` pins the words.

## Words

| Job | Say | Never |
|---|---|---|
| Make a thing | **New project**, **New inventory**: "New" and the thing. A **New…** menu only where one page makes several kinds | "Add", "Create", "Make" on a page's main button |
| Add a row inside a form | **Add a source**, **Add a repository** | "New" |
| Save a form | **Save** | "Review and save", "Save this change", "Save these changes" |
| See the change first | **Review the change**, beside Save | |
| Leave a form without saving | **Cancel** | "Close", "Back" |
| Go back to where a view came from | one link at the top, **‹** and the place: **‹ Lab**, **‹ All runs** | a Back button and a Cancel in the same form |
| Open the file behind a form | **Edit as text** | "Edit the file as text", "Edit x.yml as text" |
| Start a new file from Antsible's example | **Start from an example** | |
| Start a run | **Run**; **Run again** | "Launch" on a button (Launch is the page's name) |
| Read an inventory | **Read hosts** before the first read, **Read again** after | "Sync" |
| Fetch a project's repository | **Sync** | "Read" |
| Remove a thing | **Delete**, which shows what would go first | |
| Make a copy of a thing | **Clone**, which lists each copy and its new name first | "Duplicate" |
| A button that opens a choice of several | ends in "…": **New…**, **Columns…**, **Add to environment…** | "…" on any other button, even one that asks first or opens a review, a pop-up or a panel: **Delete**, **Groups**, **Layout** |
| Copy ticked rows as text | **Copy** | |

## Saving

**Save** checks the change and saves it. Nothing more is shown unless something stands in the
way, and then the review opens and says what. **Review the change** shows the same review
first: what changes in words, then the file's lines, with **Save** directly under the summary.

## Naming

A form asks for a **Name**. The folder or file the thing is kept in is filled in from the name
and can be changed under **More**.

## Forms

One column. The few fields a thing cannot do without come first; everything else is under
one **More** section that says what it holds. A field that does not apply is not shown.
Two or three choices are radio buttons; a choice among things Antsible knows (projects,
inventories, credentials, people, hosts, tags) is picked by search, not typed.

## Lists

Things with several attributes worth comparing are a table that sorts and filters. Opening a
row edits it in a pop-up over the table.

### Acting on several rows

Every table has a tick box at the start of each row. The box in the header ticks every row the
search and filters leave (or unticks them, when they are all ticked); a row that cannot be ticked
has its box off, and pointing at it says why. Ticks stay while the table refreshes and while you
sort, filter or choose columns; a row that goes away drops out.

While any row is ticked, a bar in place of the count says how many (and how many of those the
filters hide), with what the table can do to several at once, then **Copy** (the ticked rows'
shown columns as text, one line each, to paste into a spreadsheet or a message) and **Clear
selection**. Escape clears it too. What a table offers depends on what you may do: an action
acts only on the ticked rows you may do it to, says how many it leaves out, and is off while none
qualify.

Each action asks once, listing every item, never once per item; afterwards the page's status
line says what was done and what was left out, and why. Deleting things kept in config files
checks the whole change first: while anything still uses one of them (a schedule, a workflow
step, a template naming an inventory), it lists under each thing what still uses it, each a link
to its page, and deletes none of them. Deleting one thing with **Delete** does the same. **Clone** makes
each copy under a free name ("Web copy", file `web-copy.yml`); a credential's copy never takes
its secret, and a project's copy takes its repositories and settings but not its templates.

## Empty places

"No projects yet." and one sentence on what the thing is, with the button that makes one.
While something is being fetched, a small marching ant, never the word "Loading".
