"""Renders the proposal as an HTML email. Inline styles and tables only, so Outlook shows it properly."""
from __future__ import annotations

from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, select_autoescape

from .jobs import holiday_set, to_dt

WEEKDAY = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def _as_date(value: Any) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def fmt_date(value: date | datetime | None) -> str:
    return value.strftime("%d/%m/%Y") if value else ""


def fmt_datetime(value: datetime | None) -> str:
    if not value:
        return ""
    hour = value.strftime("%I").lstrip("0") or "12"
    return f"{value.strftime('%d/%m/%Y')} {hour}:{value.strftime('%M')}{value.strftime('%p').lower()}"


def fmt_num(value: Any) -> str:
    try:
        return f"{float(value):g}"
    except (TypeError, ValueError):
        return ""


def _why(applied: list[dict]) -> str:
    pinned = [a["note"] for a in applied if a.get("decisive") and a["area"] == "continuity"]
    if pinned:
        return pinned[0]
    notes = [a["note"] for a in applied if a["area"] == "continuity" and not a.get("decisive")]  # pin not honoured
    decisive = [a["note"] for a in applied if a.get("decisive") and "score" in a]
    if not decisive:
        scored = sorted((a for a in applied if "score" in a and a["score"] > 0), key=lambda a: -a["score"])
        decisive = [a["note"] for a in scored[:2]]
    return "; ".join(notes + decisive) or "Only eligible technician with capacity"


def _priority_notes(applied: list[dict]) -> str:
    return ", ".join(a["note"] for a in applied if a["area"] == "priority" and "points" in a)


def _tat_marker(tat: dict | None) -> str:
    if not tat:
        return ""
    if tat["status"] == "overdue":
        return "TAT OVERDUE"
    if tat["status"] == "due":
        return "TAT DUE"
    if tat["status"] == "at_risk":
        return f"TAT {tat['days_left']:g} DAY" + ("" if tat["days_left"] == 1 else "S")
    return ""


def _tat_summary(result: dict) -> dict | None:
    """Warranty turnaround position across the jobs the rules could allocate (flagged jobs left out)."""
    rows = [(e["job"]["tat"], True) for e in result["assignments"] if e["job"].get("tat")]
    rows += [(e["job"]["tat"], False) for e in result["unallocated"] if e["job"].get("tat")]
    if not rows:
        return None
    pressing = [(t, placed) for t, placed in rows if t["status"] in ("overdue", "due", "at_risk")]
    targets = sorted({t["target_days"] for t, _ in rows})
    return {
        "jobs": len(rows), "allocated": sum(1 for _, placed in rows if placed),
        "overdue": sum(1 for t, _ in rows if t["status"] == "overdue"),
        "due": sum(1 for t, _ in rows if t["status"] == "due"),
        "at_risk": sum(1 for t, _ in rows if t["status"] == "at_risk"),
        "pressing": len(pressing), "pressing_allocated": sum(1 for _, placed in pressing if placed),
        "target": " or ".join(f"{x:g}" for x in targets),
        "unit": "business days" if rows[0][0]["day_count"] == "business" else "days",
        "scope": rows[0][0].get("scope", "Warranty"),
    }


SITES = {"main": "Main workshop", "nespresso": "Nespresso factory"}


def site_name(site: str | None) -> str:
    return SITES.get(site or "main", str(site).capitalize())


JOB_KINDS = (("warranty", "Manufacturer warranty"), ("extended_warranty", "Extended warranty"),
             ("other", "Customer-paid and other"))


def _job_kind(job: dict) -> str:
    tags = job.get("tags") or []
    return next((tag for tag, _ in JOB_KINDS if tag in tags), "other")


