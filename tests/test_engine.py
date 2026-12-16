from datetime import date, datetime

import pytest

from allocator.conditions import matches
from allocator.engine import ConfigError, Tech, allocate, validate_rules
from allocator.jobs import redact, to_dt

RUN = date(2026, 12, 7)  # a Monday

RULES = {
    "derive": [{"id": "d.hard", "area": "balance", "when": {"hours": {"gte": 2.5}}, "add_tags": ["hard"]}],
    "hold": [{"id": "h.stale", "area": "data_quality", "when": {"age_days": {"gte": 60}}, "reason": "Stale"}],
    "priority": [
        {"id": "p.urgent", "area": "priority", "when": {"is_urgent": True}, "points": 50},
        {"id": "p.age", "area": "priority", "type": "per_unit", "field": "age_days", "points_per_unit": 3, "max_points": 30},
    ],
    "eligibility": [
        {"id": "e.stream", "area": "skills_brand", "type": "stream_skill"},
        {"id": "e.brand", "area": "skills_brand", "type": "brand_skill"},
    ],
    "pin": [
        {"id": "c.pre", "area": "continuity", "type": "preallocated", "ignore_eligibility": True},
        {"id": "c.rework", "area": "continuity", "type": "continuity", "max_days_since": 90},
    ],
    "score": [
        {"id": "s.brand", "area": "skills_brand", "type": "brand_level", "weight": 2},
        {"id": "s.load", "area": "balance", "type": "load_balance", "weight": 5},
    ],
}


def job(n, **kw):
    base = {"job_id": n, "job_number": n, "status_id": 10, "status": "Queue", "stream": "main", "brand": "Breville",
            "age_days": 1, "queue_entered": datetime(2026, 12, 6), "is_urgent": False, "hours": 1, "effort": 1,
            "tags": [], "fault": ""}
    return base | kw


def techs():
    return [Tech(id=1, name="Ann", streams=["main"], brands={"Breville": 3}, daily_capacity=2),
            Tech(id=2, name="Bob", streams=["main", "nespresso"], brands={"Breville": 1, "DeLonghi": 3}, daily_capacity=2)]


def by_job(result):
    return {a["job"]["job_number"]: a for a in result["assignments"]}


def test_conditions():
    rec = {"brand": "Breville", "age_days": 5, "fault": "Do NOT fix. Give to Brian", "tags": ["hard"], "model": None}
    assert matches({"brand": "breville"}, rec)
    assert matches({"brand": {"in": ["Sunbeam", "Breville"]}, "age_days": {"gte": 5}}, rec)
    assert matches({"fault": {"regex": "do not fix|give to "}}, rec)
    assert matches({"tags": {"has": "hard"}, "model": {"blank": True}}, rec)
    assert matches({"any": [{"brand": "Saeco"}, {"age_days": {"lt": 10}}]}, rec)
    assert not matches({"not": {"brand": "Breville"}}, rec)
    assert not matches({"model": "BES920"}, rec)
    with pytest.raises(ValueError):
        matches({"brand": {"near": "x"}}, rec)


def test_brand_skill_and_strength_decide():
    r = allocate([job(1, brand="DeLonghi"), job(2, brand="Breville")], techs(), RULES, RUN)
    a = by_job(r)
    assert a[1]["tech"] == "Bob"          # only Bob has DeLonghi
    assert a[2]["tech"] == "Ann"          # stronger Breville level
    assert {"e.brand", "s.brand"} <= {x["rule"] for x in a[2]["applied"]}


def test_capacity_is_enforced_and_reason_given():
    r = allocate([job(n, brand="DeLonghi") for n in range(1, 4)], techs(), RULES, RUN)
    assert len(r["assignments"]) == 2
    assert r["unallocated"][0]["category"] == "capacity_full"
    assert "capacity" in r["unallocated"][0]["reason"]


def test_carry_over_counts_against_capacity():
    r = allocate([job(1, brand="DeLonghi"), job(2, brand="DeLonghi")], techs(), RULES, RUN, carry_over={2: 1})
    assert len(r["assignments"]) == 1 and len(r["unallocated"]) == 1


