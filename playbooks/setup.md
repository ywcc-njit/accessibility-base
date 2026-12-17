---
name: setup
description: Find out which programs the tools need for a set of materials, install the missing ones with the instructor's yes for each, and prove the tools run, before measuring anything.
applies_to: a machine where the library's tools have not run yet, or a checker that fails with a missing program or package
tools: tools/setup/check_setup.py, tools/<area>/tests/run.py
---
# Setup

## When to use

- The first job on a machine: before the baseline ([workflow](../knowledge/workflow.md), step 3).
- A checker stops with a missing program (`node: command not found`, `needs pypdf`).
- The materials change kind: the first LaTeX, HTML or notebook job on a machine that so far
  only did Word.

Install only what the materials in front of you need. A folder of Word files and captions needs
Python and Word, not Node.js or TeX Live.

## Done means

1. `python <lib>/tools/setup/check_setup.py FOLDER` exits 0, or every required item it lists is
   in the register as declined or not possible, with the fallback in use.
2. `python <lib>/tools/<area>/tests/run.py` passes for every area the checker names (it prints the
   list), run after the last install.
3. The register's "Setup" section has the date, what was installed (with versions), what the
   instructor declined, and which checks therefore cannot run.

## Steps

1. **Python first, by hand.** Run `python --version` (on Windows also `py --version`). It must be
   3.10 or newer. If it is missing, ask, then install it:
   - Windows: `winget install Python.Python.3.12`, or the python.org installer with "Add
     python.exe to PATH" ticked;
   - macOS: `brew install python@3.12`, or the python.org installer.
   Then start a new terminal or agent session, so the new PATH is read.
2. **Check.** From the materials folder:
   ```
   python <lib>/tools/setup/check_setup.py .
   ```
   It lists the areas the files need and, for each program or package, `ok`, `MISSING`,
   `OUTDATED`, `OFF-PATH`, `UNTESTED` or `optional` ([tools/setup](../tools/setup/README.md)).
3. **Ask once, with the facts.** Show the instructor every required item that is not `ok`:
   what it is for, the install command, whether it needs administrator rights, its size. Ask
   which to install. Optional items only when the job needs them. A download (the Node.js zip,
   the TeX Live installer) is named with its source and size before it is fetched.
4. **Install in the order listed**, one command at a time: Node.js before the HTML packages,
   the packages before Playwright's browser.
   - Each command stops at Claude Code's permission prompt. The instructor answers it; the agent
     never approves a prompt for them.
   - A Windows administrator prompt (winget's Node.js installer) is also theirs to click. The
     agent never types a password.
   - Run long installs in the background (TeX Live takes an hour or more).
5. **After each install, check again.** A program installed after the shell started is not on
   its PATH: the checker says `OFF-PATH` and where it is. Start a new terminal or agent session,
   or call the program by its full path for the rest of this one. For Node.js the checker does
   that for you: while Node is `OFF-PATH`, it prints the npm and browser commands with full paths.
6. **Run the tests** the checker lists, for each area. They build tiny inputs and run the tools
   for real; the HTML tests take about a minute.
7. **Record** in the register (template:
   [templates/project/accessibility-register.md](../templates/project/accessibility-register.md)):
   the date, `check_setup.py` result, versions, and every declined item with its consequence,
   for example "Node.js declined: lecture pages checked by hand only".
8. **Where an install is declined or fails,** use the fallback and say so in every report:
   by-hand checks for HTML ([tools/html/README.md](../tools/html/README.md#install)), Word's
   own export for Word, another machine for LaTeX.

## Checks

| Command | Pass looks like | What it means |
| --- | --- | --- |
| `python <lib>/tools/setup/check_setup.py FOLDER` | `-> everything required is present`, exit 0 | the programs these materials need are found, new enough, on PATH |
| `python <lib>/tools/<area>/tests/run.py` | `N/N passed` (pdf: `23 of 23 cases pass.`) | the tools of that area run on this machine |
| `check_setup.py --json` | `"pass": true` | the same, for the register |

A pass here says the tools can run. It says nothing about the materials.

## Pitfalls

- **The Microsoft Store's `python`.** On Windows without Python, `python` can be a Store stub
  that prints "Python was not found" or opens the Store. That is not Python; install it (step 1).
- **PATH after an install.** winget and the installers change PATH for new processes only, so a
  terminal or agent session started before the install still cannot find the program. On a test
  machine, winget installed Node.js 26.15.0 (with one administrator prompt) and the agent session
  that ran it found neither `node` nor `npm` afterwards. The checker reported `OFF-PATH`; npm
  called by its full path installed the packages, and `tools/html/tests/run.py` passed.
- **Administrator rights.** winget's Node.js installer asks for them. On a managed laptop the
  request can fail or need IT. Without them: the Node.js zip from nodejs.org, unpacked into an
  ordinary folder such as `%USERPROFILE%\tools\node`, with that folder on PATH.
- **The Claude desktop app on Windows** keeps a folder that the agent creates directly under
  `%APPDATA%` or `%LOCALAPPDATA%` visible to the app only, and deletes it with the app. Unpack
  portable tools into an ordinary folder instead.
- **pip refused.** Homebrew's Python and many Linux systems refuse `pip install` ("externally
  managed"). The checker then gives commands for a `.venv` in the library folder; every Python
  tool must then run with that `.venv`'s python.
- **TeX Live is large and yearly.** The full scheme is several GB. Tagging needs 2025 or newer,
  and `tlmgr` does not upgrade across years: install the current year alongside the old one.
  MiKTeX is untested here; build `templates/latex/notes-example.tex` with the build script
  before relying on it.
- **Word cannot be installed by an agent.** It comes with the instructor's Microsoft 365
  account and their sign-in. `check_docx.py` works without it; export and Word's own Check
  Accessibility do not.
- **Playwright's browser.** `playwright install chromium` downloads about 150 MB. Skip it when
  Chrome or Edge is installed: the tools use those.
- **A checker that ran without its dependency is not a pass.** "audit.cjs not run (no Node)"
  goes in the register, not a by-hand result written as if it were the audit.

## Ask the instructor

- Each install: what it is for, the command, administrator rights, size, and any download.
- Whether to install large items (TeX Live, Playwright's browser) on this machine or use another.
- On a managed laptop: whether to ask IT, or to use the no-administrator route.
- What to do about a declined item: the fallback, or leaving that material for later.

## What not to claim

- That a check ran when its tool could not start. Say which checks did not run and why.
- That the setup is complete from `check_setup.py` alone: the area tests show the tools run.
- Anything about the materials from setup results.
