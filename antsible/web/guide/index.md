# Welcome to Antsible

Antsible runs Ansible playbooks for a team, and shows every run as it happens: which hosts
are doing what, what changed, what failed and why. It is in the spirit of AWX, built to stay
small, readable and safe.

Everything in Antsible can be changed in two ways that never disagree: in the pages here, and in
plain text files and folders on the server (the **config**). The pages only write those files,
and can always show the change before saving it. A hand edit appears in the pages without a restart.

![How a run moves from launch to log](run-flow.svg)

## Where to start

- New here? Read [How Antsible fits together](concepts.md).
- To run something: open **Launch**, choose a template, and press Run. [Templates and launching](templates.md) says more.
- To set up a team: [Organizations and people](organizations.md), then [Projects](projects.md).
- To store a password or SSH key: [Credentials and credential types](credentials.md).
- To set up signing in: [Setting up sign-in](sign-in-setup.md), then [Signing in and accounts](accounts.md).

## The page bar

The bar of pages can be slim (icons with short labels, down the side), a wider side bar with
room for its labels, or a bar across the top where each group opens as a menu: choose under
**Colors** in the bar, or on **Profile**. Only one group is open at a time.

## On a phone

On a narrow screen each page shows one panel at a time, with a tab for each at the top
(Templates | Launch, say), and the bar of pages at the foot. Choosing an item, or a button that
opens a form, brings the next panel to the front; the tabs go back. The run page has its own
two: Overview and Log.

## The pages

| Page | What it is for |
|---|---|
| Home | What is running, what needs you, what is coming up |
| Runs | Every run, to open, follow, run again or delete |
| Launch | Templates and workflows to run, in their groups; make and edit them |
| Projects | Where playbooks come from, and syncing them |
| Inventory | Every host, in each inventory and all together |
| Environments | What each project's runs have installed, and the library they are built from: collections from Galaxy and Python packages |
| Artifacts | Files kept for runs, by name and version |
| Credentials | Passwords, SSH keys and tokens for runs, and the kinds of credential there are |
| Schedules | What runs when, with a week ahead |
| People | Who belongs and who can do what, and why |
| Config | Every config file, to read and edit as text |
| Settings | Signing in, accounts, email, HTTPS and the instance |