def test_no_qualified_technician():
    r = allocate([job(1, brand="Meraki")], techs(), RULES, RUN)
    assert r["unallocated"][0]["category"] == "no_eligible_technician"
    assert "Meraki" in r["unallocated"][0]["reason"]


def test_hold_rule_flags_job():
    r = allocate([job(1, age_days=400)], techs(), RULES, RUN)
    assert r["held"][0]["reason"] == "Stale" and not r["assignments"]


def test_priority_orders_jobs():
    jobs = [job(1, brand="DeLonghi"), job(2, brand="DeLonghi"), job(3, brand="DeLonghi", is_urgent=True)]
    r = allocate(jobs, techs(), RULES, RUN)
    assert 3 in by_job(r) and len(r["unallocated"]) == 1


def test_rework_goes_back_to_original_technician_before_others():
    jobs = [job(1, is_urgent=True), job(2, is_urgent=True),
            job(3, prior_tech_id=1, days_since_prior=20, prior_job_number=99)]
    r = allocate(jobs, techs(), RULES, RUN)
    a = by_job(r)
    assert a[3]["tech"] == "Ann"
    assert any(x["rule"] == "c.rework" and x.get("decisive") for x in a[3]["applied"])


def test_rework_outside_window_is_ignored():
    r = allocate([job(1, prior_tech_id=2, days_since_prior=200, prior_job_number=99)], techs(), RULES, RUN)
    assert by_job(r)[1]["tech"] == "Ann"


def test_rework_technician_on_leave_falls_back_with_note():
    t = techs()
    t[0].leave = [{"from": "2026-12-01", "to": "2026-12-11", "note": "annual leave"}]
    r = allocate([job(1, prior_tech_id=1, days_since_prior=5, prior_job_number=99)], t, RULES, RUN)
    a = by_job(r)[1]
    assert a["tech"] == "Bob"
    assert any("annual leave" in x["note"] for x in a["applied"])


def test_preallocated_ignores_brand_skill():
    r = allocate([job(1, brand="Fellow", preallocated_tech_id=2)], techs(), RULES, RUN)
    assert by_job(r)[1]["tech"] == "Bob"


def test_technician_not_working_that_day():
    t = techs()
    t[0].works = ["tue", "wed"]
    r = allocate([job(1)], t, RULES, RUN)
    assert by_job(r)[1]["tech"] == "Bob"
    assert [x for x in r["technicians"] if x["name"] == "Ann"][0]["available"] is False


def test_load_balances_between_equal_technicians():
    t = [Tech(id=1, name="Ann", streams=["main"], brands={"Breville": 3}, daily_capacity=4),
         Tech(id=2, name="Bob", streams=["main"], brands={"Breville": 3}, daily_capacity=4)]
    r = allocate([job(n) for n in range(1, 5)], t, RULES, RUN)
    assert sorted(x["jobs"] for x in r["technicians"]) == [2, 2]


def test_every_job_ends_in_exactly_one_list():
    jobs = [job(n, brand=b, age_days=d) for n, (b, d) in enumerate(
        [("Breville", 1), ("DeLonghi", 2), ("Meraki", 1), ("Breville", 90), ("Breville", 3), ("DeLonghi", 0), ("DeLonghi", 1)], 1)]
    r = allocate(jobs, techs(), RULES, RUN)
    assert len(r["assignments"]) + len(r["unallocated"]) + len(r["held"]) == len(jobs)


def test_unknown_rule_type_is_rejected():
    bad = dict(RULES, score=[{"id": "s.x", "area": "balance", "type": "nope"}])
    with pytest.raises(ConfigError):
        validate_rules(bad)


def test_zero_dates_and_redaction():
    assert to_dt("00:00:00") is None and to_dt("0000-00-00 00:00:00") is None
    assert to_dt("2026-12-07 09:04:06") == datetime(2026, 12, 7, 9, 4, 6)
    out = redact("AUSPOST => 33JE4504734701000650801 leaking. Call 0412 345 678 <a.b@shop.com.au> Address: 1 High St")
    assert "33JE4504734701000650801" in out and "leaking" in out
    assert "0412" not in out and "shop.com.au" not in out and "High St" not in out


