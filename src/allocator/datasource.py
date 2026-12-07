"""Data sources. Phase 1 reads exports of the read-only queries in queries/daily.

A data source returns an Extract. The engine never talks to the database itself,
so the source can change (manual export, Power BI, direct SQL) without touching the rules.
"""
from __future__ import annotations

import csv
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

# A table is recognised by its column headings, not by sheet or file name.
SIGNATURES = {
    "queue": {"JobCNTR", "CardNumber", "StatusCNTR", "LastStatusChange"},
    "prior": {"QueueJobCNTR", "PriorJobCNTR", "PriorPrimaryTech"},
    "parts": {"JobCNTR", "SaleItemCNTR", "PartCNTR"},
    "carry_over": {"TechCNTR", "CarryOverUnits"},
    "activity": {"TechCNTR", "LastActivity"},
}


@dataclass
class Extract:
    queue: list[dict[str, Any]]
    prior: list[dict[str, Any]] = field(default_factory=list)
    parts: list[dict[str, Any]] = field(default_factory=list)
    carry_over: dict[int, float] = field(default_factory=dict)
    last_activity: dict[int, Any] | None = None   # employee number -> last status change. None = extract not supplied
    as_at: datetime | None = None
    source: str = ""


def _identify(headers: list[str]) -> str | None:
    cols = {h for h in headers if h}
    # "parts" and "queue" both carry JobCNTR, so test the most specific signature first.
    for name in ("prior", "parts", "carry_over", "activity", "queue"):
        if SIGNATURES[name] <= cols:
            return name
    return None


def _rows_from_xlsx(path: Path) -> dict[str, list[dict[str, Any]]]:
    from openpyxl import load_workbook

    tables: dict[str, list[dict[str, Any]]] = {}
    wb = load_workbook(path, read_only=True, data_only=True)
    for ws in wb.worksheets:
        rows = ws.iter_rows(values_only=True)
        try:
            headers = [str(h).strip() if h is not None else "" for h in next(rows)]
        except StopIteration:
            continue
        name = _identify(headers)
        if not name:
            continue
        tables[name] = [dict(zip(headers, r)) for r in rows if any(c is not None for c in r)]
    wb.close()
    return tables


def _rows_from_dir(path: Path) -> dict[str, list[dict[str, Any]]]:
    tables: dict[str, list[dict[str, Any]]] = {}
    for f in sorted(path.iterdir()):
        if f.suffix.lower() not in (".csv", ".tsv", ".txt"):
            continue
        with f.open(newline="", encoding="utf-8-sig") as fh:
            sample = fh.read(4096)
            fh.seek(0)
            delim = "\t" if sample.count("\t") > sample.count(",") else ","
            reader = csv.DictReader(fh, delimiter=delim)
            name = _identify(list(reader.fieldnames or []))
            if name:
                tables[name] = [dict(r) for r in reader]
    return tables


class FileDataSource:
    """Reads one .xlsx workbook (one query result per sheet) or a folder of CSV/TSV files."""

    def __init__(self, path: str | Path, timezone: str = "Australia/Sydney"):
        self.path = Path(path)
        self.tz = ZoneInfo(timezone)

    def load(self) -> Extract:
        if not self.path.exists():
            raise FileNotFoundError(f"Data file not found: {self.path}")
        tables = _rows_from_dir(self.path) if self.path.is_dir() else _rows_from_xlsx(self.path)
        if "queue" not in tables:
            raise ValueError(
                f"No queue extract found in {self.path}. Expected a table with columns "
                f"{sorted(SIGNATURES['queue'])} (the result of queries/daily/1_queue.sql)."
            )
        carry = {}
        for r in tables.get("carry_over", []):
            try:
                carry[int(float(r["TechCNTR"]))] = float(r["CarryOverUnits"])
            except (TypeError, ValueError):
                continue
        activity = None
        if "activity" in tables:
            activity = {}
            for r in tables["activity"]:
                try:
                    activity[int(float(r["TechCNTR"]))] = r["LastActivity"]
                except (TypeError, ValueError):
                    continue
        as_at = datetime.fromtimestamp(self.path.stat().st_mtime, tz=self.tz)
        return Extract(
            queue=tables["queue"],
            prior=tables.get("prior", []),
            parts=tables.get("parts", []),
            carry_over=carry,
            last_activity=activity,
            as_at=as_at,
            source=f"file:{self.path.name}",
        )


class PowerBIDataSource:
    """Placeholder for the planned Power BI integration. Not built in Phase 1.

    Intended shape: run the same three extracts through the Power BI dataset that is
    already connected to Business Manager, and return an Extract exactly as FileDataSource does.
    """

    def __init__(self, **_: Any):
        pass

    def load(self) -> Extract:
        raise NotImplementedError(
            "The Power BI data source is not built yet. Use data_source.type: file for now."
        )


def make_source(cfg: dict[str, Any], timezone: str, path_override: str | None = None):
    kind = (cfg or {}).get("type", "file")
    if kind == "file":
        return FileDataSource(path_override or cfg["path"], timezone)
    if kind == "powerbi":
        return PowerBIDataSource(**cfg)
    raise ValueError(f"Unknown data_source.type '{kind}'. Use 'file' (or 'powerbi' once built).")
