# DAILY RUNBOOK - India Money Decoded (formerly Daily News Brief)

Read this first, then `rules/editorial_rules.md` (the editorial rules from the "News videos" project).
The editorial rules decide WHAT goes in the video and HOW it is written.
This runbook only changes the OUTPUT FORMAT and a few timings so the engine can build and publish the video automatically.

## 1. Daily flow

| Step | Who | Action |
|---|---|---|
| 1 | User | Uploads the day's newspaper PDF(s) in the Claude chat |
| 2 | Claude | Reads ALL pages of ALL PDFs (rules sections 2-3), including the second review if fewer than 30 stories qualify |
| 3 | Claude | Selects and ranks the 30 stories and writes original scripts (rules sections 4-7, 9) |
| 4 | Claude | Builds `scripts/YYYY-MM-DD.json` (format below) and validates it (section 5) |
| 5 | Claude | Commits the file to `main` through the GitHub web editor. The push starts the "Build and upload daily video" workflow |
| 6 | Engine | Builds the video (voice, footage, graphics), uploads it to YouTube as PUBLIC, sets chapters and the description |
| 7 | Claude | Watches the Actions run, reads `UPLOADED https://youtu.be/...` from the log and sends the user the link plus a short editorial summary table (rules Section A, condensed) |

Do not ask the user to choose stories, ranking or structure. Flag only real problems (unreadable PDF, missing pages, conflicting figures).

## 2. Overrides of the editorial rules (output only)

| Rule section | Override |
|---|---|
| 8, Sections A-G output | Not printed in full. The JSON file replaces Sections B, C, D, E, F and G. Section A is sent to the user in chat as a short table |
| 7, opening disclaimer | The engine automatically adds an 11-second disclaimer card at the very start (no advice, no stock recommendation, news may be unconfirmed). Do NOT add one to the intro |
| 7, outro | Must still contain the mandatory disclaimer sentence and a short subscribe line |
| 7, runtime | The voice runs at 1.3x speed (about 190-200 words per minute). To stay within 15-20 minutes: normal stories 85-100 words; lead stories (ranks 1-4) 120-140 words; intro 45-55 words; transitions 10-18 words; markets snapshot 60-75 words; outro 45-60 words. A total of about 3,300-3,700 words gives roughly 17-19 minutes |
| 6.6, why it matters | Keep it as the "why" field AND work the same idea into the script's closing line |
| 6.2, category | Use the category as `section` (it sets the colour of the on-screen accent) |
| 7, chapters | Computed by the engine from real audio durations. Do not write timestamps |

## 3. JSON format (`scripts/YYYY-MM-DD.json`, date = newspaper publication date)

```json
{
  "date": "2026-12-12",
  "date_label": "Saturday, 12 December 2026",
  "title": "<= 70 chars, rules Section E>",
  "description": "2-3 sentence intro + list of major stories + subscribe line (engine appends chapters, disclaimer, credits)",
  "thumbnail_text": "<= 8 words, the 2-3 biggest themes>",
  "tags": ["exactly 15 tags, rules Section G"],
  "segments": [
    {"type": "intro", "on_screen": "Today's top 30 business stories", "sub": "3-5 theme words joined with ·", "script": "...", "visual": "mumbai skyline morning"},
    {"type": "story", "rank": 1, "section": "Financial Markets", "headline": "<= 10 words",
     "on_screen": "<= 12 words", "key_numbers": ["₹25,000 crore", "+0.6%"], "why": "one sentence",
     "script": "...", "visual": "2-4 generic stock-footage keywords", "source": "Business Standard; Mint"},
    {"type": "transition", "section": "Corporate India & Business", "on_screen": "short subtitle", "script": "..."},
    {"type": "markets", "as_of": "Closing levels, 11 Dec 2026 (as reported)", "items": [{"label": "Nifty 50", "value": "24,850", "change": "+0.6%"}], "script": "..."},
    {"type": "outro", "on_screen": "That's the brief for today", "script": "... mandatory disclaimer sentence ..."}
  ]
}
```

Segment order: intro, lead stories 1-4, then a transition before each section group, stories 5-30 in rank order within the groups, the markets snapshot (after the leads or before the global section, whichever reads better), then the outro.

Field rules:
- `visual`: Pixabay stock-video search words, 2-4 generic words (e.g. "stock market trading screen", "oil refinery", "container ship port", "bank building", "india highway construction"). Never company names, people, logos or newspaper names. Vary them across stories.
- `key_numbers`: at most 3 short items, each with a unit; empty list if none.
- `markets.items`: at most 8, only figures printed in the newspapers, with the `as_of` date stated. Leave `change` as "" if it is not reported.
- Script text for the voice: write for the ear. Use ₹, $ and % freely (the engine converts them). Avoid "/", brackets, tables and URLs. Write "basis points", not "bps", and "year on year", not "YoY". Spell out unusual abbreviations the first time they appear.
- The two anchors alternate automatically (odd ranks male, even ranks female; transitions female). Do not write "Over to you", names or any reference to the anchors.

## 4. Commit procedure (browser)