# ---------------------------------------------------------------- warranty turnaround

TAT_RULE = {"id": "p.tat", "area": "priority", "type": "turnaround", "when": {"tags": {"has": "warranty"}},
            "target_days": 5, "base_points": 10, "max_points": 45, "note": "Warranty turnaround"}


def test_business_days_skip_weekends_and_holidays():
    from allocator.jobs import business_days_between
    assert business_days_between(date(2026, 12, 7), date(2026, 12, 7)) == 0     # Monday to the same Monday
    assert business_days_between(date(2026, 12, 4), date(2026, 12, 7)) == 1     # Friday to Monday
    assert business_days_between(date(2026, 12, 5), date(2026, 12, 7)) == 0     # Saturday to Monday
    assert business_days_between(date(2026, 11, 30), date(2026, 12, 7)) == 5    # Monday to next Monday
    assert business_days_between(date(2026, 11, 30), date(2026, 12, 7), {date(2026, 12, 1)}) == 4


def test_turnaround_points_rise_to_the_target_and_cap():
    from allocator.engine import apply_priority
    expected = {0: 10, 1: 17, 2: 24, 3: 31, 4: 38, 5: 45, 9: 45}
    status = {0: "on_track", 3: "on_track", 4: "at_risk", 5: "due", 9: "overdue"}
    for days, points in expected.items():
        j = job(1, business_days=days, tags=["warranty"])
        total, applied = apply_priority(j, [TAT_RULE])
        assert total == points
        assert applied[0]["rule"] == "p.tat"
        if days in status:
            assert j["tat"]["status"] == status[days]
    assert "tat_overdue" in job_tags(9) and "tat_at_risk" in job_tags(5) and not job_tags(2)


def job_tags(days):
    from allocator.engine import apply_priority
    j = job(1, business_days=days, tags=["warranty"])
    apply_priority(j, [TAT_RULE])
    return [t for t in j["tags"] if t.startswith("tat_")]


def test_turnaround_ignores_non_warranty_and_honours_account_target():
    from allocator.engine import apply_priority
    total, applied = apply_priority(job(1, business_days=5), [TAT_RULE])
    assert total == 0 and applied == []
    rule = TAT_RULE | {"targets_by_account": {"Nespresso": 2}}
    j = job(1, business_days=2, tags=["warranty"], account="Nespresso")
    total, _ = apply_priority(j, [rule])
    assert total == 45 and j["tat"]["status"] == "due" and j["tat"]["target_days"] == 2


def test_overdue_warranty_job_is_placed_before_an_older_private_job():
    rules = RULES | {"priority": RULES["priority"] + [TAT_RULE]}
    jobs = [job(1, age_days=9), job(2, age_days=7, business_days=5, tags=["warranty"]), job(3, is_urgent=True, age_days=0)]
    r = allocate(jobs, techs()[:1], rules, RUN)          # one technician, capacity 2
    assert sorted(by_job(r)) == [2, 3]
    assert [u["job"]["job_number"] for u in r["unallocated"]] == [1]


def test_turnaround_rule_needs_its_settings():
    bad = RULES | {"priority": [{"id": "p.bad", "area": "priority", "type": "turnaround"}]}
    with pytest.raises(ConfigError):
        validate_rules(bad)


# ---------------------------------------------------------------- capacity in bench hours

class _Times:
    def hours(self, job):
        return ({"BIG": 3.0}.get(job.get("model"), 1.0), "model")


