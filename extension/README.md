# Browser extension (Phase 5): JobRadar Autofill

A Chrome extension (Manifest V3) that fills job application forms on Greenhouse, Lever and
Ashby from your local JobRadar: contact details, links, resume PDF, cover letter and prepared
answers. **It never submits a form. You review every field and click Submit yourself.**

## Install (unpacked)
1. Start JobRadar: `make up`, then `make api`.
2. Open `chrome://extensions`, turn on **Developer mode**, click **Load unpacked** and pick
   this `extension/` folder.
3. Open an application page on `job-boards.greenhouse.io`, `jobs.lever.co` or
   `jobs.ashbyhq.com`. A small JobRadar panel appears in the corner: click **Fill this form**.

Filled fields get a blue outline, and the panel lists what was filled and which required
fields are left for you.

## How it works
```
application page                      extension                         your computer
┌──────────────┐  "Fill this form"  ┌────────────┐   message   ┌────────────────┐  HTTP  ┌──────────┐
│ content.js   │ ─────────────────► │  fill.js   │             │ background.js  │ ─────► │ JobRadar │
│ (the panel)  │ ◄───────────────── │ (the rules)│ ◄────────── │ service worker │ ◄───── │ API :8000│
└──────────────┘   report           └────────────┘  profile,   └────────────────┘        └──────────┘
                                                    package, resume
```
- `src/fill.js`: the rules for recognising and filling fields. No Chrome API inside, so it is
  unit-tested with jsdom (`npm test`).
- `src/content.js`: the panel, and the listener that records "applied" when **you** click the
  page's submit button (`event.isTrusted`, so a script cannot trigger it).
- `src/background.js`: the only part that talks to the API (`/api/extension/lookup`,
  `/api/resume/file`, `/api/extension/applied`).

## Safety rules (each one has a test)
| Rule | Why |
|---|---|
| Never submits and never clicks a submit button | You stay in control of what is sent |
| Never overwrites a field that already has a value | Your edits win |
| Never fills demographic questions (gender, race, veteran, disability, age) | Those are yours to answer or decline |
| Fills only what it recognises; a value is never guessed | A wrong answer is worse than an empty field |
| Talks only to `localhost` | Your resume and profile go nowhere except the form in front of you |

## Known limits
- Custom dropdowns (the searchable ones on new Greenhouse boards, used for yes/no questions,
  school and location) are not filled; the panel lists the required ones under "Needs you".
- Field recognition was checked against saved copies of real Greenhouse and Lever pages, and
  the filling rules against test forms. It has not yet been run as a loaded extension on a
  live application page.
- Permissions: `storage` (the API address) and the three job-board sites. Nothing else.
