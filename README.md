# accessibility-base

A shared library for NJIT faculty and TAs who use **Claude Code** or **Codex** to make course
materials accessible. It is general: it holds no course's materials or data, and works on any
course's files. It gives the agent what it needs:

- the standard;
- a workflow;
- a playbook for each kind of material: LaTeX, PDF, HTML, Word, PowerPoint, syllabi, notebooks, math,
  images, colour, captions, Canvas;
- checking tools and templates.

The agent does the work. The decisions stay with the instructor: what the content says, what alt
text an exam figure may give away, and what gets published. A TA doing the work checks those
decisions with the instructor.

## What you need

- **Claude Code or Codex**, signed in.
- **Python 3.10+.** Each tool folder lists its packages in `tools/<area>/requirements.txt`.
- **Node.js 18+** for the HTML checks. Run `npm install` in `tools/html`. The checks use
  Playwright with Chrome or Edge.
- **TeX Live 2025 or newer** for LaTeX materials. The template README gives the minimum package
  versions.
- **Microsoft Word on Windows** for Word documents, syllabi and Word-to-PDF export.
- A **Canvas API token** only if the agent is to read or update Canvas for you. Keep it in an
  environment variable or a file outside any repository.

You do not have to install these first. Ask the agent to set up ("Check what this folder needs
and set up the tools"). It runs `tools/setup/check_setup.py`, shows you what your materials need
and what is missing, with the size of each piece and whether it needs administrator rights, and
asks before installing each one. You answer Claude Code's permission prompt for every install
command, and Windows may ask you for administrator approval. Word is the exception: it comes with
your NJIT Microsoft 365 account, and the agent cannot install it.

## Using it

1. **Clone it** next to your course folders (it is private to the ywcc-njit organization):

   ```
   git clone https://github.com/ywcc-njit/accessibility-base.git
   ```

2. **Point your course folder at it.** Copy `templates/project/AGENTS.md` and
   `templates/project/CLAUDE.md` into the root of your materials folder. Edit the one path in
   each to where you cloned this repository. From then on, every Claude Code or Codex session
   started in that folder reads this library first.

3. **Start the agent in your materials folder** and give it access to this repository:

   - Claude Code: `claude --add-dir C:\path\to\accessibility-base`, or `/add-dir` in a session.
   - Codex: open both folders in the workspace, or tell it where this repository is.

4. **Ask for what you want**, for example:

   > Check what this folder needs and set up the tools. Ask me before installing anything.

   > Take stock of the materials in this folder for accessibility, measure where they stand, and
   > propose what to fix first. Don't change anything yet.

   > Make the Week 3 LaTeX notes and slides accessible, following the playbooks. Keep my wording.

   > Check my syllabus against NJIT's syllabus standard and make it compliant in Word.

   > Which of my Panopto recordings have no captions?

The agent keeps an `accessibility-register.md` in your folder. It lists each item, what was
checked, what changed, the evidence, and what is still open. Check it at any time.

You can also open this repository itself in Claude Code. The skills in `.claude/skills/` then
appear as commands for each kind of material.

## What is in here

| Folder | What it holds |
| --- | --- |
| [`AGENTS.md`](AGENTS.md), [`CLAUDE.md`](CLAUDE.md) | The agent's instructions: rules, reading order, index |
| [`knowledge/`](knowledge/) | The standard, how Ally scores, the workflow, the limits of automated checks, lessons learned |
| [`playbooks/`](playbooks/) | One step-by-step playbook per kind of material |
| [`tools/`](tools/) | Checkers and fixers: PDF, HTML, Word, PowerPoint, notebooks, contrast, captions, Canvas |
| [`templates/`](templates/) | Accessible LaTeX notes and slides, HTML pages, NJIT's syllabus template, the files for your own folder |
| [`service/`](service/) | The intake service, in development: checks a shared Drive folder and returns a report |
| [`design/`](design/) | Designs for things not finished yet: the [intake service](design/intake-service.md) |

## What to expect, honestly

- **Automated checks are presence checks.** A clean result means the structure is there, not
  that it is right. The agent will say what it could not check: screen-reader reading, PDF/UA
  validation, Ally scores, caption accuracy. See [knowledge/limits.md](knowledge/limits.md).
- **Ally scores need you.** Ally runs inside Canvas behind an interactive sign-in. The agent will
  ask you to read the scores before and after.
- **Math is the hard part.** Formula descriptions that satisfy Ally are not always good to listen
  to. See [playbooks/math.md](playbooks/math.md).

## Contributing

Found a better way, or a pitfall? Add it in a pull request: a lesson in
[knowledge/lessons.md](knowledge/lessons.md), a fix to a playbook, or a tool with tests. The
conventions are in [CONTRIBUTING.md](CONTRIBUTING.md). Keep course-specific material out.