def test_load_techs_bench_hours_capacity_and_pace():
    from allocator.engine import load_techs

    doc = {"technicians": [
        {"id": 1, "name": "Full", "daily_capacity": 9},
        {"id": 2, "name": "Half", "daily_capacity": 9, "bench_share": 0.5, "pace": 1.2},
        {"id": 3, "name": "Fixed", "bench_share": 0.5, "bench_hours": 7.2}]}
    cap = {"unit": "bench_hours", "paid_hours": 8, "target_share": 0.75}
    full, half, fixed = load_techs(doc, cap)
    assert (full.daily_capacity, half.daily_capacity, fixed.daily_capacity) == (6.0, 3.0, 7.2)
    assert half.pace == 1.2 and half.effort_for({"effort": 2}) == pytest.approx(2.4)
    by_jobs = load_techs(doc, {"unit": "jobs"})
    assert by_jobs[1].daily_capacity == 9 and by_jobs[1].pace == 1.0      # pace applies to bench hours only
    with pytest.raises(ConfigError):
        load_techs(doc, {"unit": "minutes"})
    with pytest.raises(ConfigError):
        load_techs({"technicians": [{"id": 1, "name": "X", "bench_share": 1.5}]}, cap)


def test_bench_hours_allocation_uses_fix_times_and_pace():
    fast = Tech(id=1, name="Fast", streams=["main"], brands={"Breville": 3}, daily_capacity=3.0, pace=0.5)
    slow = Tech(id=2, name="Slow", streams=["main"], brands={"Breville": 3}, daily_capacity=3.0, pace=1.5)
    jobs = [job(n, effort=None, model="BIG" if n == 1 else "STD", age_days=10 - n) for n in range(1, 8)]
    res = allocate(jobs, [fast, slow], RULES, RUN, unit="bench_hours", effort_model=_Times())
    got = by_job(res)
    assert jobs[0]["effort"] == 3.0 and jobs[0]["effort_basis"] == "model"
    assert got[1]["tech"] == "Fast" and got[1]["effort"] == pytest.approx(1.5)   # 3.0 hours at pace 0.5
    fast_row, slow_row = res["technicians"]
    assert fast_row["assigned_units"] <= 3.0 and slow_row["assigned_units"] <= 3.0
    assert slow_row["jobs"] == 2                                                 # 1.0 hour jobs cost Slow 1.5 hours each
    assert fast_row["jobs"] == 4                                                 # the big job, then three at 0.5
    assert {u["category"] for u in res["unallocated"]} == {"capacity_full"} and len(res["unallocated"]) == 1
    assert res["unit"] == "bench_hours"


def test_bench_hours_overrun_lets_the_last_job_run_over():
    t = Tech(id=1, name="Ann", streams=["main"], brands={"Breville": 3}, daily_capacity=2.4)
    jobs = [job(n, effort=None, model="STD") for n in range(1, 5)]
    strict = allocate([dict(j) | {"tags": []} for j in jobs], [t], RULES, RUN, unit="bench_hours", effort_model=_Times())
    loose = allocate([dict(j) | {"tags": []} for j in jobs], [t], RULES, RUN, unit="bench_hours", effort_model=_Times(),
                     overrun=0.6)
    assert len(strict["assignments"]) == 2 and len(loose["assignments"]) == 3


def test_bench_hours_need_an_effort_model():
    t = Tech(id=1, name="Ann", streams=["main"], brands={"Breville": 3}, daily_capacity=5)
    with pytest.raises(ConfigError):
        allocate([job(1, effort=None)], [t], RULES, RUN, unit="bench_hours")


def test_fix_times_lookup_order():
    from allocator.effort import FixTimes

    ft = FixTimes({"default": {"warranty": 0.9, "other": 1.3}, "brands": {"Breville": {"other": 1.5}},
                   "models": {"BES980BSS": {"other": 3.1}}})
    assert ft.hours({"model": "bes980bss", "brand": "Breville", "tags": []}) == (3.1, "model")
    assert ft.hours({"model": "BES980BSS", "brand": "Breville", "tags": ["warranty"]}) == (0.9, "average")
    assert ft.hours({"model": "X1", "brand": "Breville", "tags": []}) == (1.5, "brand")
    assert ft.hours({"model": None, "brand": None, "tags": []}) == (1.3, "average")
    with pytest.raises(ConfigError):
        FixTimes({})


# ---------------------------------------------------------------- who is away today

def test_away_today_takes_a_technician_out_of_the_run():
    from allocator.engine import match_techs

    team = techs()
    away = match_techs("bob", team)
    assert away == {2: "reported away today"}
    res = allocate([job(n) for n in range(1, 4)], team, RULES, RUN, away_today=away)
    assert {a["tech"] for a in res["assignments"]} == {"Ann"} and len(res["unallocated"]) == 1
    assert [t["unavailable_reason"] for t in res["technicians"]] == [None, "reported away today"]