1. Open `https://github.com/dailynewsbrief-india/daily-news-brief/new/main?filename=scripts/YYYY-MM-DD.json` in a new tab. If the file already exists, use `YYYY-MM-DD-v2.json`.
2. Insert the content with the CodeMirror dispatch (typing breaks indentation):
   `const t=document.querySelector('.cm-content').cmTile; let v=null,x=t; for(let i=0;i<6&&x&&!v;i++){v=x.view;x=x.parent;} v.dispatch({changes:{from:0,to:v.state.doc.length,insert:s}})`
3. Check that `v.state.doc.length` equals the local file length, then click Commit changes... and then Commit changes.
4. Watch Actions: a full video takes about 15-25 minutes. On failure, read the log, fix the JSON, and commit again as `-v2`.

## 5. Validation before commit (run locally in the Claude workspace)

- The JSON parses, all 30 ranks 1-30 are present and unique (or the fewer-than-30 explanation goes to the user).
- Headlines are <= 10 words, on_screen <= 12 words, the title is <= 70 characters, there are exactly 15 tags.
- Word counts are within the ranges in section 2; the total is about 3,300-3,700 words.
- Every number in a script or key_numbers is traceable to the PDF. No sentence of 8 or more consecutive words is copied from the newspaper.
- A test render with `python engine/render.py scripts/FILE.json --stub-tts --no-upload --limit 6` passes.


## Senior editor review gate (mandatory before publishing)
1. After the JSON passes local validation, launch a separate AI "senior editor / analyst" (fresh subagent, not the writer) with: the script JSON, editorial_rules.md, this RUNBOOK, and the extracted newspaper text.
2. The editor checks: facts and numbers against the papers; defamatory/accusatory wording; unverified reports stated as fact (must be attributed); political bias; investment-advice language; copying (>~12 identical words); clarity; mandatory disclaimer, 30 stories, title ≤70 chars.
3. Output is `VERDICT: APPROVED` or `VERDICT: CHANGES REQUIRED` + numbered red flags (with exact replacements) + optional suggestions.
4. Apply every red flag, re-validate, and send the revised script back for review.
5. Maximum 3 review rounds. On APPROVED, publish automatically (user's standing instruction: no separate user approval needed). If still not approved after round 3, do NOT publish: tell the user the open issues in a short table and wait.

## Channel name (changed 11 Dec 2026)
- Channel name is now **India Money Decoded** (handle still @DailyNewsBriefIndia unless changed).
- In every script: intro says "This is India Money Decoded for <day>..."; description ends "Subscribe to India Money Decoded for a clear, neutral summary of India's business news every day."

## Publishing (updated 11 Dec 2026)
- Preview-before-upload was ONLY for 11 Dec 2026 (one-time check). From 12 Dec: pushing a script renders AND uploads public automatically, after the senior editor APPROVES the script (standing instruction).
- Every render also commits preview stills to `previews/YYYY-MM-DD/` for a quick visual check.
- Manual publish of an already-rendered video: 'Publish approved video' workflow (run ID + script path).
- Footage: every story/intro/outro gets `"visuals": [3 phrases]`, best first. Each phrase = 2-3 generic stock-footage words; the FIRST word is the subject and must be what the viewer should see (e.g. ['dollar money cash','dollar bills money','finance money'], ['gold bars','gold coins','silver coins'], ['european union flag','india flag','flags waving wind']). No people's names or place names except big skylines/flags. The engine only accepts a clip whose tags contain the subject word plus at least one more query word, and blocks nature/animal/crypto/etc clips. If nothing matches, the story gets a plain branded background (no unrelated footage). Check previews/YYYY-MM-DD/footage.txt after each render and fix any wrong clip.
- Footage engine rules (11 Dec 2026): the subject word must be in the clip's first 6 tags (what the clip is really about); clips showing foreign places, flags or money (Spain, Pakistan, Dubai, euro, etc.) are blocked; a phrase containing "india" only accepts clips tagged India. Write Indian phrases where it matters (e.g. "india flag", "indian rupee notes").
- Captions: every spoken sentence is shown as a bullet point and highlighted while it is read (automatic).
- Background audio: voice only, no music.


## Update from 13-14 Dec 2026 (supersedes older story length and tone rules)

- Audience: Indian viewers good with English but not hard words. Use simple English in videos and shorts.
- Pick the top 30 stories on importance alone. Never pick stories because they are related.
- Each story is a mini story of about 6 lines (about 65-95 words, about 30 seconds): line 1 sets the premise or what happened, middle lines build (why it matters, impact on companies, positive or negative, with one simple number example), last line concludes or says what to watch. Impact wording: could help / looks negative for. Never buy or sell advice.
- Strong hook: line 1 must start with the key fact, number or question, so viewers stay past the first 5 seconds. No slow warm-up.
- Titles: curiosity-driven but honest, under 70 characters. Shorts: the story headline plus | India Money Decoded.
- Each Short description links to the full video (https://youtu.be/VIDEOID) so the Short can point viewers to it.
- Shorts routine: the engine builds up to 30 shorts; shorts.yml picks the latest dated script (scripts/20*.json). If YouTube returns uploadLimitExceeded, skip the rest of that day (no backlog).
- Playlists: Daily Top 30 videos (all long videos) and Top stories shorts (all shorts).
