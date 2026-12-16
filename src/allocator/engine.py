"""Rules engine. Rule *types* live here; rule *instances and their settings* live in config/rules.yaml.

Order of work for one run:
  1. derive      set attributes and tags on each job
  2. hold        jobs that must not be allocated go to the flagged list with a reason
  3. priority    points per job; jobs are placed highest first
  4. eligibility hard filters on (job, technician)
  5. pin         direct assignment (already allocated, rework continuity)
  6. score       soft preferences that choose between eligible technicians
Every decision records the rules that drove it.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

from .conditions import is_blank, matches

AREAS = {"skills_brand", "priority", "parts", "capacity", "continuity", "balance", "data_quality", "other"}
WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


class ConfigError(ValueError):
    pass


@dataclass
class Tech:
    id: int
    name: str
    enabled: bool = True
    streams: list[str] = field(default_factory=list)
    brands: dict[str, int] = field(default_factory=dict)
    daily_capacity: float = 0
    works: list[str] = field(default_factory=lambda: WEEKDAYS[:5])
    leave: list[dict] = field(default_factory=list)
    excludes: list[dict] = field(default_factory=list)
    queue_status_id: int | None = None  # Phase 2: this technician's personal queue status
    bench_share: float = 1.0            # share of the paid day planned for Queue jobs on a bench (bench_hours unit)
    pace: float = 1.0                   # bench time against the team for the same work; under 1 is faster
    from_queue: bool = False            # works from what is left in Queue; gets no jobs by score, only pinned ones
    site: str = "main"                  # where the technician works; a job goes only to technicians at its site
    also_sites: list[str] = field(default_factory=list)  # other sites this technician also takes jobs from
    families: list[str] = field(default_factory=list)   # machine families the technician has repaired recently
    # run state
    carry_over: float = 0
    assigned_units: float = 0
    assigned: list[dict] = field(default_factory=list)
    queue_units: float = 0              # work left in Queue that fits this from_queue technician's day
    later: list[dict] = field(default_factory=list)   # jobs still to be placed that this technician could take today
    queue_jobs: int = 0

    @property
    def remaining(self) -> float:
        return self.daily_capacity - self.carry_over - self.assigned_units

    @property
    def utilisation(self) -> float:
        return (self.carry_over + self.assigned_units) / self.daily_capacity if self.daily_capacity else 1.0

    def effort_for(self, job: dict) -> float:
        """Capacity units this job uses for this technician: the job's effort, scaled by the technician's pace."""
        return float(job.get("effort") or 1) * self.pace

    def brand_level(self, brand: str | None) -> int:
        if brand is None:
            return 0
        for key, level in self.brands.items():
            if str(key).casefold() == brand.casefold():
                return int(level)
        return int(self.brands.get("*", 0))


UNITS = ("jobs", "bench_hours")
EPS = 1e-9          # hours are fractions; this keeps rounding from refusing a job that fits exactly


def bench_day_hours(capacity: dict | None) -> float:
    """Bench hours planned for a full-time bench technician: paid hours x target share on a bench."""
    c = capacity or {}
    return float(c.get("paid_hours", 7.6)) * float(c.get("target_share", 0.85))


def load_techs(doc: dict, capacity: dict | None = None) -> list[Tech]:
    """capacity is the 'capacity' block of settings.yaml. With unit bench_hours, daily capacity is
    paid_hours x target_share x the technician's bench_share, and pace applies. With unit jobs, daily_capacity is used."""
    unit = (capacity or {}).get("unit", "jobs")
    if unit not in UNITS:
        raise ConfigError(f"settings.yaml: capacity.unit must be one of {list(UNITS)}, not '{unit}'")
    hours_mode, day_hours = unit == "bench_hours", bench_day_hours(capacity)
    techs, seen = [], set()
    for t in (doc or {}).get("technicians", []):
        if "id" not in t or "name" not in t:
            raise ConfigError("Every technician needs an id and a name")
        if t["id"] in seen:
            raise ConfigError(f"Technician id {t['id']} appears twice")
        seen.add(t["id"])
        works = [str(d).lower()[:3] for d in t.get("works", WEEKDAYS[:5])]
        bad = [d for d in works if d not in WEEKDAYS]
        if bad:
            raise ConfigError(f"{t['name']}: unknown working day(s) {bad}")
        share, pace = float(t.get("bench_share", 1.0)), float(t.get("pace", 1.0))
        if not 0 <= share <= 1:
            raise ConfigError(f"{t['name']}: bench_share must be between 0 and 1")
        if pace <= 0:
            raise ConfigError(f"{t['name']}: pace must be above 0")
        hours = t.get("bench_hours")        # optional: this person's bench hours a day, in place of the formula
        if hours is None and t.get("paid_hours") is not None:   # optional: a longer or shorter paid day than the standard
            hours = float(t["paid_hours"]) * float((capacity or {}).get("target_share", 0.85)) * share
        if hours is not None and float(hours) < 0:
            raise ConfigError(f"{t['name']}: bench_hours cannot be negative")
        techs.append(Tech(
            id=int(t["id"]), name=str(t["name"]), enabled=bool(t.get("enabled", True)),
            streams=list(t.get("streams") or []), brands=dict(t.get("brands") or {}),
            daily_capacity=(round(float(hours) if hours is not None else day_hours * share, 2) if hours_mode
                            else float(t.get("daily_capacity") or 0)),
            works=works, leave=list(t.get("leave") or []), excludes=list(t.get("excludes") or []),
            queue_status_id=t.get("queue_status_id"), bench_share=share, pace=pace if hours_mode else 1.0,
            from_queue=bool(t.get("works_from_queue", False)), site=str(t.get("site", "main")),
            also_sites=[str(s) for s in (t.get("also_sites") or [])],
            families=[str(f).upper() for f in (t.get("families") or [])],
        ))
    return techs