def test_match_techs_needs_one_clear_match():
    from allocator.engine import match_techs

    team = [Tech(id=17, name="David L"), Tech(id=83, name="David K"), Tech(id=20, name="Scott P")]
    assert match_techs("David L, 20", team) == {17: "reported away today", 20: "reported away today"}
    assert match_techs("", team) == {}
    for bad in ("David", "Nobody"):
        with pytest.raises(ConfigError):
            match_techs(bad, team)


def test_attendance_flag_from_last_activity():
    from allocator.render import _attendance

    seen = {1: "2026-12-04 16:10:00", 2: "2026-12-02 09:00:00", 3: None}
    assert _attendance(1, seen, RUN, set())["check"] is False          # active Friday, run on Monday
    late = _attendance(2, seen, RUN, set())
    assert late["check"] and late["note"] == "no activity since Wed 02/12/2026"
    assert _attendance(3, seen, RUN, set())["check"] and _attendance(9, seen, RUN, set())["check"]
    assert _attendance(1, None, RUN, set()) == {"last_active": "", "check": False, "note": ""}
    assert _attendance(2, seen, RUN, {date(2026, 12, 3), date(2026, 12, 4)})["check"] is False   # holidays do not count
    thursday = {4: "2026-12-03 15:00:00"}
    assert _attendance(4, thursday, RUN, set())["check"] is True
    assert _attendance(4, thursday, RUN, set(), ["mon", "tue", "wed", "thu"])["check"] is False   # does not work Fridays


# ---------------------------------------------------------------- a technician who works from the Queue

def test_works_from_queue_gets_what_is_left():
    ann = Tech(id=1, name="Ann", streams=["main"], brands={"Breville": 3}, daily_capacity=2)
    pat = Tech(id=2, name="Pat", streams=["main"], brands={"Breville": 3}, daily_capacity=3, from_queue=True)
    jobs = [job(n, age_days=10 - n) for n in range(1, 8)]
    res = allocate(jobs, [ann, pat], RULES, RUN)
    assert [a["tech"] for a in res["assignments"]] == ["Ann", "Ann"]             # Pat is never chosen by score
    left = [u for u in res["unallocated"] if u["category"] == "left_for_queue_worker"]
    assert [u["job"]["job_number"] for u in left] == [3, 4, 5] and all(u["left_for"] == "Pat" for u in left)
    assert sum(u["category"] == "capacity_full" for u in res["unallocated"]) == 2   # more than Pat's day holds
    pat_row = res["technicians"][1]
    assert pat_row["from_queue"] and pat_row["queue_jobs"] == 3 and pat_row["jobs"] == 0


def test_works_from_queue_still_takes_pinned_jobs():
    ann = Tech(id=1, name="Ann", streams=["main"], brands={"Breville": 3}, daily_capacity=5)
    pat = Tech(id=2, name="Pat", streams=["main"], brands={"Breville": 3}, daily_capacity=5, from_queue=True)
    res = allocate([job(1, preallocated_tech_id=2), job(2)], [ann, pat], RULES, RUN)
    assert by_job(res)[1]["tech"] == "Pat" and by_job(res)[2]["tech"] == "Ann"


def test_paid_hours_per_person():
    from allocator.engine import load_techs

    doc = {"technicians": [{"id": 1, "name": "Long", "paid_hours": 10, "bench_share": 0.5, "works_from_queue": True},
                           {"id": 2, "name": "Std"}]}
    long_day, std = load_techs(doc, {"unit": "bench_hours", "paid_hours": 8, "target_share": 0.75})
    assert long_day.daily_capacity == 3.75 and long_day.from_queue and std.daily_capacity == 6.0


# ---------------------------------------------------------------- two sites

