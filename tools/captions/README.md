# tools/captions

Quality checks for caption files. Playbook: [video-captions](../../playbooks/video-captions.md).

| Tool | What it does | Command | Needs |
| --- | --- | --- | --- |
| `check_captions.py` | Checks WebVTT (`.vtt`) and SubRip (`.srt`) files: timing errors, empty cues, line length, reading speed, cue length, silences, speaker changes, term spellings; optionally writes a plain-text transcript | `python tools/captions/check_captions.py lecture.vtt [--json] [--strict] [--terms terms.txt] [--transcript lecture.txt]` | Python 3.10+, standard library |

Exit codes: 0 no FAIL (and no WARN with `--strict`), 1 issues found, 2 usage or input error.

## Rules and defaults

| Rule | Level | Default | Meaning |
| --- | --- | --- | --- |
| `unreadable`, `no-cues` | FAIL | | timestamps that cannot be parsed; a file with no cues |
| `duration` | FAIL | | zero or negative duration (the cue never shows) |
| `order`, `overlap` | FAIL | | a cue starting before the previous one, or overlapping the next |
| `empty` | FAIL | | a cue with no text |
| `line-length` | WARN | `--max-line 42` | characters per line |
| `too-many-lines` | WARN | `--max-lines 2` | lines per cue |
| `reading-speed` | WARN | `--max-cps 20` | characters per second |
| `too-short`, `too-long` | WARN | `--min-duration 0.7`, `--max-duration 7` | seconds on screen |
| `gap` | WARN | `--max-gap 10` | seconds with no caption: missed speech, or a real silence |
| `speaker-change` | WARN | | `>>` in the middle of a line |
| `numbering` | WARN | | SRT numbers out of sequence |
| `term` | WARN | `--terms FILE` | `Term` lines flag other letter cases; `wrong -> right` lines flag known mishearings |
| `encoding` | WARN | | not UTF-8 |

The defaults follow common captioning guidance (about 42 characters a line, two lines, about 20
characters a second). Automatic lecture captions often exceed them; fix FAILs always, and WARNs
where they make captions hard to follow. Raise a threshold with an option rather than ignoring
a whole rule.

`--transcript OUT.txt` writes the caption text as paragraphs with a `[m:ss]` timestamp each
(breaking at pauses over 4 s). It refuses to overwrite an existing file.

## What it cannot check

Whether the words match the audio, whether names, numbers and formulas are right, whether
meaningful sounds are described, and whether the player actually offers the captions. A person
has to listen to a sample.

## Test

```
python tools/captions/tests/run.py
```
