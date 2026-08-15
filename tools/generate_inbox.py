#!/usr/bin/env python3
"""Generate a self-contained, read-only HTML inbox from scraper state."""

from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import sys
from pathlib import Path
from urllib.parse import urlparse


REPO = Path(__file__).resolve().parent.parent
DEFAULT_STATE = REPO / "job_scraper" / "seen_jobs.json"
DEFAULT_OUTPUT = REPO / "reports" / "job-inbox.html"

VERDICTS = {
    "strong fit": "priority",
    "good fit": "possible",
    "moderate fit": "possible",
    "weak fit": "stretch",
    "poor fit": "discard",
    "location fail": "discard",
    "priority": "priority",
    "possible": "possible",
    "stretch": "stretch",
    "discard": "discard",
}


def normalize_verdict(value: object) -> str:
    key = str(value or "").strip().lower()
    return VERDICTS.get(key, "discard")


def safe_url(value: object) -> str:
    candidate = str(value or "").strip()
    parsed = urlparse(candidate)
    return candidate if parsed.scheme in {"http", "https"} and parsed.netloc else ""


def load_jobs(state_path: Path) -> list[dict[str, object]]:
    data = json.loads(state_path.read_text(encoding="utf-8"))
    seen = data.get("seen", {})
    if not isinstance(seen, dict):
        raise ValueError("state field 'seen' must be an object")

    jobs: list[dict[str, object]] = []
    for key, raw in seen.items():
        if not isinstance(raw, dict):
            continue
        eligibility = str(
            raw.get("location_eligibility") or raw.get("rank_location") or ""
        ).upper()
        verdict = normalize_verdict(raw.get("rank_verdict"))
        if eligibility == "FAIL":
            verdict = "discard"
        score = raw.get("rank_score")
        jobs.append(
            {
                "key": str(key),
                "title": str(raw.get("title") or "Untitled role"),
                "company": str(raw.get("company") or "Unknown company"),
                "url": safe_url(raw.get("url")),
                "location": str(raw.get("location") or "Not specified"),
                "portal": str(raw.get("portal") or "Unknown source"),
                "date": str(raw.get("date") or ""),
                "status": str(raw.get("status") or ""),
                "score": score if isinstance(score, (int, float)) else None,
                "verdict": verdict,
                "notes": str(raw.get("rank_notes") or raw.get("fit_reason") or ""),
                "eligibility": eligibility,
                "eligibility_reason": str(
                    raw.get("location_eligibility_reason") or ""
                ),
            }
        )

    return sorted(
        jobs,
        key=lambda item: (
            item["score"] if isinstance(item["score"], (int, float)) else -1,
            str(item["date"]),
        ),
        reverse=True,
    )


def json_for_script(value: object) -> str:
    return (
        json.dumps(value, ensure_ascii=False, separators=(",", ":"))
        .replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
    )


def build_html(
    jobs: list[dict[str, object]], state_path: Path, output_path: Path
) -> str:
    generated = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    payload = json_for_script(jobs)
    source = html.escape(f"job_scraper/{state_path.name}", quote=True)

    document = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>AI Job Search Inbox</title>