def test_jobs_go_only_to_technicians_at_their_site():
    rules = dict(RULES)
    rules["derive"] = RULES["derive"] + [{"id": "site.nes", "area": "skills_brand", "set": {"site": "nespresso"},
                                           "when": {"any": [{"stream": "nespresso"}, {"model": {"regex": "^(EN|BNE)"}}]}}]
    rules["eligibility"] = [{"id": "site.same", "area": "skills_brand", "type": "site_match"}] + RULES["eligibility"]
    ann = Tech(id=1, name="Ann", streams=["main"], brands={"Breville": 3, "DeLonghi": 3}, daily_capacity=5)
    kev = Tech(id=2, name="Kev", streams=["main", "nespresso"], brands={"Breville": 3, "DeLonghi": 3}, daily_capacity=1,
               site="nespresso")
    jobs = [job(1, model="BES920BSS", site="main"), job(2, model="EN510.B", brand="DeLonghi", site="main"),
            job(3, model="BNE800BSS", site="main"), job(4, stream="nespresso", model=None, site="main")]
    res = allocate(jobs, [ann, kev], rules, RUN)
    got = by_job(res)
    assert got[1]["tech"] == "Ann" and got[2]["tech"] == "Kev"                 # the capsule machine goes to the factory
    left = {u["job"]["job_number"]: u for u in res["unallocated"]}
    assert set(left) == {3, 4} and all(u["category"] == "capacity_full" for u in left.values())   # never to Ann
    assert jobs[1]["site"] == "nespresso" and jobs[0]["site"] == "main"


def test_fix_times_extended_warranty_class():
    from allocator.effort import FixTimes

    ft = FixTimes({"default": {"warranty": 0.9, "extended": 1.0, "other": 1.4},
                   "brands": {"Breville": {"extended": 1.1, "other": 1.6}}})
    assert ft.hours({"model": "X1", "brand": "Breville", "tags": ["extended_warranty"]}) == (1.1, "brand")
    assert ft.hours({"model": "X1", "brand": "Sunbeam", "tags": ["extended_warranty"]}) == (1.0, "average")
    # A table built before the class existed: extended warranty falls back to the "other" figure.
    old = FixTimes({"default": {"warranty": 0.9, "other": 1.3}})
    assert old.hours({"model": None, "brand": None, "tags": ["extended_warranty"]}) == (1.3, "average")


# ---------------------------------------------------------------- machine families

def test_model_family():
    from allocator.jobs import model_family

    assert model_family("BES980BSS") == "BES980" and model_family("bes980bks") == "BES980"
    assert model_family("ECAM610.75.MB") == "ECAM610" and model_family("EN510.B") == "EN510"
    assert model_family("Incanto") is None and model_family(None) is None


def test_fix_times_use_the_family_before_the_brand():
    from allocator.effort import FixTimes

    ft = FixTimes({"default": {"other": 1.4}, "brands": {"Breville": {"other": 1.6}},
                   "families": {"BES980": {"other": 3.0}}, "models": {"BES980BSS": {"other": 3.2}}})
    assert ft.hours({"model": "BES980BSS", "family": "BES980", "brand": "Breville", "tags": []}) == (3.2, "model")
    assert ft.hours({"model": "BES980BKS", "family": "BES980", "brand": "Breville", "tags": []}) == (3.0, "family")
    assert ft.hours({"model": "BES870BSS", "family": "BES870", "brand": "Breville", "tags": []}) == (1.6, "brand")


def test_family_experience_is_a_preference_not_a_restriction():
    rules = dict(RULES)
    rules["score"] = [{"id": "fam", "area": "skills_brand", "type": "family_match", "weight": 15}] + RULES["score"]
    knows = Tech(id=1, name="Knows", streams=["main"], brands={"Breville": 1}, daily_capacity=1, families=["BES980"])
    other = Tech(id=2, name="Other", streams=["main"], brands={"Breville": 3}, daily_capacity=5)
    jobs = [job(1, model="BES980BSS", family="BES980"), job(2, model="BES980BKS", family="BES980")]
    got = by_job(allocate(jobs, [knows, other], rules, RUN))
    assert got[1]["tech_id"] == 1          # the technician who repairs the family gets it first, despite the lower brand level
    assert got[2]["tech_id"] == 2          # once that technician is full, the job still goes to someone qualified


