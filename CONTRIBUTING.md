# Conventions

This repository is read mostly by coding agents (Claude Code, Codex) working for a faculty member
on that person's own course materials. Everything in it is written so an agent can act on it
without guessing, and so a person can check what the agent did.

## Layout

```
AGENTS.md            the agent's entry point (Codex reads it; CLAUDE.md imports it)
CLAUDE.md            Claude Code entry point
README.md            for people: what this is and how to use it
knowledge/           the standard, how Ally scores, the workflow, lessons, limits
playbooks/           one playbook per kind of material
tools/<area>/        reusable checkers and fixers, one folder per area, each with README.md and tests/
templates/<area>/    starting points: LaTeX preambles, HTML pages, Word templates
service/             the intake service (in development); agents working on materials skip this
design/              plans for things not finished yet; agents working on materials skip these
.claude/skills/      thin Claude Code skills that point at the playbooks
```

## General rules

- **General, not course-specific.** No course names or numbers, Canvas course/file ids, people,
  student data, exam content, textbook text or anyone else's course notes. Examples are made up
  and small. Public NJIT pages may be linked.
- **One source of truth.** A fact lives in one file; others link to it. Playbooks link to
  `knowledge/` for the standard and to `tools/` for commands instead of repeating them.
- **Honest claims.** Tools and playbooks say what a check establishes and what it does not.
  Nothing here claims PDF/UA or WCAG conformance from an automated check alone.
- **Plain English, short sentences.** Name the file, the command and the expected result.

## Playbooks (`playbooks/<name>.md`)

Front matter, then these sections in this order (leave out a section only if it has nothing):

```markdown
---
name: <kebab-case, same as the file name>
description: <one line: what material this is for and when to use it>
applies_to: <file types or situations>
tools: <repo paths of the tools and templates it uses>
---
# <Title>

## When to use
## Done means            <- the checks that must pass, stated so an agent can verify each one
## Steps                 <- numbered, imperative, with exact commands
## Checks                <- how to verify; what each tool's output means
## Pitfalls              <- concrete failures seen in practice and how to avoid them
## Ask the instructor    <- decisions that are the instructor's, never the agent's
## What not to claim
```

## Tools (`tools/<area>/`)

- **Python:** 3.10 or newer, one file per tool where possible, `argparse` with `--help`.
  Module docstring first: purpose, usage line, what it checks, what it cannot check.
  Third-party packages are listed in `tools/<area>/requirements.txt`.
- **Node:** CommonJS `.cjs`, dependencies in `tools/<area>/package.json`. Paths to axe-core or
  a browser come from options or environment variables (`AXE_PATH`, `--browser-channel`), never
  from a hard-coded location.
- **Output:** a readable summary by default, `--json` for machine-readable results.
- **Exit codes:** 0 = all checks pass, 1 = issues found, 2 = usage or input error.
- **Writes are opt-in.** Anything that changes a file in place, uploads, or edits Canvas is a dry
  run unless `--go` (or `--write`) is given. Canvas tools read the host from `--host` or
  `CANVAS_HOST` and the token from `CANVAS_TOKEN` or `--token-file`; they never print it.
- **No network** except tools whose purpose is a web service (Canvas, Panopto), and `service/` (Gmail,
  Drive).
- **Tests:** `tools/<area>/tests/run.py` builds tiny synthetic inputs (or uses ones under 200 KB
  in `tests/samples/`), runs the tools, and prints PASS/FAIL per case with exit code 0 only if
  all pass. Run it with plain Python; no test framework needed.
- Every tool folder has a `README.md`: one row per tool (what it does, command, needs), then
  install notes.

## Templates (`templates/<area>/`)

A template compiles or opens as-is and passes its area's checker. Its README says what to change
and what must stay.

## Before committing

- `python tools/<area>/tests/run.py` passes for every area you touched.
- Search your change for course numbers, ids, names and e-mail addresses.
