"""Renders the proposal as an HTML email. Inline styles and tables only, so Outlook shows it properly."""
from __future__ import annotations

from datetime import date, datetime
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, select_autoescape

WEEKDAY = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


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


def _job_view(entry: dict, fault_chars: int) -> dict:
    j = entry["job"]
    fault = " ".join((j.get("fault") or "").split())
    return {
        "number": j["job_number"], "queue": j["status"], "brand": j.get("brand") or "No brand",
        "model": j.get("model") or "", "account": j.get("account") or "",
        "age": j.get("age_days"), "entered": fmt_date(j.get("queue_entered")),
        "priority": fmt_num(j.get("priority", 0)), "priority_notes": _priority_notes(entry["applied"]),
        "fault": fault[:fault_chars] + ("..." if len(fault) > fault_chars else ""),
        "tags": j.get("tags") or [], "urgent": j.get("is_urgent"),
        "why": _why(entry["applied"]) if "tech" in entry else "", "reason": entry.get("reason", ""),
        "rules": ", ".join(dict.fromkeys(a["rule"] for a in entry["applied"])),
    }


def build_context(result: dict, cfg_settings: dict, meta: dict) -> dict:
    fault_chars = int((cfg_settings.get("email") or {}).get("fault_chars", 90))
    run_date: date = result["run_date"]
    by_tech: dict[int, list[dict]] = {}
    for a in result["assignments"]:
        by_tech.setdefault(a["tech_id"], []).append(_job_view(a, fault_chars))
    techs = []
    for t in result["technicians"]:
        if not t["available"]:
            continue
        used = t["carry_over"] + t["assigned_units"]
        pct = round(100 * used / t["daily_capacity"]) if t["daily_capacity"] else 0
        techs.append({**t, "used": fmt_num(used), "pct": min(pct, 100), "pct_label": pct,
                      "capacity": fmt_num(t["daily_capacity"]), "carry": fmt_num(t["carry_over"]),
                      "new": fmt_num(t["assigned_units"]), "job_list": by_tech.get(t["id"], []),
                      "stream_label": ", ".join(t["streams"])})
    techs.sort(key=lambda t: (-len(t["job_list"]), t["name"]))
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
        "unallocated_capacity": [u for u in unalloc if u["category"] == "capacity_full"],
        "unallocated_no_tech": [u for u in unalloc if u["category"] == "no_eligible_technician"],
        "held_groups": held_groups, "away": away,
        "run_id": meta.get("run_id"), "fingerprint": meta.get("fingerprint"), "source": meta.get("source"),
        "placeholder_rules": meta.get("placeholder_rules", True),
    }


def render_html(context: dict) -> str:
    env = Environment(loader=FileSystemLoader(Path(__file__).parent / "templates"),
                      autoescape=select_autoescape(["html", "j2"]), trim_blocks=True, lstrip_blocks=True)
    return env.get_template("proposal.html.j2").render(**context)


def subject(context: dict, prefix: str) -> str:
    tag = f"[{context['label'].split(':')[0].strip()}] " if context.get("label") else ""
    return (f"{tag}{prefix}: {context['day'][:3]} {context['run_date']} - "
            f"{context['allocated']} of {context['total']} jobs allocated")


def render_text(context: dict) -> str:
    lines = [f"Job allocation proposal for {context['day']} {context['run_date']}",
             f"{context['allocated']} of {context['total']} jobs allocated to {context['active_techs']} technicians.",
             f"Not allocated: {context['capacity_full']} over capacity, {context['no_tech']} with no qualified technician.",
             f"Flagged for review: {context['held']}.", "",
             "Proposal only. Nothing has been changed in Business Manager.", ""]
    for t in context["techs"]:
        if t["job_list"]:
            lines.append(f"{t['name']} ({t['used']} of {t['capacity']}): " + ", ".join(str(j["number"]) for j in t["job_list"]))
    return "\n".join(lines)
