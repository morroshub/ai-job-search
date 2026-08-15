# /inbox — Generate the offline job inbox

Generate a self-contained HTML inbox from the canonical `job_scraper/seen_jobs.json` state.

The generator is read-only with respect to scraper and tracker state: it never mutates `seen_jobs.json` or `job_search_tracker.csv`. Browser review/hidden flags live only in localStorage.

## Arguments

- No argument: write `reports/job-inbox.html`.
- Path argument: use it as the output path.

## Run

From the repository root:

```bash
python tools/generate_inbox.py --state job_scraper/seen_jobs.json --out reports/job-inbox.html
```

Use the supplied path for `--out` when present. If the canonical state file is missing or invalid, report the error and stop; do not invent example jobs or rebuild state.

## Verify

Require exit code zero, an `OK:` line, and an existing non-empty output file. Report the output path and job count.

The resulting file must remain:

- self-contained and offline, with no CDN or server;
- safe to open directly in a browser;
- regenerated from canonical state rather than treated as a source of truth;
- neutral about country, city, language, and notification service;
- limited to HTTP(S) posting links.