def _bench_summary(result: dict, capacity_cfg: dict) -> dict | None:
    """Bench hours the Queue needs against bench hours rostered. Only when capacity is counted in bench hours."""
    if result.get("unit") != "bench_hours":
        return None
    day = float(capacity_cfg.get("paid_hours", 7.6)) * float(capacity_cfg.get("target_share", 0.85))
    here = [t for t in result["technicians"] if t["available"]]
    needed = sum(float(e["job"].get("effort") or 0) for e in result["assignments"] + result["unallocated"])
    rostered = sum(t["daily_capacity"] for t in here)
    planned = sum(t["carry_over"] + t["assigned_units"] + t.get("queue_units", 0) for t in here)
    sites = []
    for site in sorted({t.get("site", "main") for t in here} | {e["job"].get("site") or "main" for e in
                                                                result["assignments"] + result["unallocated"]}):
        staff = [t for t in here if t.get("site", "main") == site]
        need = sum(float(e["job"].get("effort") or 0) for e in result["assignments"] + result["unallocated"]
                   if (e["job"].get("site") or "main") == site)
        have = sum(t["daily_capacity"] for t in staff)
        sites.append({"name": site_name(site), "technicians": len(staff), "needed": f"{need:.1f}", "rostered": f"{have:.1f}",
                      "jobs": sum(1 for e in result["assignments"] + result["unallocated"] if (e["job"].get("site") or "main") == site),
                      "allocated": sum(1 for e in result["assignments"] if (e["job"].get("site") or "main") == site),
                      "planned": f"{sum(t['carry_over'] + t['assigned_units'] + t.get('queue_units', 0) for t in staff):.1f}",
                      "short": need > have, "gap": f"{abs(need - have):.1f}",
                      "equivalent": f"{need / day:.1f}" if day else ""})
    kinds = []
    for tag, label in JOB_KINDS:
        of_kind = lambda e: _job_kind(e["job"]) == tag  # noqa: E731
        pool = [e for e in result["assignments"] + result["unallocated"] if of_kind(e)]
        if pool:
            kinds.append({"name": label, "jobs": len(pool),
                          "needed": f"{sum(float(e['job'].get('effort') or 0) for e in pool):.1f}",
                          "allocated": sum(1 for e in result["assignments"] if of_kind(e))})
    return {
        "sites": sites, "kinds": kinds,
        "needed": f"{needed:.1f}", "rostered": f"{rostered:.1f}", "planned": f"{planned:.1f}",
        "technicians": len(here), "full_time_equivalent": f"{needed / day:.1f}" if day else "",
        "rostered_equivalent": f"{rostered / day:.1f}" if day else "",
        "planned_pct": round(100 * planned / rostered) if rostered else 0,
        "short": needed > rostered, "gap": f"{abs(needed - rostered):.1f}",
        "paid_hours": f"{float(capacity_cfg.get('paid_hours', 7.6)):g}",
        "target_pct": round(100 * float(capacity_cfg.get("target_share", 0.85))), "day": f"{day:.1f}",
    }


def _attendance(tech_id: int, last_activity: dict | None, run_date: date, holidays: set,
                works: list[str] | None = None) -> dict:
    """Last day a status change was made under the technician's login, and whether to check they are in.

    'check' = no activity on the technician's last working day before the run (their own working days, less
    public holidays). The run cannot see today's attendance.
    """
    works = works or [d[:3].lower() for d in WEEKDAY[:5]]
    if last_activity is None:
        return {"last_active": "", "check": False, "note": ""}
    seen = to_dt(last_activity.get(tech_id))
    if not seen:
        return {"last_active": "None in 14 days", "check": True, "note": "no activity in the last 14 days"}
    day = seen.date()
    missed, d = 0, day + timedelta(days=1)
    while d < run_date:
        if WEEKDAY[d.weekday()][:3].lower() in works and d not in holidays:
            missed += 1
        d += timedelta(days=1)
    label = f"{WEEKDAY[day.weekday()][:3]} {fmt_date(day)}"
    return {"last_active": label, "check": missed > 0,
            "note": f"no activity since {label}" if missed > 0 else ""}


def _job_view(entry: dict, fault_chars: int) -> dict:
    j = entry["job"]
    fault = " ".join((j.get("fault") or "").split())
    return {
        "hours": f"{float(j['effort']):.1f}" if j.get("effort_basis") else "",
        "number": j["job_number"], "queue": j["status"], "brand": j.get("brand") or "No brand",
        "model": j.get("model") or "", "account": j.get("account") or "",
        "age": j.get("age_days"), "entered": fmt_date(j.get("queue_entered")),
        "priority": fmt_num(j.get("priority", 0)), "priority_notes": _priority_notes(entry["applied"]),
        "fault": fault[:fault_chars] + ("..." if len(fault) > fault_chars else ""),
        "tags": j.get("tags") or [], "urgent": j.get("is_urgent") and "extended_warranty" not in (j.get("tags") or []),
        "carried": f"CARRIED OVER from {fmt_date(_as_date(j['carried_since']))}" if j.get("carried_since") else "",
        "tat": _tat_marker(j.get("tat")), "tat_status": (j.get("tat") or {}).get("status"),
        "why": _why(entry["applied"]) if "tech" in entry else "", "reason": entry.get("reason", ""),
        "rules": ", ".join(dict.fromkeys(a["rule"] for a in entry["applied"])),
    }