def test_technician_is_held_for_their_machines_while_one_waits():
    rules = dict(RULES)
    rules["score"] = [{"id": "hold", "area": "skills_brand", "type": "hold_for_family", "tag": "oracle", "weight": 25}] + RULES["score"]
    scott = Tech(id=1, name="Scott", streams=["main"], brands={"Breville": 3, "Sunbeam": 3}, daily_capacity=1, families=["BES980"])
    pat = Tech(id=2, name="Pat", streams=["main"], brands={"Sunbeam": 1}, daily_capacity=1)
    jobs = [job(1, brand="Sunbeam", model="EM8000", family="EM8000", is_urgent=True),     # placed first
            job(2, model="BES980BSS", family="BES980", tags=["oracle"])]
    got = by_job(allocate(jobs, [scott, pat], rules, RUN))
    assert got[1]["tech_id"] == 2 and got[2]["tech_id"] == 1     # Scott is kept for the Oracle
    # With nobody else able to take the first job, Scott still gets it: the hold is a preference.
    got = by_job(allocate([job(1, brand="Sunbeam", model="EM8000", family="EM8000", is_urgent=True),
                           job(2, model="BES980BSS", family="BES980", tags=["oracle"])], [
        Tech(id=1, name="Scott", streams=["main"], brands={"Breville": 3, "Sunbeam": 3}, daily_capacity=1, families=["BES980"])],
        rules, RUN))
    assert got[1]["tech_id"] == 1


def test_plain_layout_has_no_styling():
    import re

    from allocator import render

    jobs = [job(700001, is_urgent=True, fault='Leaks & "hisses"'), job(700002), job(700003), job(700004), job(700005),
            job(700006, age_days=90)]
    result = allocate(jobs, techs(), RULES, RUN, {})
    plain = render.render_plain(render.build_context(result, {}, {"label": "TEST: one", "as_at": datetime(2026, 12, 7, 6)}))
    tags = set(re.findall(r"</?([a-zA-Z0-9]+)", plain))
    assert tags <= {"p", "br", "b", "ul", "li", "h1", "h2", "h3", "hr"}       # what the Outlook connector accepts
    assert not re.search(r"<[a-zA-Z0-9]+\s[^>]*>", plain) and "<!--" not in plain  # no attributes, no comments
    for j in jobs:                                                              # every job is listed once
        assert plain.count(f"<li><b>{j['job_number']}</b>") == 1
    assert "Leaks &amp; &#34;hisses&#34;" in plain


def test_also_sites_and_dual_boiler_only_exclusion():
    rules = {**RULES, "eligibility": RULES["eligibility"] + [
        {"id": "e.site", "area": "skills_brand", "type": "site_match"},
        {"id": "e.excl", "area": "skills_brand", "type": "tech_excludes"}]}
    both = Tech(id=1, name="Both", streams=["main", "nespresso"], brands={"Breville": 3}, daily_capacity=5,
                site="main", also_sites=["nespresso"])
    db_only = Tech(id=2, name="DB only", streams=["main"], brands={"Breville": 3}, daily_capacity=5,
                   excludes=[{"tags": {"has": "oracle_dual_boiler"}, "not": {"family": "BES920"}}])
    jobs = [job(1, site="nespresso", stream="nespresso"),                         # only Both works at the factory
            job(2, family="BES980", tags=["oracle_dual_boiler"], is_urgent=True),  # Oracle: DB only is excluded
            job(3, family="BES920", tags=["oracle_dual_boiler"], is_urgent=True)]  # Dual Boiler: DB only may take it
    result = allocate(jobs, [both, db_only], rules, RUN, {})
    placed = by_job(result)
    assert placed[1]["tech_id"] == 1
    assert placed[2]["tech_id"] == 1
    only_db = allocate([job(3, family="BES920", tags=["oracle_dual_boiler"])], [db_only], rules, RUN, {})
    assert by_job(only_db)[3]["tech_id"] == 2
    no_oracle = allocate([job(2, family="BES980", tags=["oracle_dual_boiler"])], [db_only], rules, RUN, {})
    assert not no_oracle["assignments"]
    assert [t["site"] for t in result["technicians"]] == ["main", "main"]
    assert result["technicians"][0]["also_sites"] == ["nespresso"]


