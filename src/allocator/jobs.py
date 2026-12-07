"""Turns raw Business Manager extract rows into the job records the rules work on."""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from typing import Any

from .datasource import Extract


def clean(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, str):
        v = value.strip()
        return None if v == "" or v.upper() == "NULL" else v
    return value


def to_int(value: Any) -> int | None:
    value = clean(value)
    if value is None:
        return None
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def to_float(value: Any) -> float | None:
    value = clean(value)
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def to_flag(value: Any) -> bool:
    return (to_int(value) or 0) != 0


def to_dt(value: Any) -> datetime | None:
    """Business Manager stores 'no date' as a zero date, which exports as 00:00:00 or 0000-00-00."""
    value = clean(value)
    if value is None:
        return None
    if isinstance(value, datetime):
        return value if value.year > 1900 else None
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day)
    s = str(value)
    if s.startswith("0000") or s == "00:00:00":
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d", "%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%d/%m/%Y"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    return None


def holiday_set(values: Any) -> set[date]:
    """Public holidays from settings: ISO dates (2026-12-25) or dd/mm/yyyy text."""
    out = set()
    for v in values or []:
        d = to_dt(v)
        if d:
            out.add(d.date())
    return out


def business_days_between(start: date, end: date, holidays: set[date] | None = None) -> int:
    """Working days (Mon to Fri, less public holidays) from start up to, not including, end.

    A machine that arrives Friday is on day 1 on Monday; one that arrives Monday is on day 0 that Monday.
    """
    holidays = holidays or set()
    n, d = 0, start
    while d < end:
        if d.weekday() < 5 and d not in holidays:
            n += 1
        d += timedelta(days=1)
    return n


_EMAIL = re.compile(r"<?[\w.+-]+@[\w-]+(\.[\w-]+)+>?")
_PHONE = re.compile(r"(?<![\dA-Za-z])(?:\+?61[ -]?|\(?0)[2-478]\)?(?:[ -]?\d){8}(?![\dA-Za-z])")


_CONTACT_BLOCK = re.compile(
    r"\[email\]|\[phone\]|\b(?:secondary email|e-?mail|address|phone|mobile|ph|mob|contact)\s*:|\bE:\s", re.IGNORECASE)


def redact(text: str | None) -> str | None:
    """Removes email addresses and Australian phone numbers from free text."""
    if not text:
        return text
    text = _PHONE.sub("[phone]", _EMAIL.sub("[email]", text))
    # Retailer claims often paste the customer's contact block into the fault text. Cut it off.
    block = _CONTACT_BLOCK.search(text)
    if block:
        text = text[:block.start()].rstrip(" ,;:-") + " [contact details removed]"
    return text


DEFAULT_FAMILY_PATTERN = r"^([A-Z]{2,5})\s?(\d{2,4})"


def model_family(model: Any, pattern: str | None = None) -> str | None:
    """The machine family of a model number: BES980BSS -> BES980, ECAM610.75.MB -> ECAM610. None when it has no match."""
    text = str(model or "").strip().upper()
    found = re.match(pattern or DEFAULT_FAMILY_PATTERN, text) if text else None
    return "".join(g for g in found.groups() if g) if found else None


def _id(value: Any) -> int | None:
    v = to_int(value)
    return v if v else None  # 0 means "none" in Business Manager


def _parts_status(job_row: dict, part_rows: list[dict]) -> str:
    """none_listed | in_stock | waiting. Only stocked part lines count (labour and freight do not)."""
    stocked = [p for p in part_rows if not to_flag(p.get("NonInventory"))]
    if not stocked:
        return "in_stock" if to_dt(job_row.get("DatePartsAvailable")) else "none_listed"
    for p in stocked:
        need = to_float(p.get("Quantity")) or 0
        on_hand = to_float(p.get("StockOnHand")) or 0
        ordered = _id(p.get("OrderItemCNTR")) is not None or to_flag(p.get("HasOrdered"))
        received = to_flag(p.get("Received"))
        if (ordered and not received) or (not ordered and on_hand < need):
            return "waiting"
    return "in_stock"