def _as_date(value: Any) -> date | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    for fmt in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(str(value), fmt).date()
        except ValueError:
            continue
    raise ConfigError(f"Cannot read date '{value}'. Use YYYY-MM-DD or DD/MM/YYYY.")


def availability(tech: Tech, run_date: date) -> str | None:
    """None when available; otherwise the reason the technician is not available today."""
    if not tech.enabled:
        return "not enabled in roster"
    if WEEKDAYS[run_date.weekday()] not in tech.works:
        return "does not work this day"
    for period in tech.leave:
        start = _as_date(period.get("from"))
        end = _as_date(period.get("to")) or start
        if start and start <= run_date <= end:
            return f"away ({period.get('note', 'leave')})"
    if tech.daily_capacity <= 0:
        return "no daily capacity set"
    return None


def match_techs(text: str, techs: list[Tech]) -> dict[int, str]:
    """Turns 'Jeff N, Saud' (names, first names or employee numbers, comma separated) into {id: reason}.

    A first name must point to one enabled technician; otherwise the full roster name is needed.
    """
    out = {}
    pool = [t for t in techs if t.enabled]
    for raw in (x.strip() for x in (text or "").split(",")):
        if not raw:
            continue
        key = raw.casefold()
        hits = [t for t in pool if str(t.id) == key or t.name.casefold() == key]
        if not hits:
            hits = [t for t in pool if t.name.casefold().split()[0] == key or t.name.casefold().startswith(key + " ")]
        if len(hits) != 1:
            names = ", ".join(t.name for t in (hits or pool))
            raise ConfigError(f"Away list: '{raw}' matches {'more than one' if hits else 'no'} technician. Use one of: {names}")
        out[hits[0].id] = "reported away today"
    return out


def _rules(doc: dict, section: str) -> list[dict]:
    out = []
    for r in (doc or {}).get(section) or []:
        if "id" not in r:
            raise ConfigError(f"A rule in '{section}' has no id")
        area = r.get("area", "other")
        if area not in AREAS:
            raise ConfigError(f"Rule {r['id']}: unknown area '{area}'. Use one of {sorted(AREAS)}")
        if r.get("enabled", True):
            out.append(r)
    return out


def _applied(rule: dict, note: str, **extra: Any) -> dict:
    return {"rule": rule["id"], "area": rule.get("area", "other"), "note": note, **extra}


# ---------------------------------------------------------------- job-level stages

def apply_derive(job: dict, rules: list[dict]) -> list[dict]:
    applied = []
    for r in rules:
        if matches(r.get("when"), job):
            for k, v in (r.get("set") or {}).items():
                job[k] = v
            for tag in r.get("add_tags") or []:
                if tag not in job["tags"]:
                    job["tags"].append(tag)
            applied.append(_applied(r, r.get("note") or r.get("description") or r["id"]))
    return applied