<style>
:root { color-scheme: dark; --bg:#0f172a; --card:#1e293b; --line:#334155; --muted:#94a3b8; --accent:#60a5fa; }
* { box-sizing:border-box; }
body { margin:0 auto; max-width:1100px; padding:24px; background:var(--bg); color:#e2e8f0; font:15px/1.5 system-ui,sans-serif; }
h1 { margin:0; } .meta { color:var(--muted); margin:4px 0 20px; }
.summary,.filters { display:grid; grid-template-columns:repeat(auto-fit,minmax(150px,1fr)); gap:10px; margin:16px 0; }
.stat,.filters,.job { background:var(--card); border:1px solid var(--line); border-radius:10px; }
.stat { padding:12px; } .stat strong { display:block; font-size:24px; }
.filters { padding:12px; } label { color:var(--muted); font-size:12px; }
input,select,button,a { border-radius:6px; padding:8px; }
input,select { width:100%; background:#0f172a; color:#e2e8f0; border:1px solid var(--line); }
#jobs { display:grid; gap:12px; } .job { padding:16px; border-left:5px solid var(--line); }
.job.priority { border-left-color:#22c55e; } .job.possible { border-left-color:#3b82f6; }
.job.stretch { border-left-color:#f59e0b; } .job.discard { border-left-color:#ef4444; }
.job h2 { margin:0; font-size:18px; } .row { display:flex; flex-wrap:wrap; gap:8px 16px; color:var(--muted); }
.badge { color:#fff; font-weight:700; text-transform:uppercase; font-size:11px; }
.warning { color:#fbbf24; } .actions { display:flex; gap:8px; margin-top:12px; }
a,button { border:0; background:#2563eb; color:white; text-decoration:none; cursor:pointer; }
button.secondary { background:#475569; } .reviewed { opacity:.65; } .hidden { display:none; }
.empty { color:var(--muted); text-align:center; padding:32px; }
</style>
</head>
<body>
<header><h1>AI Job Search Inbox</h1><div class="meta">Generated __GENERATED__ · Source: <code>__SOURCE__</code></div></header>
<section class="summary" id="summary"></section>
<section class="filters">
<div><label for="filter-text">Search</label><input id="filter-text" type="search" placeholder="Role, company, location"></div>
<div><label for="filter-verdict">Verdict</label><select id="filter-verdict"><option value="">All</option><option>priority</option><option>possible</option><option>stretch</option><option>discard</option></select></div>
<div><label for="filter-score">Minimum score</label><input id="filter-score" type="number" min="0" max="100" value="0"></div>
</section>
<main id="jobs"></main><p id="empty" class="empty hidden">No jobs match the current filters.</p>
<script type="application/json" id="job-data">__PAYLOAD__</script>
<script>
const jobs = JSON.parse(document.getElementById("job-data").textContent);
const stateKey = "ai-job-search-inbox:v1";
const local = JSON.parse(localStorage.getItem(stateKey) || "{}");
const summary = document.getElementById("summary");
const list = document.getElementById("jobs");
const empty = document.getElementById("empty");
const textFilter = document.getElementById("filter-text");
const verdictFilter = document.getElementById("filter-verdict");
const scoreFilter = document.getElementById("filter-score");
function element(tag, text, className) { const node=document.createElement(tag); if(text!==undefined) node.textContent=text; if(className) node.className=className; return node; }
function save() { localStorage.setItem(stateKey, JSON.stringify(local)); }
function renderSummary() {
  const values = [["Total",jobs.length],["New",jobs.filter(j=>j.status==="new").length],["Priority",jobs.filter(j=>j.verdict==="priority").length],["Possible",jobs.filter(j=>j.verdict==="possible").length]];
  summary.replaceChildren(...values.map(([label,value])=>{ const box=element("div",undefined,"stat"); box.append(element("strong",String(value)),element("span",label)); return box; }));
}
function render() {
  const query=textFilter.value.toLowerCase(); const verdict=verdictFilter.value; const minimum=Number(scoreFilter.value||0);
  const visible=jobs.filter(job=>{ const haystack=[job.title,job.company,job.location,job.portal].join(" ").toLowerCase(); const score=typeof job.score==="number"?job.score:0; return !local[job.key]?.hidden && (!query||haystack.includes(query)) && (!verdict||job.verdict===verdict) && score>=minimum; });
  list.replaceChildren(...visible.map(job=>{
    const card=element("article",undefined,`job ${job.verdict}${local[job.key]?.reviewed?" reviewed":""}`);
    card.append(element("h2",job.title),element("div",job.company));
    const row=element("div",undefined,"row"); row.append(element("span",job.location),element("span",job.portal),element("span",job.score===null?"No score":`Score ${job.score}`),element("span",job.verdict,"badge")); card.append(row);
    if(job.eligibility && job.eligibility!=="PASS") card.append(element("p",`${job.eligibility}: ${job.eligibility_reason||"Review eligibility before applying."}`,"warning"));
    if(job.notes) card.append(element("p",job.notes));
    const actions=element("div",undefined,"actions");
    if(job.url){ const link=element("a","Open posting"); link.href=job.url; link.target="_blank"; link.rel="noopener noreferrer"; actions.append(link); }
    const review=element("button",local[job.key]?.reviewed?"Reviewed":"Mark reviewed","secondary"); review.addEventListener("click",()=>{ local[job.key]={...local[job.key],reviewed:!local[job.key]?.reviewed}; save(); render(); });
    const hide=element("button","Hide","secondary"); hide.addEventListener("click",()=>{ local[job.key]={...local[job.key],hidden:true}; save(); render(); }); actions.append(review,hide); card.append(actions); return card;
  }));
  empty.classList.toggle("hidden",visible.length!==0);
}
[textFilter,verdictFilter,scoreFilter].forEach(control=>control.addEventListener("input",render));
renderSummary(); render();
</script>
</body>
</html>
"""
    document = (
        document.replace("__GENERATED__", generated)
        .replace("__SOURCE__", source)
        .replace("__PAYLOAD__", payload)
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = output_path.with_suffix(output_path.suffix + ".tmp")
    temporary.write_text(document, encoding="utf-8")
    temporary.replace(output_path)
    return document


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", type=Path, default=DEFAULT_STATE)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args(argv)
    try:
        jobs = load_jobs(args.state)
        build_html(jobs, args.state, args.out)
    except (OSError, ValueError, json.JSONDecodeError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(f"OK: wrote {args.out} ({len(jobs)} jobs)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