def total_jobs(result: dict) -> int:
    return len(result["assignments"]) + len(result["unallocated"]) + len(result["held"])


def build_context(result: dict, cfg_settings: dict, meta: dict) -> dict:
    fault_chars = int((cfg_settings.get("email") or {}).get("fault_chars", 90))
    run_date: date = result["run_date"]
    hours_mode = result.get("unit") == "bench_hours"
    num = (lambda x: f"{float(x):.1f}") if hours_mode else fmt_num
    holidays = holiday_set((cfg_settings.get("business") or {}).get("public_holidays"))
    last_activity = meta.get("last_activity")
    by_tech: dict[int, list[dict]] = {}
    for a in result["assignments"]:
        by_tech.setdefault(a["tech_id"], []).append(_job_view(a, fault_chars))
    left_by_tech: dict[int, list[dict]] = {}
    for u in result["unallocated"]:
        if u["category"] == "left_for_queue_worker":
            left_by_tech.setdefault(u["left_for_id"], []).append(_job_view(u, fault_chars))
    carried = [a for a in result["assignments"] if a["job"].get("carried_since")]
    carried_out = [u for u in result["unallocated"] if u["job"].get("carried_since")]
    techs = []
    for t in result["technicians"]:
        if not t["available"]:
            continue
        used = t["carry_over"] + t["assigned_units"] + t.get("queue_units", 0)
        pct = round(100 * used / t["daily_capacity"]) if t["daily_capacity"] else 0
        techs.append({**t, **_attendance(t["id"], last_activity, run_date, holidays, t.get("works")),
                      "used": num(used), "pct": min(pct, 100), "pct_label": pct,
                      "capacity": num(t["daily_capacity"]), "carry": num(t["carry_over"]),
                      "new": num(t["assigned_units"]), "job_list": by_tech.get(t["id"], []),
                      "queue_list": left_by_tech.get(t["id"], []),
                      "carried_count": sum(1 for a in carried if a["tech_id"] == t["id"]),
                      "job_count": len(by_tech.get(t["id"], [])) + len(left_by_tech.get(t["id"], [])),
                      "stream_label": ", ".join(t["streams"]), "site_label": " and ".join(site_name(s) for s in [t.get("site"), *(t.get("also_sites") or [])])})
    techs.sort(key=lambda t: (t.get("site", "main"), -t["job_count"], t["name"]))
    queue_workers = [t for t in techs if t.get("from_queue")]
    left = sum(len(t["queue_list"]) for t in queue_workers)
    tiles = [(total_jobs(result), "Jobs in Queue", "Queue and Nes-Queue"),
             (len(result["assignments"]), "Allocated", f"to {sum(1 for t in techs if t['job_list'])} technicians")]
    if carried or carried_out:
        tiles.append((len(carried) + len(carried_out), "Carried over",
                      f"allocated earlier, still in Queue; {len(carried)} allocated again today"))
    if queue_workers:
        tiles.append((left, "Left for " + " and ".join(t["name"] for t in queue_workers), "works from the Queue"))
    unalloc = [_job_view(u, fault_chars) | {"category": u["category"]} for u in result["unallocated"]]
    held_groups: dict[str, list[dict]] = {}
    for h in result["held"]:
        held_groups.setdefault(h["reason"], []).append(_job_view(h, fault_chars))
    away = [t for t in result["technicians"] if not t["available"] and t["unavailable_reason"] != "not enabled in roster"]
    total = len(result["assignments"]) + len(result["unallocated"]) + len(result["held"])
    return {
        "business": cfg_settings.get("business", {}).get("name", ""),
        "day": WEEKDAY[run_date.weekday()], "run_date": fmt_date(run_date),
        "as_at": fmt_datetime(meta.get("as_at")), "label": meta.get("label"),
        "total": total, "allocated": len(result["assignments"]),
        "capacity_full": sum(1 for u in unalloc if u["category"] == "capacity_full"),
        "no_tech": sum(1 for u in unalloc if u["category"] == "no_eligible_technician"),
        "held": len(result["held"]),
        "techs": techs, "active_techs": sum(1 for t in techs if t["job_list"]),
        "queue_workers": queue_workers, "left_for_queue": left,
        "tiles": tiles + [
            (sum(1 for u in unalloc if u["category"] == "capacity_full"), "Over capacity", "stay in Queue today"),
            (sum(1 for u in unalloc if u["category"] == "no_eligible_technician"), "No qualified technician", "need a decision"),
            (len(result["held"]), "Flagged", "review before allocating")],
        "unallocated_capacity": [u for u in unalloc if u["category"] == "capacity_full"],
        "unallocated_no_tech": [u for u in unalloc if u["category"] == "no_eligible_technician"],
        "held_groups": held_groups, "away": away,
        "tat": _tat_summary(result),
        "carried": len(carried), "carried_out": len(carried_out),
        "has_activity": last_activity is not None,
        "to_check": [t for t in techs if t["check"]],
        "hours_mode": hours_mode, "bench": _bench_summary(result, cfg_settings.get("capacity") or {}),
        "run_id": meta.get("run_id"), "fingerprint": meta.get("fingerprint"), "source": meta.get("source"),
        "placeholder_rules": meta.get("placeholder_rules", True),
    }