def apply_hold(job: dict, rules: list[dict]) -> list[dict]:
    return [_applied(r, r.get("reason") or r.get("description") or r["id"])
            for r in rules if matches(r.get("when"), job)]


def apply_priority(job: dict, rules: list[dict]) -> tuple[float, list[dict]]:
    total, applied = 0.0, []
    for r in rules:
        if not matches(r.get("when"), job):
            continue
        note = r.get("note") or r.get("description") or r["id"]
        if r.get("type") == "per_unit":
            value = job.get(r["field"])
            if is_blank(value):
                continue
            pts = min(float(value) * float(r["points_per_unit"]), float(r.get("max_points", 1e9)))
        elif r.get("type") == "turnaround":
            tat = _turnaround(r, job)
            if tat is None:
                continue
            pts = tat.pop("points")
            job["tat"] = tat
            for tag in ("tat_at_risk", "tat_overdue"):
                if tag in job["tags"]:
                    job["tags"].remove(tag)
            if tat["status"] in ("overdue", "due", "at_risk"):
                job["tags"].append("tat_overdue" if tat["status"] == "overdue" else "tat_at_risk")
            note = f"{note}: {tat['label']}"
        else:
            pts = float(r.get("points", 0))
        if pts:
            total += pts
            applied.append(_applied(r, note, points=round(pts, 2)))
    return total, applied


def _turnaround(rule: dict, job: dict) -> dict | None:
    """Points that rise from base_points on arrival to max_points at the turnaround target.

    Days are counted from the day the job entered Queue (the day the machine arrived).
    """
    business = rule.get("day_count", "business") == "business"
    used = job.get("business_days" if business else "age_days")
    if is_blank(used):
        return None
    target = float((rule.get("targets_by_account") or {}).get(job.get("account"), rule["target_days"]))
    base, top = float(rule.get("base_points", 0)), float(rule["max_points"])
    used = float(used)
    left = target - used
    pts = top if target <= 0 else base + (top - base) * min(1.0, max(0.0, used / target))
    unit = "business day" if business else "day"
    plural = lambda n: f"{n:g} {unit}{'' if n == 1 else 's'}"  # noqa: E731
    if left < 0:
        status, label = "overdue", f"{plural(-left)} over the {target:g}-day target"
    elif left == 0:
        status, label = "due", f"due today (day {target:g} of {target:g})"
    else:
        status = "at_risk" if left <= float(rule.get("at_risk_days_left", 1)) else "on_track"
        label = f"{plural(left)} left of {target:g}"
    return {"rule": rule["id"], "target_days": target, "days_used": used, "days_left": left,
            "day_count": "business" if business else "calendar", "status": status, "label": label, "points": pts,
            "scope": rule.get("scope", "Warranty")}


# ---------------------------------------------------------------- technician-level rule types

def _elig_stream(rule, job, tech):
    return job["stream"] in tech.streams, f"not set up for the {job['stream']} stream"


def _elig_brand(rule, job, tech):
    if job.get("brand") is None:
        ok = rule.get("unknown_brand", "allow") == "allow"
        return ok, "job has no brand recorded"
    return tech.brand_level(job["brand"]) >= int(rule.get("min_level", 1)), f"{job['brand']} not in brand skills"


def _elig_excludes(rule, job, tech):
    return not any(matches(c, job) for c in tech.excludes), "technician exclusion applies"


def _elig_site(rule, job, tech):
    site = job.get("site") or "main"
    return site == tech.site or site in tech.also_sites, f"job is done at the {site} site"


ELIGIBILITY_TYPES = {"stream_skill": _elig_stream, "brand_skill": _elig_brand, "tech_excludes": _elig_excludes,
                     "site_match": _elig_site}


def _pin_preallocated(rule, job):
    tid = job.get("preallocated_tech_id")
    return (tid, "already allocated in Business Manager") if tid else (None, "")


