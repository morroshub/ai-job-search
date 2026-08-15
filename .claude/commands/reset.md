# /reset - Preview and purge personal data

Reset personal data without removing the reusable framework. This command is
destructive: never change anything before an exact preview and explicit `RESET`.

## Step 0: Select a scope

Accept exactly one scope from `$ARGUMENTS`, or ask the user to choose:

- `profile` — clear personal facts and preferences embedded in tracked profile templates.
- `documents` — delete user-provided source and archive documents.
- `generated` — delete generated CVs, cover letters, reports, and learning plans.
- `state` — delete scraper, tracker, salary, Gmail, and Notion state.
- `all` — the union of all four scopes.

Reject unknown scopes. Do not interpret `all` as permission to remove framework
code, stock examples, fonts, or instructions.

## Step 1: Resolve and preview exact targets

Run the portable planner from the repository root:

```text
python tools/reset_personal_data.py --scope <scope> --preview --json
```

If `python` is unavailable, try `python3` or `py`. If none can run the helper,
stop without changing anything. Do not improvise deletion or profile edits.
The helper rejects symlinks, junctions, traversal, and paths outside the repository.
Show every operation from its JSON output and retain the exact `plan_id`.

### `profile`

Preview the personalized portions of:

- `CLAUDE.md` — identity, contact details, career facts, goals, and preferences.
- `.claude/skills/job-application-assistant/01-candidate-profile.md` — full file.
- `.claude/skills/job-application-assistant/02-behavioral-profile.md` — full file.
- `.claude/skills/job-application-assistant/03-writing-style.md` — full file.
- `.claude/skills/job-application-assistant/04-job-evaluation.md` — personalized
  match areas, goals, location/salary filters, and calibration only; preserve methodology.
- `.claude/skills/job-application-assistant/05-cv-templates.md` — personalized
  profile statements only; preserve template rules.
- `.claude/skills/job-application-assistant/06-cover-letter-templates.md` — full file.
- `.claude/skills/job-application-assistant/07-interview-prep.md` — STAR examples
  and candidate-specific answers only; preserve interview methodology.
- `.claude/skills/job-scraper/search-queries.md` — personal role, skill, company,
  and location queries.
- `cv/main_example.tex` — personal identity, contact, education, and experience;
  preserve the stock LaTeX structure.
- Any shipped portal `SKILL.md` whose `enabled:` value was personalized.

The helper restores these files from exact generic snapshots in
`tools/reset_templates/profile/` and changes every shipped portal to
`enabled: false`. Snapshot drift is tested in CI; do not edit snapshots during setup.

### `documents`

Preview every user file below these roots:

- `documents/cv/`
- `documents/linkedin/`
- `documents/diplomas/`
- `documents/references/`
- `documents/private/`
- `documents/applications/`
- `documents/postings/`
- `documents/interview/`

Preserve the exact tracked framework markers: `documents/README.md` and the
checked-in `.gitkeep` files directly under the documented source roots. A user
file named `README.md`, `README.txt`, or `.gitkeep` anywhere else is reset.
Preserve the directory structure itself.

### `generated`

Preview generated artifacts in:

- `cv/` — generated `main_*` source/PDF/log files, preserving `main_example.tex`
  after its profile reset and preserving stock assets.
- `cover_letters/` — generated `cover_*` source/PDF/log files, preserving
  `cover_example.tex`, `cover.cls`, and `OpenFonts/`.
- `reports/`
- `upskill/`
- Generated inbox/dashboard HTML files documented by `/inbox` or `/html-report`.

This scope is deliberately confined to the repository root. `/inbox` and
`/html-report` may write to a custom path, but the framework does not track or
retain that external path. Outputs written elsewhere (for example, a desktop
report) are outside `/reset`; the preview emits this warning and the user must
remove those files separately. Never broaden the helper to scan or delete
arbitrary locations outside the repository.

### `state`

Preview all existing state at both canonical and supported legacy locations:

- `job_search_tracker.csv`
- `salary_data.json`
- `job_scraper/seen_jobs.json`
- `job_scraper/notion_sync.json`
- legacy nested `**/job_scraper/seen_jobs.json` and
  `**/job_scraper/notion_sync.json`
- `gmail_sync/`
- any documented local Notion sync state

Preserve only exact tracked framework placeholders; README-named state files are
user data and are reset.

If no target exists, report that the scope is already clean and stop without a
confirmation prompt.

## Step 2: Require exact confirmation

After the complete preview, ask:

> This cannot be undone. Type `RESET` (all caps) to perform exactly the listed
> operations under plan `[plan_id]`, or anything else to cancel.

Continue only when the response is exactly `RESET`. Any other response means:
"Reset cancelled. Nothing was changed."

## Step 3: Execute portably

Run only the helper, substituting the confirmed plan ID:

```text
python tools/reset_personal_data.py --scope <scope> --execute --confirmation RESET --plan <plan_id> --json
```

The helper recomputes the complete plan before changing anything and aborts if a
file appeared, disappeared, or changed after preview. It descriptor-walks each
target's parent chain on POSIX and holds plus identity-checks the chain on Windows,
failing closed if a symlink, junction, or parent replacement is observed. It uses
atomic profile writes and individual file deletion without shell commands,
wildcard deletion, or recursive directory removal. Never bypass a plan-mismatch
error.

## Step 4: Verify and report

Use the helper's verified result. Report:

- each reset or deleted path;
- preserved framework files;
- targets that disappeared or changed between preview and execution;
- any residual personal-data target that could not be cleared.

Do not say the reset is complete while a selected target remains. For `all`,
explicitly verify `profile`, `documents`, `generated`, and `state` independently.
Remind the user that generated outputs outside the repository, model-provider
logs, Git history, remote repositories, email, Notion, and other external
systems are outside this local purge and must be managed separately.