def test_carried_over_jobs_go_first_to_the_same_technician(tmp_path):
    from datetime import timedelta

    from allocator import render, runlog

    rules = {**RULES,
             "priority": RULES["priority"] + [{"id": "p.carried", "area": "priority", "when": {"carried_over": True},
                                               "points": 60}],
             "pin": [RULES["pin"][0], {"id": "c.carried", "area": "continuity", "type": "carried_over",
                                       "ignore_eligibility": True}, RULES["pin"][1]]}
    # Monday: Ann (capacity 2) gets two jobs, Bob gets two.
    monday = allocate([job(800001), job(800002), job(800003), job(800004)], techs(), rules, RUN, {})
    ann_monday = sorted(a["job"]["job_id"] for a in monday["assignments"] if a["tech_id"] == 1)
    runlog.write(tmp_path, "mon", [], monday, "", {"run_id": "mon", "run_date": RUN})
    # Tuesday: Ann's two jobs are still in Queue, with two urgent new jobs Ann could also take.
    tuesday_date = RUN + timedelta(days=1)
    info, previous = runlog.previous_allocations(tmp_path, tuesday_date)
    assert info["run_id"] == "mon" and len(previous) == 4
    jobs = [job(n) for n in ann_monday] + [job(800010, is_urgent=True), job(800011, is_urgent=True)]
    assert runlog.mark_carried(jobs, previous) == 2
    tuesday = allocate(jobs, techs(), rules, tuesday_date, {})
    placed = by_job(tuesday)
    for n in ann_monday:                                   # back to Ann, ahead of the urgent jobs
        assert placed[n]["tech_id"] == 1
        assert "Carried over: allocated 07/12" in render._why(placed[n]["applied"])
    assert placed[800010]["tech_id"] == placed[800011]["tech_id"] == 2
    plain = render.render_plain(render.build_context(tuesday, {}, {"as_at": datetime(2026, 12, 8, 6)}))
    assert plain.count("CARRIED OVER from 07/12/2026") == 2
    # Wednesday: still not done. The first date is kept, not Tuesday's.
    runlog.write(tmp_path, "tue", [], tuesday, "", {"run_id": "tue", "run_date": tuesday_date})
    _, previous = runlog.previous_allocations(tmp_path, tuesday_date + timedelta(days=1))
    assert previous[str(ann_monday[0])]["carried_since"] == "2026-12-07"
    # Too old: a run more than max_days earlier is not used.
    assert runlog.previous_allocations(tmp_path, RUN + timedelta(days=9)) == (None, {})


def test_square_trade_urgent_flag_does_not_outrank_manufacturer_warranty():
    rules = {**RULES, "priority": [
        {"id": "p.urgent", "area": "priority", "when": {"is_urgent": True, "not": {"tags": {"has": "extended_warranty"}}},
         "points": 50},
        {"id": "p.tat", "area": "priority", "type": "turnaround", "target_days": 5, "base_points": 10, "max_points": 45,
         "when": {"tags": {"has": "warranty"}, "account": {"in": ["De'Longhi", "Nespresso"]}}},
        {"id": "p.age", "area": "priority", "type": "per_unit", "field": "age_days", "points_per_unit": 3,
         "max_points": 30, "when": {"not": {"tags": {"has": "warranty"}, "account": {"in": ["De'Longhi", "Nespresso"]}}}}]}
    st = job(1, is_urgent=True, tags=["extended_warranty"], account="Square Trade", age_days=2)
    dl = job(2, tags=["warranty"], account="De'Longhi", business_days=1)
    bv = job(3, tags=["warranty"], account="Breville", business_days=1, age_days=1)
    result = allocate([st, dl, bv], techs(), rules, RUN, {})
    pri = {a["job"]["job_number"]: a["job"]["priority"] for a in result["assignments"]}
    assert pri[2] > pri[1] > pri[3]          # De'Longhi on the target, then by age; Square Trade urgent ignored
    assert "tat" not in bv or not bv.get("tat")