def _pin_continuity(rule, job):
    max_days = float(rule.get("max_days_since", 90))
    for src in rule.get("sources", ["parent", "prior"]):
        tid, days, num = job.get(f"{src}_tech_id"), job.get(f"days_since_{src}"), job.get(f"{src}_job_number")
        if tid and days is not None and 0 <= days <= max_days:
            when = "today" if days == 0 else f"{days} day{'' if days == 1 else 's'} ago"
            return tid, f"rework of job {num}, completed {when}"
    return None, ""


def _pin_carried_over(rule, job):
    tid = job.get("carried_tech_id")
    if not tid:
        return None, ""
    since = _as_date(job.get("carried_since"))
    return tid, f"carried over: allocated {since:%d/%m} and still in Queue" if since else "carried over, still in Queue"


PIN_TYPES = {"preallocated": _pin_preallocated, "continuity": _pin_continuity, "carried_over": _pin_carried_over}


def _score_brand_level(rule, job, tech, techs):
    return float(rule.get("weight", 1)) * tech.brand_level(job.get("brand"))


def _score_load_balance(rule, job, tech, techs):
    return -float(rule.get("weight", 1)) * tech.utilisation


def _score_spread_tag(rule, job, tech, techs):
    tag = rule["tag"]
    if tag not in job["tags"]:
        return 0.0
    have = sum(1 for a in tech.assigned if tag in a["tags"])
    return -float(rule.get("weight", 1)) * have


def _score_prefer_specialist(rule, job, tech, techs):
    return float(rule.get("weight", 1)) / max(1, len([b for b in tech.brands if b != "*"]))


def _score_family_match(rule, job, tech, techs):
    """Points when the technician has repaired this machine family recently. A preference, not a restriction."""
    family = str(job.get("family") or "").upper()
    return float(rule.get("weight", 1)) if family and family in tech.families else 0.0


def _score_hold_for_family(rule, job, tech, techs):
    """Points lost when this job would use up a technician who is needed for machines still waiting.

    A technician is held while a job further down the order is one of their machine families (and carries the
    rule's tag, when one is set) and fits their day. The job in hand is exempt when it is such a machine itself."""
    tag = rule.get("tag")

    def theirs(j):
        return str(j.get("family") or "").upper() in tech.families and (not tag or tag in (j.get("tags") or []))

    if theirs(job) or not any(theirs(j) for j in tech.later):
        return 0.0
    return -float(rule.get("weight", 1))


SCORE_TYPES = {"hold_for_family": _score_hold_for_family,
               "brand_level": _score_brand_level, "load_balance": _score_load_balance,
               "spread_tag": _score_spread_tag, "prefer_specialist": _score_prefer_specialist,
               "family_match": _score_family_match}


def validate_rules(doc: dict) -> None:
    for section, types in (("eligibility", ELIGIBILITY_TYPES), ("pin", PIN_TYPES), ("score", SCORE_TYPES)):
        for r in _rules(doc, section):
            if r.get("type") not in types:
                raise ConfigError(f"Rule {r['id']}: unknown type '{r.get('type')}' in '{section}'. "
                                  f"Available: {sorted(types)}")
    for r in _rules(doc, "priority"):
        if r.get("type") == "per_unit" and not ({"field", "points_per_unit"} <= r.keys()):
            raise ConfigError(f"Rule {r['id']}: per_unit needs 'field' and 'points_per_unit'")
        if r.get("type") == "turnaround":
            if not ({"target_days", "max_points"} <= r.keys()):
                raise ConfigError(f"Rule {r['id']}: turnaround needs 'target_days' and 'max_points'")
            if r.get("day_count", "business") not in ("business", "calendar"):
                raise ConfigError(f"Rule {r['id']}: day_count must be 'business' or 'calendar'")
        if r.get("type") not in (None, "flat", "per_unit", "turnaround"):
            raise ConfigError(f"Rule {r['id']}: unknown priority type '{r.get('type')}'. "
                              f"Available: per_unit, turnaround, or leave type out for flat points")
    for section in ("derive", "hold"):
        _rules(doc, section)


# ---------------------------------------------------------------- the run

