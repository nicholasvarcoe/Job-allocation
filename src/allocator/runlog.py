"""Run log. One folder per run, plus one line per run in runs/index.jsonl.

  runs/<run_id>/input_jobs.json   the job set the rules saw
  runs/<run_id>/proposal.json     one record per job: decision, technician, every rule applied, candidates
  runs/<run_id>/proposal.html     the email as sent
  runs/<run_id>/run.json          when, source, config fingerprint, counts, email outcome

Phase 2 adds approval.json and commit.json to the same folder, keyed by the same run_id and job_id,
so proposed, approved and committed can be compared job by job.
"""
from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path
from typing import Any


def _default(o: Any):
    if isinstance(o, (datetime, date)):
        return o.isoformat()
    raise TypeError(f"Cannot serialise {type(o)}")


def _dump(path: Path, data: Any) -> None:
    path.write_text(json.dumps(data, indent=2, default=_default, ensure_ascii=False), encoding="utf-8")


def proposal_records(result: dict) -> list[dict]:
    recs = []
    for a in result["assignments"]:
        recs.append({"job_id": a["job"]["job_id"], "job_number": a["job"]["job_number"], "decision": "allocated",
                     "tech_id": a["tech_id"], "tech": a["tech"], "effort": a["effort"],
                     "priority": a["job"].get("priority"), "rules": a["applied"], "candidates": a["candidates"],
                     "carried_since": a["job"].get("carried_since"),
                     "from_status_id": a["job"]["status_id"], "approval": None, "commit": None})
    for u in result["unallocated"]:
        recs.append({"job_id": u["job"]["job_id"], "job_number": u["job"]["job_number"], "decision": "unallocated",
                     "category": u["category"], "reason": u["reason"], "priority": u["job"].get("priority"),
                     "rules": u["applied"], "from_status_id": u["job"]["status_id"]})
    for h in result["held"]:
        recs.append({"job_id": h["job"]["job_id"], "job_number": h["job"]["job_number"], "decision": "flagged",
                     "reason": h["reason"], "rules": h["applied"], "from_status_id": h["job"]["status_id"]})
    return recs


def write(log_dir: Path, run_id: str, jobs: list[dict], result: dict, html: str, run_info: dict) -> Path:
    folder = log_dir / run_id
    folder.mkdir(parents=True, exist_ok=False)
    _dump(folder / "input_jobs.json", jobs)
    _dump(folder / "proposal.json", {"run_id": run_id, "run_date": result["run_date"],
                                      "technicians": result["technicians"], "jobs": proposal_records(result)})
    (folder / "proposal.html").write_text(html, encoding="utf-8")
    _dump(folder / "run.json", run_info)
    with (log_dir / "index.jsonl").open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(run_info, default=_default, ensure_ascii=False) + "\n")
    return folder


def previous_allocations(log_dir: Path, run_date: date, run_id: str | None = None,
                         max_days: int = 4) -> tuple[dict | None, dict[str, dict]]:
    """Jobs allocated by the latest earlier run: {job_id: {tech_id, tech, carried_since}}.

    The latest run dated before run_date and no more than max_days calendar days earlier (Friday to Monday is 3).
    A re-run of the same morning (for example with --away) replaces the first, so the last one in the index counts.
    run_id picks a run by hand. Returns (run_info, allocations); (None, {}) when there is no such run.
    """
    index = log_dir / "index.jsonl"
    if not index.exists():
        return None, {}
    chosen = None
    for line in index.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        info = json.loads(line)
        if run_id:
            if info.get("run_id") == run_id:
                chosen = info
            continue
        day = date.fromisoformat(str(info.get("run_date"))[:10])
        if day < run_date and (run_date - day).days <= max_days:
            if chosen is None or day >= date.fromisoformat(str(chosen["run_date"])[:10]):
                chosen = info
    if chosen is None:
        if run_id:
            raise FileNotFoundError(f"Run {run_id} is not in {index}")
        return None, {}
    folder = log_dir / chosen["run_id"]
    doc = json.loads((folder / "proposal.json").read_text(encoding="utf-8"))
    since_default = str(chosen["run_date"])[:10]
    out = {}
    for rec in doc.get("jobs", []):
        if rec.get("decision") == "allocated":
            out[str(rec["job_id"])] = {"tech_id": rec["tech_id"], "tech": rec["tech"],
                                       "carried_since": rec.get("carried_since") or since_default}
    return chosen, out


def mark_carried(jobs: list[dict], previous: dict[str, dict]) -> int:
    """Mark the jobs in today's Queue that an earlier run allocated. Returns how many."""
    n = 0
    for job in jobs:
        prev = previous.get(str(job.get("job_id")))
        if prev:
            job.update(carried_over=True, carried_tech_id=prev["tech_id"], carried_tech=prev["tech"],
                       carried_since=prev["carried_since"])
            n += 1
    return n
