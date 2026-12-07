"""Builds a first-draft technician roster from Business Manager job history.

Input: a workbook holding the results of queries/discovery/05_employees.sql and
06_technician_history.sql. Output: YAML for config/technicians.yaml, for Adam to correct.
The draft is evidence of who has been repairing what. It is not a statement of who should.
"""
from __future__ import annotations

import csv
import math
from collections import defaultdict
from pathlib import Path

from .jobs import clean, to_int

NES_PREFIXES = ("nes", "test-nes", "test nes")
FIELD_PREFIXES = ("otr", "b2b", "test otr", "test-otr", "meraki")


def _sheets(path: Path) -> dict[str, list[dict]]:
    from openpyxl import load_workbook

    out = {}
    wb = load_workbook(path, read_only=True, data_only=True)
    for ws in wb.worksheets:
        rows = ws.iter_rows(values_only=True)
        try:
            head = [str(h).strip() if h is not None else "" for h in next(rows)]
        except StopIteration:
            continue
        cols = set(head)
        if {"FirstName", "LastInitial", "CanLogin"} <= cols:
            out["employees"] = [dict(zip(head, r)) for r in rows]
        elif {"PrimaryAllocatedToCNTR", "Jobs", "Manufacturer"} <= cols:
            out["history"] = [dict(zip(head, r)) for r in rows]
    wb.close()
    return out


def _stream(status_name: str) -> str:
    n = (status_name or "").strip().casefold()
    if n.startswith(NES_PREFIXES):
        return "nespresso"
    if n.startswith(FIELD_PREFIXES):
        return "field"
    return "main"


def build(workbook: Path, statuses_csv: Path, queue_brands: list[str], aliases: dict[str, str],
          window_days: int = 120, min_jobs: int = 20) -> str:
    sheets = _sheets(workbook)
    if "employees" not in sheets or "history" not in sheets:
        raise ValueError("Workbook needs the employees (query 5) and technician history (query 6) results")
    with statuses_csv.open(newline="", encoding="utf-8") as fh:
        status_stream = {int(r["StatusCNTR"]): _stream(r["StatusName"]) for r in csv.DictReader(fh)}
    names = {}
    for e in sheets["employees"]:
        cid = to_int(e.get("CNTR"))
        first, last = clean(e.get("FirstName")), clean(e.get("LastInitial"))
        if cid and first:
            names[cid] = f"{first} {last}" if last else first
    alias = {k.casefold(): v for k, v in aliases.items()}

    by_tech: dict[int, dict] = defaultdict(lambda: {"total": 0, "stream": defaultdict(int), "brand": defaultdict(int)})
    for r in sheets["history"]:
        tid, jobs = to_int(r.get("PrimaryAllocatedToCNTR")), to_int(r.get("Jobs")) or 0
        if not tid:
            continue
        brand = clean(r.get("Manufacturer")) or "(no brand)"
        brand = alias.get(brand.casefold(), brand)
        stream = status_stream.get(to_int(r.get("StatusCNTR")) or 0, "main")
        d = by_tech[tid]
        d["total"] += jobs
        d["stream"][stream] += jobs
        d["brand"][brand] += jobs

    working_days = round(window_days * 5 / 7) - 1
    qb = {b.casefold() for b in queue_brands}
    lines = [
        "# DRAFT roster, generated from Business Manager job history. Adam to correct.",
        f"# Evidence: jobs created in the last {window_days} days, counted by the technician recorded on the job.",
        "# brands: level 3 = main brand, 2 = regular, 1 = occasional. Remove a brand to stop allocating it.",
        "# daily_capacity: jobs a day. Drafted from history; it includes work that did not come through Queue.",
        "# enabled: false = never allocated. Drafted false where history shows field or commercial work only.",
        "technicians:",
    ]
    for tid, d in sorted(by_tech.items(), key=lambda kv: -kv[1]["total"]):
        if d["total"] < min_jobs:
            continue
        workshop = {b: n for b, n in d["brand"].items() if b.casefold() in qb}
        workshop_total = sum(workshop.values())
        brands = {}
        for b, n in sorted(workshop.items(), key=lambda kv: -kv[1]):
            share = n / d["total"]
            if n >= 10:
                brands[b] = 3 if share >= 0.40 else 2 if share >= 0.15 else 1
        streams = ["main"] if d["stream"]["main"] >= 10 else []
        if d["stream"]["nespresso"] >= 10:
            streams.append("nespresso")
        enabled = workshop_total >= min_jobs and bool(brands) and bool(streams)
        cap = max(1, math.floor(d["total"] / working_days + 0.5))
        top = ", ".join(f"{b} {n}" for b, n in sorted(d["brand"].items(), key=lambda kv: -kv[1])[:5])
        lines += [
            f"  - id: {tid}",
            f"    name: {names.get(tid, f'Employee {tid}')}",
            f"    enabled: {'true' if enabled else 'false'}",
            f"    streams: [{', '.join(streams)}]",
            "    brands: {" + ", ".join(f"{b}: {lvl}" for b, lvl in brands.items()) + "}",
            f"    daily_capacity: {cap}",
            "    works: [mon, tue, wed, thu, fri]",
            "    leave: []            # e.g. - {from: 2026-12-21, to: 2027-01-04, note: annual leave}",
            "    excludes: []         # e.g. - {tags: {has: hard}}",
            "    queue_status_id: null  # Phase 2: this technician's personal queue status in Business Manager",
            f"    # history: {d['total']} jobs. {top}."
            f" Streams: main {d['stream']['main']}, nespresso {d['stream']['nespresso']}, field {d['stream']['field']}.",
        ]
    return "\n".join(lines) + "\n"