def allocate(jobs: list[dict], techs: list[Tech], rules_doc: dict, run_date: date,
             carry_over: dict[int, float] | None = None, unit: str = "jobs", effort_model: Any = None,
             overrun: float = 0.0, away_today: dict[int, str] | None = None) -> dict:
    """unit: 'jobs' or 'bench_hours'. effort_model: object with hours(job) -> (hours, basis); it sets the effort of
    any job a derive rule has not. overrun: capacity units the last job of the day may run over."""
    validate_rules(rules_doc)
    hours_mode = unit == "bench_hours"
    load = (lambda x: f"{x:.1f}") if hours_mode else (lambda x: f"{x:g}")
    what = "bench hours" if hours_mode else "for the day"
    derive, hold, priority = (_rules(rules_doc, s) for s in ("derive", "hold", "priority"))
    elig, pins, scores = (_rules(rules_doc, s) for s in ("eligibility", "pin", "score"))
    by_id = {t.id: t for t in techs}

    away = {}
    for t in techs:
        t.carry_over = float((carry_over or {}).get(t.id, 0))
        t.assigned_units, t.assigned, t.queue_units, t.queue_jobs = 0, [], 0, 0
        reason = availability(t, run_date)
        if not reason and t.id in (away_today or {}):     # reported away for this run only (for example Adam's reply)
            reason = (away_today or {})[t.id]
        if reason:
            away[t.id] = reason
    available = [t for t in techs if t.id not in away]

    held, queue = [], []
    for job in jobs:
        applied = apply_derive(job, derive)
        if job.get("effort") is None:
            if effort_model is None:
                raise ConfigError("Jobs have no effort. Set capacity.fix_times in settings.yaml or use capacity.unit: jobs")
            job["effort"], job["effort_basis"] = effort_model.hours(job)
        holds = apply_hold(job, hold)
        if holds:
            held.append({"job": job, "applied": applied + holds, "reason": holds[0]["note"]})
            continue
        pts, pri = apply_priority(job, priority)
        job["priority"] = round(pts, 2)
        queue.append((job, applied + pri))

    queue.sort(key=lambda x: (-x[0]["priority"], x[0]["queue_entered"] or run_date, x[0]["job_number"] or 0))

    assignments, unallocated = [], []

    def _commit(job, applied, tech, notes, candidates):
        effort = tech.effort_for(job)
        tech.assigned_units += effort
        tech.assigned.append(job)
        notes = notes + [{
            "rule": "capacity.daily_limit", "area": "capacity",
            "note": f"{tech.name} at {load(tech.carry_over + tech.assigned_units)} of {load(tech.daily_capacity)} {what}"}]
        assignments.append({"job": job, "tech_id": tech.id, "tech": tech.name, "effort": effort,
                            "applied": applied + notes, "candidates": candidates})

    # Pass 1: eligibility for every job, then pinned jobs (already allocated, rework) take their
    # technician's capacity first, highest priority first.
    pending = []
    for job, applied in queue:
        eligible, rejected = [], {}
        for t in available:
            ok = True
            for r in elig:
                passed, why = ELIGIBILITY_TYPES[r["type"]](r, job, t)
                if not passed:
                    rejected.setdefault(r["id"], {"rule": r, "why": why, "techs": []})["techs"].append(t.name)
                    ok = False
                    break
            if ok:
                eligible.append(t)

        chosen, pin_notes = None, []
        for r in pins:
            tid, why = PIN_TYPES[r["type"]](r, job)
            if not tid:
                continue
            target = by_id.get(tid)
            name = target.name if target else f"employee {tid}"
            overflow = float(r.get("overflow_units", 0))
            why = why[0].upper() + why[1:]
            if target is None:
                pin_notes.append(_applied(r, f"{why}, but {name} is not in the roster"))
            elif tid in away:
                pin_notes.append(_applied(r, f"{why}, but {name} is {away[tid]}"))
            elif target not in eligible and not r.get("ignore_eligibility", False):
                pin_notes.append(_applied(r, f"{why}, but {name} is not set up for this job"))
            elif target.remaining + overflow + overrun + EPS < target.effort_for(job):
                pin_notes.append(_applied(r, f"{why}, but {name} is at capacity"))
            else:
                chosen = target
                pin_notes.append(_applied(r, f"{why}: goes to {name}", decisive=True))
                break
        if chosen is not None:
            _commit(job, applied, chosen, pin_notes, [])
        else:
            pending.append((job, applied, eligible, rejected, pin_notes))

    # Pass 2: everything else, highest priority first, chosen by score.
    for at, (job, applied, eligible, rejected, pin_notes) in enumerate(pending):
        missed = (pin_notes[0]["note"] + ". ") if pin_notes else ""
        if not eligible:
            top = max(rejected.values(), key=lambda x: len(x["techs"])) if rejected else None
            reason = (f"{missed}No available technician qualifies: {top['why']}" if top
                      else f"{missed}No technician is available today")
            extra = [_applied(v["rule"], f"{len(v['techs'])} technician(s) ruled out: {v['why']}")
                     for v in rejected.values()]
            unallocated.append({"job": job, "category": "no_eligible_technician", "reason": reason,
                                "applied": applied + pin_notes + extra})
            continue
        pool = [t for t in eligible if not t.from_queue]          # technicians who are given jobs
        with_room = [t for t in pool if t.remaining + overrun + EPS >= t.effort_for(job)]
        if not with_room:
            reason = (f"{missed}All {len(pool)} qualified technician(s) are at daily capacity. Stays in Queue." if pool
                      else f"{missed}Only a technician who works from the Queue qualifies. Stays in Queue.")
            unallocated.append({
                "job": job, "category": "capacity_full", "reason": reason,
                "queue_worker_ids": [t.id for t in eligible if t.from_queue],
                "applied": applied + pin_notes + [{
                    "rule": "capacity.daily_limit", "area": "capacity",
                    "note": "Qualified technicians at daily capacity: " + (", ".join(t.name for t in pool) or "none")}],
            })
            continue
        candidates_log = []
        for t in with_room:          # jobs further down the order that this technician could still take today
            t.later = [j for j, _, could, _, _ in pending[at + 1:]
                       if t in could and t.remaining + overrun + EPS >= t.effort_for(j)]
        for t in with_room:
            parts = {r["id"]: round(SCORE_TYPES[r["type"]](r, job, t, available), 4) for r in scores}
            candidates_log.append({"tech_id": t.id, "tech": t.name, "score": round(sum(parts.values()), 4),
                                   "breakdown": parts})
        candidates_log.sort(key=lambda c: (-c["score"], by_id[c["tech_id"]].utilisation, c["tech"]))
        best = candidates_log[0]
        runner = candidates_log[1] if len(candidates_log) > 1 else None
        notes = [_applied(r, r.get("note") or r.get("description") or r["id"]) for r in elig] + pin_notes
        for r in scores:
            val = best["breakdown"][r["id"]]
            decisive = runner is not None and val > runner["breakdown"][r["id"]]
            notes.append(_applied(r, r.get("note") or r.get("description") or r["id"], score=val, decisive=decisive))
        _commit(job, applied, by_id[best["tech_id"]], notes, candidates_log)

    # Technicians who work from the Queue: mark the jobs left in Queue that fit their day, highest priority first.
    for t in available:
        if not t.from_queue:
            continue
        for u in unallocated:
            effort = t.effort_for(u["job"])
            if (u["category"] == "capacity_full" and t.id in u.get("queue_worker_ids", ())
                    and t.remaining - t.queue_units + overrun + EPS >= effort):
                t.queue_units += effort
                t.queue_jobs += 1
                u.update(category="left_for_queue_worker", left_for=t.name, left_for_id=t.id, effort=effort,
                         reason=f"Left in Queue for {t.name}, who works from the Queue")
                u["applied"] = u["applied"] + [{
                    "rule": "capacity.works_from_queue", "area": "capacity",
                    "note": f"{t.name} at {load(t.carry_over + t.assigned_units + t.queue_units)} of "
                            f"{load(t.daily_capacity)} {what}, from the Queue"}]

    return {
        "run_date": run_date, "unit": unit,
        "assignments": assignments,
        "unallocated": unallocated,
        "held": held,
        "technicians": [{
            "id": t.id, "name": t.name, "available": t.id not in away, "unavailable_reason": away.get(t.id),
            "daily_capacity": t.daily_capacity, "carry_over": t.carry_over, "assigned_units": t.assigned_units,
            "jobs": len(t.assigned), "streams": t.streams, "brands": t.brands,
            "bench_share": t.bench_share, "pace": t.pace, "works": t.works,
            "from_queue": t.from_queue, "queue_units": t.queue_units, "queue_jobs": t.queue_jobs, "site": t.site,
            "also_sites": t.also_sites,
        } for t in techs],
    }