def build_jobs(extract: Extract, settings: dict, run_date: date) -> list[dict[str, Any]]:
    statuses = {int(k): v for k, v in settings["queue"]["statuses"].items()}
    accounts = {int(k): v for k, v in (settings.get("accounts") or {}).items()}
    extended = {int(k): v for k, v in (settings.get("extended_warranty") or {}).items()}
    aliases = {str(k).casefold(): v for k, v in (settings.get("brand_aliases") or {}).items()}
    family_pattern = (settings.get("machine_family") or {}).get("pattern")
    capacity = settings.get("capacity") or {}
    # In bench hours the effort comes from the fix-time table after the derive rules have run (engine.allocate).
    default_effort = None if capacity.get("unit") == "bench_hours" else float(capacity.get("default_effort", 1))
    holidays = holiday_set((settings.get("business") or {}).get("public_holidays"))
    scrub = redact if (settings.get("privacy") or {}).get("redact_contact_details", True) else (lambda t: t)

    prior_by_job: dict[int, list[dict]] = {}
    for r in extract.prior:
        prior_by_job.setdefault(to_int(r.get("QueueJobCNTR")) or 0, []).append(r)
    parts_by_job: dict[int, list[dict]] = {}
    for r in extract.parts:
        parts_by_job.setdefault(to_int(r.get("JobCNTR")) or 0, []).append(r)

    jobs = []
    for row in extract.queue:
        job_id = to_int(row.get("JobCNTR"))
        status_id = to_int(row.get("StatusCNTR"))
        if job_id is None or status_id not in statuses:
            continue
        entered = to_dt(row.get("LastStatusChange")) or to_dt(row.get("DateIn")) or to_dt(row.get("DateCreate"))
        manufacturer = clean(row.get("Manufacturer"))
        brand = aliases.get(manufacturer.casefold(), manufacturer) if manufacturer else None
        account_id = _id(row.get("ChargeToCNTR"))

        # Most recent completed earlier job on the same machine, with a known technician.
        prior = None
        for p in sorted(prior_by_job.get(job_id, []), key=lambda r: str(r.get("PriorDateCompleted") or ""), reverse=True):
            if to_dt(p.get("PriorDateCompleted")) and _id(p.get("PriorPrimaryTech")):
                prior = p
                break
        prior_done = to_dt(prior.get("PriorDateCompleted")) if prior else None
        parent_done = to_dt(row.get("ParentDateCompleted"))

        jobs.append({
            "job_id": job_id,
            "job_number": to_int(row.get("CardNumber")),
            "status_id": status_id,
            "status": statuses[status_id]["name"],
            "stream": statuses[status_id]["stream"],
            "created": to_dt(row.get("DateCreate")),
            "date_in": to_dt(row.get("DateIn")),
            "queue_entered": entered,
            "age_days": (run_date - entered.date()).days if entered else None,
            "business_days": business_days_between(entered.date(), run_date, holidays) if entered else None,
            "account_id": account_id,
            "account": (accounts.get(account_id) or extended.get(account_id)) if account_id else None,
            "account_group": ("manufacturer" if account_id in accounts else "extended" if account_id in extended else "other"),
            "manufacturer": manufacturer,
            "brand": brand,
            "model": clean(row.get("ModelNumber")),
            "family": model_family(row.get("ModelNumber"), family_pattern),
            "product_type_id": _id(row.get("DescriptionCNTR")),
            "warranty_class": to_int(row.get("WarrantyClassIndex")),
            "is_urgent": to_flag(row.get("IsUrgent")),
            "is_commercial": to_flag(row.get("IsCommercial")),
            "is_repeat_repair": to_flag(row.get("IsRepeatRepair")),
            "is_stopped": to_flag(row.get("IsStopped")),
            "hours": to_float(row.get("Hours")),
            "shelf_location": clean(row.get("ShelfLocation")),
            "preallocated_tech_id": _id(row.get("PrimaryAllocatedToCNTR")),
            "parent_job_number": _id(row.get("ParentCardNumber")),
            "parent_tech_id": _id(row.get("ParentPrimaryTech")),
            "parent_completed": parent_done,
            "days_since_parent": (run_date - parent_done.date()).days if parent_done else None,
            "prior_job_number": _id(prior.get("PriorCardNumber")) if prior else None,
            "prior_tech_id": _id(prior.get("PriorPrimaryTech")) if prior else None,
            "prior_completed": prior_done,
            "days_since_prior": (run_date - prior_done.date()).days if prior_done else None,
            "parts_status": _parts_status(row, parts_by_job.get(job_id, [])),
            "fault": scrub(clean(row.get("FaultSummary"))),
            "effort": default_effort,
            "site": "main",      # a derive rule moves a job to another site (rules.yaml)
            "tags": [],
        })
    return jobs