def render_html(context: dict) -> str:
    env = Environment(loader=FileSystemLoader(Path(__file__).parent / "templates"),
                      autoescape=select_autoescape(["html", "j2"]), trim_blocks=True, lstrip_blocks=True)
    return env.get_template("proposal.html.j2").render(**context)


def render_plain(context: dict) -> str:
    """The same proposal with no styling: headings, paragraphs and lists only.

    For mail systems that strip styling and tables, such as the Outlook connector."""
    env = Environment(loader=FileSystemLoader(Path(__file__).parent / "templates"),
                      autoescape=select_autoescape(["html", "j2"]), trim_blocks=True, lstrip_blocks=True)
    return env.get_template("proposal_plain.html.j2").render(**context)


def subject(context: dict, prefix: str) -> str:
    tag = f"[{context['label'].split(':')[0].strip()}] " if context.get("label") else ""
    left = (f", {context['left_for_queue']} left for " + " and ".join(t["name"] for t in context["queue_workers"])
            if context.get("queue_workers") else "")
    return (f"{tag}{prefix}: {context['day'][:3]} {context['run_date']} - "
            f"{context['allocated']} of {context['total']} jobs allocated{left}")


def render_text(context: dict) -> str:
    lines = [f"Job allocation proposal for {context['day']} {context['run_date']}",
             f"{context['allocated']} of {context['total']} jobs allocated to {context['active_techs']} technicians.",
             f"Not allocated: {context['capacity_full']} over capacity, {context['no_tech']} with no qualified technician.",
             f"Flagged for review: {context['held']}.",
             *([f"Carried over from an earlier proposal: {context['carried'] + context['carried_out']} job(s), "
                f"{context['carried']} allocated again today."] if context['carried'] + context['carried_out'] else []),
             *([f"{context['tat']['scope']} turnaround: {context['tat']['pressing']} job(s) at or near the target, "
                f"{context['tat']['pressing_allocated']} allocated today."] if context.get("tat") else []), "",
             *([f"Bench hours: the Queue needs {context['bench']['needed']}; {context['bench']['technicians']} technicians "
                f"are rostered with {context['bench']['rostered']}; {context['bench']['planned']} planned."]
               if context.get("bench") else []),
             *(["Check attendance: " + "; ".join(f"{t['name']} ({t['note']})" for t in context["to_check"]) + "."]
               if context.get("to_check") else []),
             "Reply with anyone who is away today and the proposal will be re-run without them.",
             "Proposal only. Nothing has been changed in Business Manager.", ""]
    unit = " bench hours" if context.get("hours_mode") else ""
    for t in context["techs"]:
        if t["job_list"]:
            lines.append(f"{t['name']} ({t['used']} of {t['capacity']}{unit}): "
                         + ", ".join(str(j["number"]) for j in t["job_list"]))
        if t.get("queue_list"):
            lines.append(f"{t['name']} works from the Queue. Left for {t['name']}: "
                         + ", ".join(str(j["number"]) for j in t["queue_list"]))
    return "\n".join(lines)
