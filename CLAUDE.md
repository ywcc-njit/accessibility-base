@AGENTS.md

## Claude Code notes

- **Skills.** When this repository is the working folder, `.claude/skills/` offers one skill per
  playbook. Each skill only points to its playbook; the playbook is the source of truth.
- **Windows.** The Bash tool can collapse `\\` to `\` in command text, heredocs included. Write
  LaTeX, regular expressions and Windows paths with the Write and Edit tools, not with shell
  heredocs or `echo`.
- **Long jobs.** Keep state in the register and work item by item, so another session can resume
  after a usage limit. Start parallel subagents only after the shared style file and written
  convention exist, and give each one its own files.
- **Another folder.** In the instructor's materials folder, `@<lib>/AGENTS.md` in that folder's
  `CLAUDE.md` loads these instructions (see `templates/project/`). Without it, read `<lib>/AGENTS.md`
  first.
