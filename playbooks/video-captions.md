---
name: video-captions
description: Find course recordings without captions, check and correct caption files, re-upload them, and publish transcripts.
applies_to: Panopto sessions, Zoom cloud recordings, YouTube or other embedded video, audio; .vtt and .srt caption files
tools: tools/captions/check_captions.py, tools/canvas/check_pages.py, tools/canvas/replace_file.py
---
# Video captions and transcripts

## When to use

- Recordings are linked or embedded in the course (lectures, meeting recordings, demos).
- A reviewer says captions are missing, or Ally or the Canvas checker lists media.
- The instructor wants transcripts students can read or search.

WCAG 1.2.2 requires captions for prerecorded video with sound: text **on the video**, in sync.
A transcript in a side pane or a separate file is useful, but it does not replace captions,
because the viewer has to look away from the speaker to read it. Live sessions are 1.2.4 (AA)
and need live captions, which the meeting tool provides.

## Done means

1. A list of every recording students are pointed to (page, module, link), with its host and
   caption status: present, missing, or not checkable (no access).
2. Every recording has a caption track the player shows (a CC button). Recordings without one
   are either captioned now or listed as open items with the instructor's decision.
3. Each caption file the agent edited or produced passes
   `python tools/captions/check_captions.py FILE --terms terms.txt` with no FAIL; WARNs were
   fixed where they hurt reading, and the rest are counted in the register.
4. Technical terms, names and numbers were corrected against a course term list, and a sample of
   each edited recording was listened to by a person (record who and how much).
5. Re-uploaded tracks were downloaded again and match the local file cue for cue.
6. Where transcripts are offered: one file per recording, linked from where the recording is,
   and visible to students (checked in Student View).
7. The course page tells students how to turn captions on and where the transcripts are.

## Steps

1. **Inventory.** `python tools/canvas/check_pages.py --course ID --json` lists embedded and
   linked recordings (`media` items) page by page. Add Panopto folders and Zoom links the
   instructor names. Write one register row per recording.
2. **Find which lack captions.**
   - **Panopto.** Needs the instructor's signed-in browser session; Panopto's cookie is HttpOnly,
     so command-line tools cannot reuse it. With the instructor's permission, from the Panopto
     page's own JavaScript (browser tools):
     - list a folder: `/Panopto/api/v1/folders/{folderId}/sessions?pageNumber=N` and
       `/Panopto/api/v1/folders/{folderId}/children` (both return `{Results: [...]}`); find a folder
       with `/Panopto/api/v1/folders/search?searchQuery=NAME`;
     - fetch a session's captions: `/Panopto/Pages/Transcription/GenerateSRT.ashx?id={sessionId}&language=English_USA`.
       An empty body means no captions; confirm with the session's `DeliveryInfo.aspx`
       (`HasCaptions`).
     - Fetch about 40 sessions per call and have a script write the files to disk; do not pass
       100+ transcripts through the conversation.
   - **Zoom cloud recordings.** The side-pane transcript is not captions. In the Zoom web portal
     (Recordings), check that the recording has an audio transcript and that the player's CC
     button shows captions over the video. If it does, add a line to the page telling students to
     use CC. If not, download the recording and its `.vtt`, upload both to Panopto (which shows
     captions on the video), and re-point the link. Both need the instructor's login.
   - **YouTube and others:** automatic captions exist but need review (step 4); the owner uploads
     an edited track.
3. **Get the caption file** (`.srt` or `.vtt`) for every recording that has one, into
   `captions/original/` (never edit these).
4. **Check and correct.**
   ```
   python tools/captions/check_captions.py captions/original/*.srt --terms terms.txt
   ```
   `terms.txt` lists the course's terms in their correct form (`PyTorch`) and known mishearings
   (`laura -> LoRA`). Edit a copy in `captions/edited/`:
   - Fix every FAIL: zero-length cues, overlaps, cues out of order, empty cues.
   - Correct misrecognised terms, names, numbers and formulas. Keep the speaker's wording:
     remove only filler, stutters and accidental repeats, lightly. A heavily cleaned first pass
     was rejected by the instructor and redone close to the spoken words.
   - Keep cue numbers and timings unless fixing a FAIL, so the track stays in sync.
   - A new speaker starts a new line (`>>` or the name). Describe sounds that matter
     (`[laughter]`, `[no audio]`).
   - Mark what cannot be heard as `[inaudible]` or `[word?]`, and list those spots for a person.
   - Where a better transcript exists (Zoom's wording is often better than Panopto's automatic
     track for the same video), combine Panopto's timings with Zoom's words by aligning the text.
   - Long cues and fast reading speed (WARNs): split cues where it is easy; do not rewrite speech
     to shorten it.
