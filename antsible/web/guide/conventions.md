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
| Remove a thing | **Delete…**, which shows what would go first | |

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

## Empty places

"No projects yet." and one sentence on what the thing is, with the button that makes one.
While something is being fetched, a small marching ant, never the word "Loading".
