"""Builds config/fix_times.yaml: the bench hours a Queue job is expected to use, by model and job class.

Usage:
  python analysis/fix_times.py --jobs jobs.csv --status status_history.csv

Read only: works from the history extracts (queries/history). It also prints, per technician, the figures used to
draft `pace` and `bench_share` in config/technicians.yaml. Those are set by hand, not written by this script.

Method
  Bench hours = time a job sits in 'On bench repair' or 'On bench quote' (same-day visits), for jobs that came
  through Queue or Nes-Queue.
  Hours per job = all bench hours logged in the period on jobs of that model and class, divided by the jobs of that
  model and class first put on a bench in the period. It therefore covers the whole job: the first bench day and any
  later visit (repair after a quote is accepted, return from test, parts fitted).
  Class = warranty (charged to a manufacturer account in settings.yaml), extended (an extended_warranty
  account in settings.yaml) or other.
  Per-technician figures credit the work to the technician assigned to the job, not the login, because some logins
  set the on-bench status for other people.
  A model with fewer than --min-jobs jobs falls back to its brand, then to the class average.
  Pace (printed, per technician) = bench hours logged on the technician's Queue jobs in the period, divided by the
  table's hours for the jobs they started in the period. Under 1.00 is faster than the team on the same work.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

import yaml

from bench_baseline import BENCH_QUOTE, BENCH_REPAIR, QUEUE, ROOT, load

from allocator.jobs import model_family

BENCH = (BENCH_REPAIR, BENCH_QUOTE)


def measure(jobs, seq, warranty_accounts: set[str], aliases: dict, start: date, end: date, names: dict | None = None,
            extended_accounts: set[str] | frozenset = frozenset(), family_pattern: str | None = None):
    """One record per bench visit in the period. The work is credited to the technician assigned to the job
    (when on the roster), else to the login that set the bench status."""
    names = names or {}
    visits, starts, active = [], [], defaultdict(set)
    for j, v in seq.items():
        for t, _, u in v:
            if start <= t.date() <= end and t.date().weekday() < 5:
                active[u].add(t.date())
        qi = next((i for i, (_, s, _) in enumerate(v) if s in QUEUE), None)
        job = jobs[j]
        brand = (job["Manufacturer"] or "").strip()
        key = dict(model=(job["ModelNumber"] or "").strip(), brand=aliases.get(brand, brand),
                   family=model_family(job["ModelNumber"], family_pattern) or "",
                   cls="warranty" if job["ChargeToCNTR"] in warranty_accounts
                   else "extended" if job["ChargeToCNTR"] in extended_accounts else "other")
        first = next((t for t, s, _ in v[qi + 1:] if s in BENCH), None) if qi is not None else None
        assigned = int(job.get("PrimaryAllocatedToCNTR") or 0)
        who = lambda login: assigned if assigned in names else login  # noqa: E731  the job's technician, else the login
        first_user = next((who(u) for _, s, u in v[qi + 1:] if s in BENCH), None) if qi is not None else None
        if first and start <= first.date() <= end and first.date().weekday() < 5:
            starts.append(dict(job=j, tech=first_user, **key))
        for i, (t, s, u) in enumerate(v):
            if s not in BENCH or i + 1 >= len(v):
                continue
            t2 = v[i + 1][0]
            if t2.date() != t.date() or not (start <= t.date() <= end) or t.date().weekday() >= 5:
                continue
            via_queue = qi is not None and i > qi
            visits.append(dict(job=j, tech=who(u), day=t.date(), hours=(t2 - t).total_seconds() / 3600, via_queue=via_queue,
                               first_day=via_queue and first is not None and t.date() == first.date(), **key))
    return visits, starts, active


def table(visits, starts, min_jobs: int) -> dict:
    hours, count = Counter(), Counter()
    for x in visits:
        if x["via_queue"]:
            for k in (("model", x["model"], x["cls"]), ("family", x.get("family", ""), x["cls"]),
                      ("brand", x["brand"], x["cls"]), ("class", "", x["cls"])):
                hours[k] += x["hours"]
    for s in starts:
        for k in (("model", s["model"], s["cls"]), ("family", s.get("family", ""), s["cls"]),
                  ("brand", s["brand"], s["cls"]), ("class", "", s["cls"])):
            count[k] += 1
    out = {"default": {}, "brands": defaultdict(dict), "families": defaultdict(dict), "models": defaultdict(dict)}
    for (level, name, cls), n in sorted(count.items()):
        value = round(hours[(level, name, cls)] / n, 2)
        if level == "class":
            out["default"][cls] = value
        elif n >= min_jobs and name:
            out[{"brand": "brands", "family": "families", "model": "models"}[level]][name][cls] = value
    out["brands"], out["families"], out["models"] = dict(out["brands"]), dict(out["families"]), dict(out["models"])
    return out


def expected(tbl: dict, model: str, brand: str, cls: str, family: str = "") -> float:
    return (tbl["models"].get(model, {}).get(cls) or tbl.get("families", {}).get(family, {}).get(cls)
            or tbl["brands"].get(brand, {}).get(cls)
            or tbl["default"].get(cls) or 1.0)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--jobs", required=True, type=Path)
    p.add_argument("--status", required=True, type=Path)
    p.add_argument("--config", default=ROOT / "config", type=Path)
    p.add_argument("--out", type=Path, help="default: <config>/fix_times.yaml")
    p.add_argument("--start", help="YYYY-MM-DD (default: five full weeks before the last full weekday)")
    p.add_argument("--end", help="YYYY-MM-DD")
    p.add_argument("--min-jobs", type=int, default=15)
    args = p.parse_args()

    settings = yaml.safe_load((args.config / "settings.yaml").read_text(encoding="utf-8"))
    roster = yaml.safe_load((args.config / "technicians.yaml").read_text(encoding="utf-8"))
    names = {t["id"]: t["name"] for t in roster["technicians"]}
    warranty = {str(k) for k in settings["accounts"]}
    jobs, seq = load(args.jobs, args.status)
    last = max(t for v in seq.values() for t, _, _ in v if t.year < 2100).date()
    end = datetime.strptime(args.end, "%Y-%m-%d").date() if args.end else last - timedelta(days=1)
    while end.weekday() >= 5:
        end -= timedelta(days=1)
    start = (datetime.strptime(args.start, "%Y-%m-%d").date() if args.start
             else end - timedelta(days=end.weekday())
             - timedelta(weeks=int((settings.get("machine_family") or {}).get("experience_weeks", 5)) - 1))

    extended = {str(k) for k in settings.get("extended_warranty") or {}}
    fam_cfg = settings.get("machine_family") or {}
    visits, starts, active = measure(jobs, seq, warranty, settings.get("brand_aliases") or {}, start, end, names, extended,
                                     fam_cfg.get("pattern"))
    tbl = table(visits, starts, args.min_jobs)
    days = sum(1 for i in range((end - start).days + 1) if (start + timedelta(days=i)).weekday() < 5)
    queue_hours = sum(x["hours"] for x in visits if x["via_queue"])
    doc = {"basis": {"period": f"{start:%d/%m/%Y} to {end:%d/%m/%Y}", "working_days": days, "jobs_started": len(starts),
                     "bench_hours": round(queue_hours, 1), "min_jobs_per_model": args.min_jobs}, **tbl}
    out = args.out or args.config / "fix_times.yaml"
    head = ("# Bench hours a Queue job is expected to use over its whole life, by model and job class.\n"
            "# GENERATED by analysis/fix_times.py from Business Manager status history. Regenerate; do not edit by hand.\n"
            "# Lookup order: model, then machine family, then brand, then default. Class: warranty (manufacturer account), extended (extended warranty account) or other.\n")
    out.write_text(head + yaml.safe_dump(doc, sort_keys=False, allow_unicode=True), encoding="utf-8")
    print(f"{out}: {len(tbl['models'])} models, {len(tbl['brands'])} brands, default {tbl['default']}, "
          f"{len(starts)} jobs, {queue_hours / len(starts):.2f} hours a job on average")

    # Per technician: figures behind `pace` and `bench_share` in the roster.
    # pace = bench hours logged on the technician's Queue jobs / the table's hours for the jobs they started.
    # At pace 1.00 the table reproduces the technician's own starts per bench hour.
    act, exp, n = Counter(), Counter(), Counter()
    for x in visits:
        if x["via_queue"]:
            act[x["tech"]] += x["hours"]
    for s in starts:
        exp[s["tech"]] += expected(tbl, s["model"], s["brand"], s["cls"], s.get("family", ""))
        n[s["tech"]] += 1
    bench, nonq, bench_days = Counter(), Counter(), defaultdict(set)
    for x in visits:
        bench[x["tech"]] += x["hours"]
        bench_days[x["tech"]].add(x["day"])
        if not x["via_queue"]:
            nonq[x["tech"]] += x["hours"]
    print(f"\n{'Technician':12} {'days active':>11} {'bench days':>10} {'bench h/day':>11} {'not Queue':>9} "
          f"{'jobs started':>12} {'pace':>5}")
    for u in sorted(set(bench) | {t for t in names if active.get(t)}, key=lambda u: -bench[u]):
        if u not in names:
            continue
        d = len(bench_days[u])
        print(f"{names[u]:12} {len(active.get(u, ())):>11} {d:>10} {bench[u] / d if d else 0:>11.1f} "
              f"{nonq[u] / bench[u] if bench[u] else 0:>9.0%} {n[u]:>12} {act[u] / exp[u] if exp[u] else 0:>5.2f}")

    # Machine families each technician repaired in the period: the "families" list in the roster.
    min_jobs = int(fam_cfg.get("experience_min_jobs", 5))
    done = defaultdict(Counter)
    for s in starts:
        if s.get("family"):
            done[s["tech"]][s["family"]] += 1
    print(f"\nfamilies (machine families with {min_jobs} or more jobs started in the period), for technicians.yaml:")
    for u in sorted(done, key=lambda u: -sum(done[u].values())):
        fams = [f for f, c in done[u].most_common() if c >= min_jobs]
        if u in names and fams:
            print(f"  {names[u]:12} families: [{', '.join(fams)}]")


if __name__ == "__main__":
    main()