5. **Listen.** Ask the instructor (or a person they choose) to watch a few minutes of each edited
   recording with captions on, especially the `[word?]` spots. Record it.
6. **Re-upload** (with the instructor's approval for each recording).
   - Panopto: session Settings > Captions. Upload is refused while a track in that language exists,
     so the existing track must be deleted first: that is a deletion, confirm it. Upload the `.srt`
     (or `.vtt`), then download it again with `GenerateSRT.ashx` and compare with the local file.
   - Never assume an upload happened: one record said "not verified" for tracks another session
     had replaced and verified. The re-download is the evidence.
7. **Transcripts as files** (optional, recommended for long lectures):
   ```
   python tools/captions/check_captions.py captions/edited/lecture-03.srt --transcript transcripts/lecture-03.txt
   ```
   This writes paragraphs with a `[m:ss]` timestamp each. For an HTML transcript with headings per
   recording, see [html-notes-and-slides.md](html-notes-and-slides.md). Upload them to a Canvas Files
   folder ([canvas-publishing.md](canvas-publishing.md)) and link them next to each recording.
8. **Tell students.** One line on the page that holds the recordings, for example: "Captions: press
   CC in the player. Transcripts: Files > Video Transcripts > Week 3." Wording about recordings
   that still lack captions is the instructor's decision.
9. **Record** each recording's status, files, checker counts, the listening check and open items.

## Checks

| Rule (`check_captions.py`) | Level | What to do |
| --- | --- | --- |
| `duration`, `overlap`, `order`, `empty`, `unreadable` | FAIL | fix every one |
| `line-length` (42), `too-many-lines` (2), `reading-speed` (20 chars/s) | WARN | split cues where it helps |
| `too-short` (0.7 s), `too-long` (7 s) | WARN | merge or split |
| `gap` (10 s) | WARN | listen: missed speech, or a real pause |
| `speaker-change`, `term`, `encoding` | WARN | fix |

A clean result means the file is well formed and readable; it says nothing about whether the words
are right. Only listening shows that.

## Pitfalls

- **Empty caption tracks.** In two course folders, 2 of 103 and 1 of 137 recordings returned an
  empty file: no captions at all, though the player looked normal.
- **Zoom's side-pane transcript was not accepted as captions** by an NJIT reviewer.
- **Zero-length cues** ("right?" at one timestamp) never display.
- **Automatic captions miss course vocabulary** (library names, notation, names of people). A term
  list catches the recurring ones.
- **Over-editing.** Rewriting explanations, "correcting" claims or shortening arguments changes
  what the instructor said. Keep restarts and self-corrections.
- **Panopto's delete confirmation** is a browser `confirm()` dialog; browser automation may cancel
  it silently. Have the instructor click it, or confirm the deletion went through before uploading.
- **A local relay server** to move data out of the browser was refused by the agent's safety
  controls; write files from a script that reads the saved tool output instead.
- **Transcripts in an unpublished folder are invisible to students.** In Canvas, locking the top
  folder hides every subfolder and file; unlocking it alone releases all of them.
- **Duplicates and stray recordings** (an older upload of the same video, an accidental 1-minute
  recording) turn up in folders; ask before captioning or removing them.

## Ask the instructor

- Signing in to Panopto and Zoom, and permission for the agent to use that session.
- Which route for Zoom recordings: confirm CC in Zoom, or move them to Panopto.
- Deleting an existing caption track before uploading a corrected one.
- How much editing beyond terms and timing errors they want.
- Whether to publish transcripts, and what to say about recordings that still lack captions.

## What not to claim

- "Captions are accurate" without a person listening; say what was sampled.
- "All recordings are captioned" without the per-recording check, including empty tracks.
- That a transcript satisfies the captions requirement for video.
