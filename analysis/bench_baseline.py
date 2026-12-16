"""Builds the bench baseline workbook from the two history extracts (queries/history).

Usage:
  python analysis/bench_baseline.py --jobs jobs.csv --status status_history.csv --out baseline.xlsx

Read only: works from exported CSV files. Technician names come from config/technicians.yaml.
The workbook holds per-technician figures. Keep it out of the repository.
"""
from __future__ import annotations

import argparse
import csv
import statistics as st
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta
from pathlib import Path

import yaml
from allocator.jobs import model_family
from openpyxl import Workbook
from openpyxl.chart import BarChart, LineChart, Reference
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.properties import PageSetupProperties

ROOT = Path(__file__).resolve().parents[1]
QUEUE, BENCH_REPAIR, BENCH_QUOTE, TEST = {10, 54}, 136, 135, 21
STOCK_READY = 38                                   # "BRC Stock Ready For Sale": a machine prepared for sale
INTERIM = {TEST, BENCH_REPAIR, BENCH_QUOTE}       # leaving the bench for one of these is not a finished job
TAT_TARGET = 5
SERIES = ["257DE0", "F47230", "00B894"]           # validated categorical palette, slots 1 to 3

FONT = "Arial"
F_BASE = Font(name=FONT, size=10)
F_BOLD = Font(name=FONT, size=10, bold=True)
F_HEAD = Font(name=FONT, size=10, bold=True, color="FFFFFF")
F_TITLE = Font(name=FONT, size=14, bold=True)
F_NOTE = Font(name=FONT, size=9, italic=True, color="5B6770")
F_INPUT = Font(name=FONT, size=10, color="0000FF")
FILL_HEAD = PatternFill("solid", fgColor="0B5C7A")
FILL_INPUT = PatternFill("solid", fgColor="FFFF00")
FILL_TOTAL = PatternFill("solid", fgColor="F3F6F8")
THIN = Side(style="thin", color="D9DEE3")
BORDER = Border(bottom=THIN)


def business_days(a: date, b: date) -> int:
    n = 0
    while a < b:
        if a.weekday() < 5:
            n += 1
        a += timedelta(days=1)
    return n


def pct(values, p):
    xs = sorted(values)
    return xs[int(round(p * (len(xs) - 1)))] if xs else None


def load(jobs_path: Path, status_path: Path):
    jobs = {j["JobCNTR"]: j for j in csv.DictReader(jobs_path.open(encoding="utf-8-sig"))}
    seq = defaultdict(list)
    for h in csv.DictReader(status_path.open(encoding="utf-8-sig")):
        if h["JobCNTR"] not in jobs:
            continue
        seq[h["JobCNTR"]].append((datetime.strptime(h["StatusDate"], "%Y-%m-%d %H:%M:%S"),
                                  int(h["StatusCNTR"]), int(h["UserCNTR"] or 0)))
    return jobs, seq


def analyse(jobs, seq, names, aliases, accounts, statuses, start: date | None, end: date | None):
    last = max(t for v in seq.values() for t, _, _ in v if t.year < 2100).date()
    if end is None:                                   # the export day is a part day: stop at the weekday before it
        end = last - timedelta(days=1)
        while end.weekday() >= 5:
            end -= timedelta(days=1)
    if start is None:                                 # five full weeks, so early gaps in the extract do not bias it
        start = end - timedelta(days=end.weekday()) - timedelta(weeks=4)
    workdays = [start + timedelta(days=i) for i in range((end - start).days + 1)
                if (start + timedelta(days=i)).weekday() < 5]
    name = lambda u: names.get(u, f"User {u}")  # noqa: E731

    def worker(job_row, login):
        """Who did the bench work: the technician assigned to the job when there is one, else the login.

        Some logins set the on-bench status for other people (a senior technician handing out jobs, or a shared
        login), so the login alone credits the work to the wrong person.
        """
        assigned = int(job_row.get("PrimaryAllocatedToCNTR") or 0)
        return name(assigned if assigned in names else login)

    visits, flow, stock_moves, stock_other_users = [], [], defaultdict(set), 0
    for j, v in seq.items():
        job = jobs[j]
        is_stock = any(s == STOCK_READY for _, s, _ in v)
        for i, (t, s, u) in enumerate(v):             # stock made ready without a bench status before it
            if s == STOCK_READY and start <= t.date() <= end and t.date().weekday() < 5 \
                    and (i == 0 or v[i - 1][1] not in (BENCH_REPAIR, BENCH_QUOTE)):
                if u in names:
                    stock_moves[(name(u), t.date())].add((j, t))
                else:
                    stock_other_users += 1
        brand = (job["Manufacturer"] or "").strip()
        brand = aliases.get(brand, brand) or "(no brand)"
        queue = "Nespresso queue" if any(s == 54 for _, s, _ in v) else ("Main queue" if any(s == 10 for _, s, _ in v) else "Not via Queue")
        account = accounts.get(job["ChargeToCNTR"], "Other")
        for i, (t, s, u) in enumerate(v):
            if s in (BENCH_REPAIR, BENCH_QUOTE) and i + 1 < len(v):
                t2, s2, _ = v[i + 1]
                if t2.date() != t.date() or not (start <= t.date() <= end) or t.date().weekday() >= 5:
                    continue
                kind = "Quote assessment" if s == BENCH_QUOTE else ("Stock preparation" if is_stock else "Repair")
                visits.append(dict(job=j, card=job["CardNumber"], kind=kind,
                                   t0=t, t1=t2, tech=worker(job, u), login=name(u), mins=(t2 - t).total_seconds() / 60, final=s2 not in INTERIM,
                                   next=statuses.get(s2, str(s2)), brand=brand, model=(job["ModelNumber"] or "").strip(),
                                   account=account, queue=queue))
        q = [(i, t) for i, (t, s, _) in enumerate(v) if s in QUEUE]
        if q:
            i0, arrived = q[0]
            left = next((t for t, s, _ in v[i0 + 1:] if s not in QUEUE), None)
            first_bench = next((t for t, s, _ in v[i0 + 1:] if s in (BENCH_REPAIR, BENCH_QUOTE)), None)
            done = None
            for i, (t, s, _) in enumerate(v):
                if s == BENCH_REPAIR and i + 1 < len(v) and v[i + 1][1] not in INTERIM | {-4}:
                    done = v[i + 1][0]
            flow.append(dict(job=j, arrived=arrived, left=left, first_bench=first_bench, done=done, queue=queue, account=account,
                             quoted=any(s == BENCH_QUOTE for _, s, _ in v)))

    by_td = defaultdict(list)
    for x in visits:
        by_td[(x["tech"], x["t0"].date())].append(x)
    tech_days = []
    for tech, day in sorted(set(stock_moves) - set(by_td), key=lambda k: (k[1], k[0])):      # days with stock work only
        times = sorted(t for _, t in stock_moves[(tech, day)])
        tech_days.append(dict(tech=tech, day=day, first=times[0], last=times[-1],
                              span_h=(times[-1] - times[0]).total_seconds() / 3600, bench_min=0.0, visits=0, repairs=0, quotes=0,
                              stock_bench=0, stock_other=len({j for j, _ in stock_moves[(tech, day)]}), gaps=[]))
    for (tech, day), xs in sorted(by_td.items(), key=lambda k: (k[0][1], k[0][0])):
        xs.sort(key=lambda x: x["t0"])
        covered, gaps, c0, c1 = 0.0, [], xs[0]["t0"], xs[0]["t1"]
        for x in xs[1:]:
            if x["t0"] <= c1:
                c1 = max(c1, x["t1"])
            else:
                covered += (c1 - c0).total_seconds() / 60
                gaps.append((x["t0"] - c1).total_seconds() / 60)
                c0, c1 = x["t0"], x["t1"]
        covered += (c1 - c0).total_seconds() / 60
        last_end = max(x["t1"] for x in xs)
        repairs = {x["job"] for x in xs if x["final"] and x["kind"] == "Repair"}
        stock_b = {x["job"] for x in xs if x["final"] and x["kind"] == "Stock preparation"}
        quotes = {x["job"] for x in xs if x["final"] and x["kind"] == "Quote assessment"} - repairs - stock_b
        stock_o = {j for j, _ in stock_moves.get((tech, day), ())} - stock_b
        tech_days.append(dict(tech=tech, day=day, first=xs[0]["t0"], last=last_end,
                              span_h=(last_end - xs[0]["t0"]).total_seconds() / 3600, bench_min=covered, visits=len(xs),
                              repairs=len(repairs), quotes=len(quotes), stock_bench=len(stock_b), stock_other=len(stock_o),
                              gaps=gaps))
    tech_days.sort(key=lambda r: (r["day"], r["tech"]))

    daily = []
    for d in workdays:
        tds = [r for r in tech_days if r["day"] == d]
        daily.append(dict(day=d, arrivals=sum(1 for f in flow if f["arrived"].date() == d),
                          started=sum(1 for f in flow if f["first_bench"] and f["first_bench"].date() == d),
                          finished=sum(r["repairs"] + r["quotes"] + r["stock_bench"] + r["stock_other"] for r in tds),
                          stock=sum(1 for f in flow if f["arrived"].date() <= d and (f["left"] is None or f["left"].date() > d)),
                          techs=len(tds), bench_h=sum(r["bench_min"] for r in tds) / 60))

    per_job = defaultdict(lambda: dict(mins=0.0, final=False))
    for x in visits:
        k = (x["job"], x["kind"])
        per_job[k]["mins"] += x["mins"]
        per_job[k]["final"] |= x["final"]
        per_job[k].update(brand=x["brand"], model=x["model"], tech=x["tech"], kind=x["kind"])
    fixes = [v for v in per_job.values() if v["final"]]
    by_model, by_brand = defaultdict(list), defaultdict(list)
    for f in fixes:
        by_model[(f["model"], f["kind"])].append(f["mins"])
        by_brand[(f["brand"], f["kind"])].append(f["mins"])
    for f in fixes:                                   # expected minutes: team median for the model, else for the brand
        m, b = by_model[(f["model"], f["kind"])], by_brand[(f["brand"], f["kind"])]
        f["expected"] = st.median(m) if f["model"] and len(m) >= 10 else (st.median(b) if len(b) >= 10 else None)

    return dict(start=start, end=end, workdays=workdays, visits=visits, tech_days=tech_days, daily=daily, fixes=fixes,
                flow=flow, export_day=last, stock_other_users=stock_other_users)


# ------------------------------------------------------------------ workbook helpers

def header(ws, row, labels, widths=None):
    for c, label in enumerate(labels, 1):
        cell = ws.cell(row=row, column=c, value=label)
        cell.font, cell.fill = F_HEAD, FILL_HEAD
        cell.alignment = Alignment(wrap_text=True, vertical="center", horizontal="left" if c == 1 else "center")
    ws.row_dimensions[row].height = 54
    for c, w in enumerate(widths or [], 1):
        ws.column_dimensions[get_column_letter(c)].width = w


def put(ws, row, col, value, fmt=None, font=F_BASE, fill=None, align=None):
    cell = ws.cell(row=row, column=col, value=value)
    cell.font, cell.border = font, BORDER
    if fmt:
        cell.number_format = fmt
    if fill:
        cell.fill = fill
    if align:
        cell.alignment = Alignment(horizontal=align, wrap_text=(align == "wrap"), vertical="top")
    return cell


def note(ws, row, text, col=1, span=10):
    cell = ws.cell(row=row, column=col, value=text)
    cell.font = F_NOTE
    cell.alignment = Alignment(wrap_text=True, vertical="top")
    ws.merge_cells(start_row=row, start_column=col, end_row=row, end_column=col + span - 1)
    ws.row_dimensions[row].height = 15 * max(1, len(text) // 120 + 1)


def style_chart(chart, title, x_title, y_title, width=24, height=9.5):
    chart.title, chart.x_axis.title, chart.y_axis.title = title, x_title, y_title
    chart.roundedCorners = False
    chart.width, chart.height = width, height
    chart.x_axis.delete = chart.y_axis.delete = False
    for t in (chart.title, chart.x_axis.title, chart.y_axis.title):
        t.overlay = False
    if chart.legend is not None:
        chart.legend.overlay = False
        chart.legend.position = "b"
    chart.y_axis.majorGridlines.spPr = None
    chart.y_axis.scaling.min = 0


def colour(chart, line=False):
    for i, s in enumerate(chart.series):
        if line:
            s.graphicalProperties.line.solidFill = SERIES[i]
            s.graphicalProperties.line.width = 22000
            s.smooth = False
        else:
            s.graphicalProperties.solidFill = SERIES[i]
            s.graphicalProperties.line.solidFill = SERIES[i]


def build(a: dict, out: Path, paid_hours: float, target_share: float, unreliable: set[str] | None = None,
          notes: dict[str, str] | None = None, paid: dict[str, float] | None = None,
          sites: dict[str, str] | None = None):
    unreliable, notes, paid, sites = unreliable or set(), notes or {}, paid or {}, sites or {}
    site_names = ["Main workshop", "Nespresso factory"]
    ext = list(a.get("extended") or [])
    family = lambda model: model_family(model, a.get("family_pattern")) or "(no family)"  # noqa: E731
    wb = Workbook()
    period = f"{a['start']:%d/%m/%Y} to {a['end']:%d/%m/%Y}"
    n_days = len(a["workdays"])

    # ---------------- TechDays (data)
    td = wb.active
    td.title = "TechDays"
    header(td, 1, ["Technician", "Date", "Day", "First bench start", "Last bench finish", "Hours first to last",
                   "Bench hours logged", "Bench minutes logged", "Bench visits", "Repairs finished",
                   "Quote assessments finished", "Bench jobs finished", "Gaps over 30 min", "Longest gap (min)",
                   "Stock preparations finished", "Jobs finished"],
           [16, 12, 7, 11, 11, 11, 11, 11, 9, 10, 12, 10, 9, 10, 12, 10])
    for i, r in enumerate(a["tech_days"], 2):
        put(td, i, 1, r["tech"])
        put(td, i, 2, r["day"], "dd/mm/yyyy")
        put(td, i, 3, r["day"].strftime("%a"))
        put(td, i, 4, r["first"].time().replace(microsecond=0), "hh:mm")
        put(td, i, 5, r["last"].time().replace(microsecond=0), "hh:mm")
        put(td, i, 6, round(r["span_h"], 2), "0.0")
        put(td, i, 7, f"=H{i}/60", "0.0")
        put(td, i, 8, round(r["bench_min"], 1), "0")
        put(td, i, 9, r["visits"], "0")
        put(td, i, 10, r["repairs"], "0")
        put(td, i, 11, r["quotes"], "0")
        put(td, i, 12, r["repairs"] + r["quotes"] + r["stock_bench"], "0")
        put(td, i, 13, sum(1 for g in r["gaps"] if g > 30), "0")
        put(td, i, 14, round(max(r["gaps"]), 0) if r["gaps"] else 0, "0")
        put(td, i, 15, r["stock_bench"] + r["stock_other"], "0")
        put(td, i, 16, f"=J{i}+K{i}+O{i}", "0")
    td_last = len(a["tech_days"]) + 1
    td.freeze_panes = "C2"
    td.auto_filter.ref = f"A1:P{td_last}"
    td.cell(row=1, column=12).comment = Comment("Jobs that left a bench status finished: repairs, quote assessments and stock "
                                                "preparations done on a bench. The base for minutes per job.", "Analysis")
    td.cell(row=1, column=15).comment = Comment("Machines moved to 'BRC Stock Ready For Sale' by this person, with or without "
                                                "a bench status first.", "Analysis")
    rng = lambda col: f"TechDays!${col}$2:${col}${td_last}"  # noqa: E731

    # ---------------- Daily
    dl = wb.create_sheet("Daily")
    dl["A1"] = "Daily workshop flow"
    dl["A1"].font = F_TITLE
    note(dl, 2, f"{period}, working days only. Arrivals and starts count machines that came through Queue or Nes-Queue. "
                "Jobs finished counts repairs, quote assessments and stock preparations, including work that did not come "
                "through Queue.")
    header(dl, 4, ["Date", "Day", "Machines arriving into Queue", "Machines started on a bench", "Jobs finished",
                   "Queue at close of day", "Technicians with logged work", "Bench hours logged",
                   "Jobs per technician", "Bench hours per technician"], [12, 7, 13, 13, 12, 12, 13, 11, 12, 12])
    for i, r in enumerate(a["daily"], 5):
        put(dl, i, 1, r["day"], "dd/mm/yyyy")
        put(dl, i, 2, r["day"].strftime("%a"))
        for c, k in enumerate(["arrivals", "started", "finished", "stock", "techs"], 3):
            put(dl, i, c, r[k], "0")
        put(dl, i, 8, round(r["bench_h"], 1), "0.0")
        put(dl, i, 9, f"=IF(G{i}=0,0,E{i}/G{i})", "0.0")
        put(dl, i, 10, f"=IF(G{i}=0,0,H{i}/G{i})", "0.0")
    d0, d1 = 5, 4 + len(a["daily"])
    avg = d1 + 1
    put(dl, avg, 1, "Average per day", font=F_BOLD, fill=FILL_TOTAL)
    put(dl, avg, 2, None, fill=FILL_TOTAL)
    for c in range(3, 9):
        L = get_column_letter(c)
        put(dl, avg, c, f"=AVERAGE({L}{d0}:{L}{d1})", "0.0", F_BOLD, FILL_TOTAL)
    put(dl, avg, 9, f"=E{avg}/G{avg}", "0.0", F_BOLD, FILL_TOTAL)
    put(dl, avg, 10, f"=H{avg}/G{avg}", "0.0", F_BOLD, FILL_TOTAL)
    dl.freeze_panes = "C5"
    ch = LineChart()
    ch.add_data(Reference(dl, min_col=3, max_col=5, min_row=4, max_row=d1), titles_from_data=True)
    ch.set_categories(Reference(dl, min_col=1, min_row=d0, max_row=d1))
    style_chart(ch, "Machines arriving, machines started and jobs finished, per working day", "Date", "Jobs", 26, 10)
    ch.x_axis.number_format = "dd/mm"
    ch.x_axis.tickLblSkip = 2
    colour(ch, line=True)
    dl.add_chart(ch, f"A{avg + 3}")

    # ---------------- Summary (inputs first; other sheets refer to them)
    sm = wb.create_sheet("Summary", 0)
    PAID, TARGET = "Summary!$B$6", "Summary!$B$7"

    # ---------------- Technicians
    tc = wb.create_sheet("Technicians")
    tc["A1"] = "Technicians: output, bench time and capacity at target"
    tc["A1"].font = F_TITLE
    note(tc, 2, f"{period}. One row per person with logged work (bench visits or stock made ready for sale) on five or more days. Yellow cells are inputs: set the share of each "
                "person's day that is meant for bench work (100% = full-time bench). Columns to the right recalculate.", span=17)
    heads = ["Technician", "Days with logged work", "Jobs finished per day", "Repairs per day",
             "Quote assessments per day", "Stock preparations per day", "Bench hours logged per day",
             "Typical first start", "Typical last finish", "Hours first to last", "Gaps over 30 min per day",
             "Bench minutes per bench job", "Pace index (1.00 = team median)",
             "Share of day meant for bench work", "Paid bench hours per day", "Logged as share of paid",
             "Jobs per day at target", "Change against now", "Bench log reliable", "Check", "Site"]
    header(tc, 4, heads, [16, 9, 10, 9, 11, 11, 11, 9, 9, 9, 9, 10, 11, 12, 10, 10, 10, 10, 10, 80, 16])
    by_tech = defaultdict(list)
    for r in a["tech_days"]:
        by_tech[r["tech"]].append(r)
    cells = defaultdict(list)
    for f in a["fixes"]:
        cells[(f["brand"], f["kind"])].append(f["mins"])
    total = lambda r: r["repairs"] + r["quotes"] + r["stock_bench"] + r["stock_other"]  # noqa: E731
    techs = sorted((t for t, rs in by_tech.items() if len(rs) >= 5),
                   key=lambda t: (sites.get(t, site_names[0]), -sum(total(r) for r in by_tech[t])))
    t0 = 5
    for i, t in enumerate(techs, t0):
        rs = by_tech[t]
        ratios = [f["mins"] / f["expected"] for f in a["fixes"] if f["tech"] == t and f["expected"]]
        pace = st.median(ratios) if len(ratios) >= 10 else None
        med_t = lambda key: time(*divmod(int(st.median(r[key].hour * 60 + r[key].minute for r in rs)), 60))  # noqa: E731
        crit = f'{rng("A")},$A{i}'
        put(tc, i, 1, t, font=F_BOLD)
        put(tc, i, 2, f"=COUNTIFS({crit})", "0")
        put(tc, i, 3, f'=AVERAGEIFS({rng("P")},{crit})', "0.0")
        put(tc, i, 4, f'=AVERAGEIFS({rng("J")},{crit})', "0.0")
        put(tc, i, 5, f'=AVERAGEIFS({rng("K")},{crit})', "0.0")
        put(tc, i, 6, f'=AVERAGEIFS({rng("O")},{crit})', "0.0")
        put(tc, i, 7, f'=AVERAGEIFS({rng("G")},{crit})', "0.0")
        put(tc, i, 8, med_t("first"), "hh:mm")
        put(tc, i, 9, med_t("last"), "hh:mm")
        put(tc, i, 10, f'=AVERAGEIFS({rng("F")},{crit})', "0.0")
        put(tc, i, 11, f'=AVERAGEIFS({rng("M")},{crit})', "0.0")
        put(tc, i, 12, f'=IF(SUMIFS({rng("L")},{crit})=0,0,SUMIFS({rng("H")},{crit})/SUMIFS({rng("L")},{crit}))', "0")
        put(tc, i, 13, round(pace, 2) if pace else "n/a", "0.00")
        put(tc, i, 14, 1.0, "0%", F_INPUT, FILL_INPUT)
        put(tc, i, 15, f"={paid[t]}*N{i}" if t in paid else f"={PAID}*N{i}", "0.0")
        if t in paid:
            tc.cell(row=i, column=15).comment = Comment(
                f"Uses {paid[t]:g} paid hours a day for this person (roster, paid_hours), not Summary B6.", "Analysis")
        put(tc, i, 16, f"=IF(O{i}=0,0,G{i}/O{i})", "0%")
        put(tc, i, 17, f"=IF(L{i}=0,0,O{i}*{TARGET}*60/L{i})", "0.0")
        put(tc, i, 18, f"=IF(C{i}=0,0,Q{i}/C{i}-1)", "0%")
        put(tc, i, 19, "No" if t in unreliable else "Yes", None, F_INPUT, FILL_INPUT, "center")
        put(tc, i, 20, notes.get(t) or f'=IF(AND(N{i}=1,G{i}<3),"Logs under 3 bench hours a day. Other duties? Set column N.","")',
            font=F_NOTE)
        put(tc, i, 21, sites.get(t, site_names[0]))
    t1 = t0 + len(techs) - 1
    tot, rel = t1 + 1, t1 + 2
    site_rows = {name: rel + 1 + k for k, name in enumerate(site_names)}
    ok = f',--($S${t0}:$S${t1}="Yes")'
    by_site = [(row, f"{name}, per working day", f',--($U${t0}:$U${t1}="{name}")') for name, row in site_rows.items()]
    for row, label, flag in [(tot, "Team, per working day", ""), (rel, "Team, reliable bench logs only", ok)] + by_site:
        put(tc, row, 1, label, font=F_BOLD, fill=FILL_TOTAL)
        put(tc, row, 2, (f"=SUMPRODUCT($B{t0}:$B{t1}{flag})" if flag else f"=SUM($B{t0}:$B{t1})") + f"/{n_days}",
            "0.0", F_BOLD, FILL_TOTAL)
        for c in (3, 4, 5, 6, 7, 15, 17):
            L = get_column_letter(c)
            put(tc, row, c, f"=SUMPRODUCT($B{t0}:$B{t1},{L}{t0}:{L}{t1}{flag})/{n_days}", "0.0", F_BOLD, FILL_TOTAL)
        for c in (8, 9, 10, 11, 12, 13, 14, 19, 20, 21):
            put(tc, row, c, None, fill=FILL_TOTAL)
        put(tc, row, 16, f"=IF(O{row}=0,0,G{row}/O{row})", "0%", F_BOLD, FILL_TOTAL)
        put(tc, row, 18, f"=IF(C{row}=0,0,Q{row}/C{row}-1)", "0%", F_BOLD, FILL_TOTAL)
    put(tc, tot, 12, f'=IF(SUM({rng("L")})=0,0,SUM({rng("H")})/SUM({rng("L")}))', "0", F_BOLD, FILL_TOTAL)
    tc.cell(row=4, column=2).comment = Comment(
        "Days in the period on which the person logged a bench visit or made stock ready for sale.", "Analysis")
    tc.cell(row=4, column=6).comment = Comment(
        "Machines moved to 'BRC Stock Ready For Sale' by this person. Counted as output at Nick's request (07/12/2026). "
        "Many have no bench time recorded.", "Analysis")
    tc.cell(row=4, column=7).comment = Comment(
        "Time with a job in 'On bench repair' or 'On bench quote'. Overlaps counted once.", "Analysis")
    tc.cell(row=4, column=12).comment = Comment(
        "Bench minutes divided by jobs that left a bench status finished. Stock made ready without a bench status is not "
        "in this figure.", "Analysis")
    tc.cell(row=4, column=13).comment = Comment(
        "Like for like speed. Each job's bench minutes divided by the team median for the same model and job type "
        "(same brand when the model has under 10 jobs); the figure is the person's median ratio. Below 1.00 is faster than "
        "the team. Calculated from the bench visits, not a formula.", "Analysis")
    tc.cell(row=4, column=14).comment = Comment(
        "INPUT. Assumed 100% for everyone. Lower it for people with counter, field, parts or supervision duties.", "Analysis")
    tc.cell(row=4, column=17).comment = Comment(
        "Paid bench hours x target share of paid hours on a bench (Summary B7) x 60 / the person's own minutes per bench job. "
        "Same pace as now, with more of the paid day on the bench.", "Analysis")
    tc.cell(row=4, column=19).comment = Comment(
        "INPUT. 'No' where the on-bench status does not record the person's real bench time (for example they set it late, "
        "or do work that is not logged against a job). 'No' rows are left out of the second team row.", "Analysis")
    nr = rel + len(site_names) + 2
    for text in [
        "Team rows: columns B to G and O to Q are totals per working day (people x days worked), not averages of the rows above.",
        "Typical first start and last finish are medians of each person's days. Job mix differs between people, so compare "
        "'Jobs finished per day' with care; the pace index is the like for like measure.",
        "Jobs per day at target is only meaningful once column N is set for people with other duties. It can also exceed the "
        "machines that arrive: see Summary for the comparison with inflow."]:
        note(tc, nr, text, span=19)
        nr += 1
    tc.freeze_panes = "B5"
    c1 = BarChart()
    c1.type = "bar"
    c1.add_data(Reference(tc, min_col=7, min_row=4, max_row=t1), titles_from_data=True)
    c1.set_categories(Reference(tc, min_col=1, min_row=t0, max_row=t1))
    style_chart(c1, "Bench hours logged per day worked, by technician", "", "Hours", 16, 12)
    c1.legend = None
    c1.gapWidth = 60
    c1.x_axis.scaling.orientation = "maxMin"
    c1.x_axis.tickLblSkip = 1
    colour(c1)
    tc.add_chart(c1, f"A{nr + 1}")
    c2 = BarChart()
    c2.type = "bar"
    c2.add_data(Reference(tc, min_col=4, max_col=6, min_row=4, max_row=t1), titles_from_data=True)
    c2.set_categories(Reference(tc, min_col=1, min_row=t0, max_row=t1))
    c2.grouping, c2.overlap = "stacked", 100
    style_chart(c2, "Jobs finished per day worked, by technician", "", "Jobs per day", 16, 12)
    c2.gapWidth = 60
    c2.x_axis.scaling.orientation = "maxMin"
    c2.x_axis.tickLblSkip = 1
    colour(c2)
    tc.add_chart(c2, f"J{nr + 1}")

    # ---------------- Fix times
    fx = wb.create_sheet("FixTimes")
    fx["A1"] = "Fix times: minutes on the bench per job"
    fx["A1"].font = F_TITLE
    note(fx, 2, f"{period}. Minutes a job sat in 'On bench repair' or 'On bench quote', summed over same-day visits, for jobs that "
                "left the bench finished. Statistics are calculated from the BenchVisits sheet and are not formulas.", span=9)
    header(fx, 4, ["Brand", "Job type", "Jobs", "Quarter are under (min)", "Median (min)", "Quarter are over (min)", "Mean (min)"],
           [22, 18, 8, 12, 10, 12, 10])
    r = 5
    for (brand, kind), v in sorted(cells.items(), key=lambda kv: -len(kv[1])):
        if len(v) < 5:
            continue
        put(fx, r, 1, brand)
        put(fx, r, 2, kind)
        for c, val in enumerate([len(v), pct(v, .25), st.median(v), pct(v, .75), st.mean(v)], 3):
            put(fx, r, c, round(val, 1) if c > 3 else val, "0" if c > 3 else "0")
        r += 1
    r += 1
    fx.cell(row=r, column=1, value="Models with 10 or more repairs").font = F_BOLD
    r += 1
    header(fx, r, ["Model", "Brand", "Repairs", "Quarter are under (min)", "Median (min)", "Quarter are over (min)", "Mean (min)"])
    models = defaultdict(list)
    for f in a["fixes"]:
        if f["kind"] == "Repair" and f["model"]:
            models[(f["model"], f["brand"])].append(f["mins"])
    r += 1
    for (model, brand), v in sorted(models.items(), key=lambda kv: -len(kv[1])):
        if len(v) < 10:
            continue
        put(fx, r, 1, model)
        put(fx, r, 2, brand)
        for c, val in enumerate([len(v), pct(v, .25), st.median(v), pct(v, .75), st.mean(v)], 3):
            put(fx, r, c, round(val, 1) if c > 3 else val, "0")
        r += 1
    r += 1
    fx.cell(row=r, column=1, value="Median repair minutes by technician (5 or more repairs of that brand)").font = F_BOLD
    r += 1
    top = [b for (b, k), v in sorted(cells.items(), key=lambda kv: -len(kv[1])) if k == "Repair"][:2]
    header(fx, r, ["Technician"] + [f"{b} median (min)" for b in top] + [f"{b} repairs" for b in top])
    m0 = r + 1
    r += 1
    for t in techs:
        vals = [[f["mins"] for f in a["fixes"] if f["tech"] == t and f["kind"] == "Repair" and f["brand"] == b] for b in top]
        if not any(len(v) >= 5 for v in vals):
            continue
        put(fx, r, 1, t)
        for c, v in enumerate(vals, 2):
            put(fx, r, c, round(st.median(v), 0) if len(v) >= 5 else None, "0")
        for c, v in enumerate(vals, 2 + len(top)):
            put(fx, r, c, len(v), "0")
        r += 1
    m1 = r - 1
    c3 = BarChart()
    c3.type = "bar"
    c3.add_data(Reference(fx, min_col=2, max_col=1 + len(top), min_row=m0 - 1, max_row=m1), titles_from_data=True)
    c3.set_categories(Reference(fx, min_col=1, min_row=m0, max_row=m1))
    style_chart(c3, "Median repair minutes by technician and brand", "", "Minutes", 16, 13)
    c3.gapWidth = 60
    c3.x_axis.title = None
    c3.x_axis.scaling.orientation = "maxMin"
    c3.x_axis.tickLblSkip = 1
    colour(c3)
    fx.add_chart(c3, "I4")

    # ---------------- Turnaround
    ta = wb.create_sheet("Turnaround")
    ta["A1"] = "Turnaround: arrival in Queue to repair finished"
    ta["A1"].font = F_TITLE
    note(ta, 2, f"Machines that entered Queue or Nes-Queue from {a['start'] - timedelta(days=25):%d/%m/%Y}. Business days, Monday to Friday. "
                f"The on-time test uses only machines that arrived at least {TAT_TARGET} business days before {a['end']:%d/%m/%Y}. "
                "Calculated from the status history; not formulas.", span=10)
    header(ta, 4, ["Group", "Machines", "Median days to first bench", "9 in 10 on a bench within (days)",
                   "Median days to repair finished", "9 in 10 repaired within (days)", "Arrived early enough to test",
                   f"Repaired within {TAT_TARGET} business days", "Share of all tested", "Share of those repaired on a bench"],
           [34, 10, 12, 13, 12, 12, 13, 13, 11, 13])
    flow = [f for f in a["flow"] if f["arrived"].date() >= a["start"] - timedelta(days=25) and f["arrived"].date() <= a["end"]]
    cutoff = a["end"]
    while business_days(cutoff, a["end"]) < TAT_TARGET:
        cutoff -= timedelta(days=1)
    groups = [("All machines", lambda f: True),
              ("Main queue", lambda f: f["queue"] == "Main queue"),
              ("Nespresso queue", lambda f: f["queue"] == "Nespresso queue"),
              ("Warranty (De'Longhi, Breville, Nespresso accounts)", lambda f: f["account"] != "Other" and f["account"] not in ext),
              ("  De'Longhi account", lambda f: f["account"] == "De'Longhi"),
              ("  Breville account", lambda f: f["account"] == "Breville"),
              ("  Nespresso account", lambda f: f["account"] == "Nespresso"),
              *([("Extended warranty", lambda f: f["account"] in ext)] if ext else []),
              *[(f"  {name}", lambda f, name=name: f["account"] == name) for name in ext],
              ("Other customers, quote needed", lambda f: f["account"] == "Other" and f["quoted"]),
              ("Other customers, no quote", lambda f: f["account"] == "Other" and not f["quoted"])]
    tat_rows = {}
    for i, (label, test) in enumerate(groups, 5):
        g = [f for f in flow if test(f)]
        wait = [business_days(f["arrived"].date(), f["first_bench"].date()) for f in g if f["first_bench"]]
        tat = [business_days(f["arrived"].date(), f["done"].date()) for f in g if f["done"]]
        elig = [f for f in g if f["arrived"].date() <= cutoff]
        hit = [f for f in elig if f["done"] and business_days(f["arrived"].date(), f["done"].date()) <= TAT_TARGET]
        repaired = [f for f in elig if f["done"]]
        tat_rows[label] = dict(n=len(g), wait=st.median(wait) if wait else None, tat=st.median(tat) if tat else None,
                               share=len(hit) / len(elig) if elig else None, share_rep=len(hit) / len(repaired) if repaired else None)
        put(ta, i, 1, label, font=F_BOLD if not label.startswith("  ") else F_BASE)
        put(ta, i, 2, len(g), "0")
        put(ta, i, 3, st.median(wait) if wait else None, "0.0")
        put(ta, i, 4, pct(wait, .9), "0")
        put(ta, i, 5, st.median(tat) if tat else None, "0.0")
        put(ta, i, 6, pct(tat, .9), "0")
        put(ta, i, 7, len(elig), "0")
        put(ta, i, 8, len(hit), "0")
        put(ta, i, 9, f"=IF(G{i}=0,0,H{i}/G{i})", "0%")
        put(ta, i, 10, len(hit) / len(repaired) if repaired else None, "0%")
    nr = 5 + len(groups) + 1
    for text in [
        "'Repair finished' is the last time the job left 'On bench repair' for a status other than Test, Parts On Order or another bench status.",
        "'Share of all tested' counts every machine with no bench repair recorded as a miss. Many of those were closed another way "
        "(replaced, disposed, quote rejected), so the true figure lies between the two share columns.",
        "This measures arrival to repair finished. It does not include dispatch or collection."]:
        note(ta, nr, text, span=10)
        nr += 1
    ta.freeze_panes = "B5"

    # ---------------- Extended warranty
    ext_rows = None
    ev = [x for x in a["visits"] if x["account"] in ext]
    if ev:
        xw = wb.create_sheet("ExtendedWarranty")
        xw["A1"] = "Extended warranty jobs: bench hours per job"
        xw["A1"].font = F_TITLE
        note(xw, 2, f"{period}. Third-party extended warranty work (Nick, 07/12/2026). Square Trade pays a fixed fee per job, so "
                    "bench hours per job set the return on each one; the other providers now vary in price (Adam, 16/12/2026). "
                    "Square Trade and Lumley have no quote step. Brightside claims, raised by Harvey Norman stores, are assessed and then approved before "
                    "repair. Bench hours are formulas over "
                    "the BenchVisits sheet. Job counts are distinct jobs with a bench visit in the period and are not formulas.", span=8)
        header(xw, 4, ["Account", "Jobs on a bench", "Bench hours", "Bench hours per job"], [34, 16, 14, 14, 16, 18])
        a0 = 5
        for i, name in enumerate(ext, a0):
            put(xw, i, 1, name)
            put(xw, i, 2, len({x["card"] for x in ev if x["account"] == name}), "0")
            put(xw, i, 3, f"=SUMIFS(BenchVisits!$F:$F,BenchVisits!$L:$L,$A{i})/60", "0.0")
            put(xw, i, 4, f"=IF(B{i}=0,0,C{i}/B{i})", "0.00")
        a1 = a0 + len(ext) - 1
        put(xw, a1 + 1, 1, "All extended warranty", font=F_BOLD)
        put(xw, a1 + 1, 2, len({x["card"] for x in ev}), "0", F_BOLD)
        put(xw, a1 + 1, 3, f"=SUM(C{a0}:C{a1})", "0.0", F_BOLD)
        put(xw, a1 + 1, 4, f"=IF(B{a1 + 1}=0,0,C{a1 + 1}/B{a1 + 1})", "0.00", F_BOLD)
        ext_rows = a1 + 1
        h0 = a1 + 4
        xw.cell(row=h0 - 1, column=1, value="By technician (work credited to the technician assigned to the job)").font = F_BOLD
        header(xw, h0, ["Technician", "Site", "Jobs on a bench", "Bench hours", "Bench hours per job", "Share of these jobs"])
        per = defaultdict(set)
        for x in ev:
            per[x["tech"]].add(x["card"])
        order = sorted(per, key=lambda k: -len(per[k]))
        t0 = h0 + 1
        t1 = t0 + len(order) - 1
        for i, name in enumerate(order, t0):
            put(xw, i, 1, name)
            put(xw, i, 2, sites.get(name, "Main workshop"))
            put(xw, i, 3, len(per[name]), "0")
            put(xw, i, 4, f"=SUMPRODUCT(SUMIFS(BenchVisits!$F:$F,BenchVisits!$B:$B,$A{i},BenchVisits!$L:$L,$A${a0}:$A${a1}))/60", "0.0")
            put(xw, i, 5, f"=IF(C{i}=0,0,D{i}/C{i})", "0.00")
            put(xw, i, 6, f"=IF(SUM(C${t0}:C${t1})=0,0,C{i}/SUM(C${t0}:C${t1}))", "0%")
        nr2 = t1 + 2
        for text in [
            "A job two technicians worked on counts once for each, so the technician rows can add to more than the account total.",
            "Technicians repair different machines, so this table does not compare like with like. Patrick H repairs the Barista "
            "range and De'Longhi automatics and no Oracle or Dual Boiler machines; JP R, Khan Q, Scott P and Kyle B repair those. "
            "Use the machine family tables below to compare.",
            "David L and Bailey F do not log real bench time (Technicians column S), so their hours per job are understated.",
            "Bench hours are those logged in the period only. A job that went on the bench again after the period is understated."]:
            note(xw, nr2, text, span=8)
            nr2 += 1
        nr2 += 1
        xw.cell(row=nr2, column=1, value="By machine family (5 or more jobs)").font = F_BOLD
        header(xw, nr2 + 1, ["Machine family", "Jobs on a bench", "Bench hours", "Bench hours per job"])
        fam_jobs = defaultdict(set)
        pair_jobs = defaultdict(set)
        for x in ev:
            fam_jobs[family(x["model"])].add(x["card"])
            pair_jobs[(family(x["model"]), x["tech"])].add(x["card"])
        fams = [f for f in sorted(fam_jobs, key=lambda f: -len(fam_jobs[f])) if len(fam_jobs[f]) >= 5 and f != "(no family)"]
        f0 = nr2 + 2
        for i, f in enumerate(fams, f0):
            put(xw, i, 1, f)
            put(xw, i, 2, len(fam_jobs[f]), "0")
            put(xw, i, 3, f"=SUMPRODUCT(SUMIFS(BenchVisits!$F:$F,BenchVisits!$N:$N,$A{i},BenchVisits!$L:$L,$A${a0}:$A${a1}))/60", "0.0")
            put(xw, i, 4, f"=IF(B{i}=0,0,C{i}/B{i})", "0.00")
        f1 = f0 + len(fams) - 1
        p0 = f1 + 3
        xw.cell(row=p0 - 1, column=1, value="Same machine family, by technician (3 or more jobs each)").font = F_BOLD
        header(xw, p0, ["Machine family", "Technician", "Jobs on a bench", "Bench hours", "Bench hours per job"])
        pairs = [k for k in sorted(pair_jobs, key=lambda k: (-len(fam_jobs[k[0]]), k[0], -len(pair_jobs[k]))) if len(pair_jobs[k]) >= 3 and k[0] in fams]
        for i, (f, who) in enumerate(pairs, p0 + 1):
            put(xw, i, 1, f)
            put(xw, i, 2, who)
            put(xw, i, 3, len(pair_jobs[(f, who)]), "0")
            put(xw, i, 4, f"=SUMPRODUCT(SUMIFS(BenchVisits!$F:$F,BenchVisits!$B:$B,$B{i},BenchVisits!$N:$N,$A{i},BenchVisits!$L:$L,$A${a0}:$A${a1}))/60", "0.0")
            put(xw, i, 5, f"=IF(C{i}=0,0,D{i}/C{i})", "0.00")
        note(xw, p0 + len(pairs) + 2, "Compare technicians within a machine family only. A family listed under one technician alone is repaired "
                                      "by that person only, so there is nobody to compare with.", span=8)
        if fams:
            cx = BarChart()
            cx.type = "bar"
            cx.add_data(Reference(xw, min_col=4, min_row=f0 - 1, max_row=f1), titles_from_data=True)
            cx.set_categories(Reference(xw, min_col=1, min_row=f0, max_row=f1))
            style_chart(cx, "Extended warranty: bench hours per job, by machine family", "", "Bench hours per job", 18, 11)
            cx.legend = None
            cx.x_axis.title = None
            cx.gapWidth = 60
            cx.x_axis.scaling.orientation = "maxMin"
            cx.x_axis.tickLblSkip = 1
            colour(cx)
            xw.add_chart(cx, "H4")
        xw.freeze_panes = "B5"

    # ---------------- BenchVisits (data)
    bv = wb.create_sheet("BenchVisits")
    header(bv, 1, ["Job number", "Technician", "Date", "On bench", "Off bench", "Minutes", "Job type", "Left bench finished",
                   "Next status", "Brand", "Model", "Account", "Queue", "Machine family"], [11, 16, 12, 9, 9, 9, 17, 10, 30, 16, 18, 12, 16, 14])
    for i, x in enumerate(sorted(a["visits"], key=lambda x: x["t0"]), 2):
        put(bv, i, 1, int(x["card"]) if str(x["card"]).isdigit() else x["card"], "0")
        put(bv, i, 2, x["tech"])
        put(bv, i, 3, x["t0"].date(), "dd/mm/yyyy")
        put(bv, i, 4, x["t0"].time().replace(microsecond=0), "hh:mm")
        put(bv, i, 5, x["t1"].time().replace(microsecond=0), "hh:mm")
        put(bv, i, 6, round(x["mins"], 1), "0.0")
        put(bv, i, 7, x["kind"])
        put(bv, i, 8, "Yes" if x["final"] else "No")
        put(bv, i, 9, x["next"])
        put(bv, i, 10, x["brand"])
        put(bv, i, 11, x["model"])
        put(bv, i, 12, x["account"])
        put(bv, i, 13, x["queue"])
        put(bv, i, 14, family(x["model"]))
    bv.freeze_panes = "C2"
    bv.auto_filter.ref = f"A1:N{len(a['visits']) + 1}"

    # ---------------- Summary content
    sm["A1"] = "Bravo Repair Centre: bench baseline"
    sm["A1"].font = F_TITLE
    sm["A2"] = f"Period {period} ({n_days} working days). Source: Business Manager status history, read only, exported {a['export_day']:%d/%m/%Y}."
    sm["A2"].font = F_NOTE
    sm["A4"] = "Inputs (yellow cells: change these and the workbook recalculates)"
    sm["A4"].font = F_BOLD
    header(sm, 5, ["Input", "Value", "Comment"], [46, 14, 100])
    put(sm, 6, 1, "Paid bench hours per technician per day")
    put(sm, 6, 2, paid_hours, "0.0", F_INPUT, FILL_INPUT, "center")
    put(sm, 6, 3, "Confirmed by Nick, 07/12/2026: a 38-hour week (7.6 hours a day). A longer day for one person (Patrick H) is set in the roster and flows into Technicians column O.")
    put(sm, 7, 1, "Target share of paid hours on a bench")
    put(sm, 7, 2, target_share, "0%", F_INPUT, FILL_INPUT, "center")
    put(sm, 7, 3, "Confirmed by Nick, 07/12/2026. Allows for breaks, parts, testing, cleaning and admin.")
    sm["A9"] = "Key figures"
    sm["A9"].font = F_BOLD
    header(sm, 10, ["Measure", "Value", "How it is worked out"])
    D = f"Daily!{{}}{avg}"
    T = f"Technicians!{{}}{tot}"
    rows = [
        ("Machines arriving into Queue per day", f"={D.format('C')}", "0.0", "Average of Daily column C. The inflow of work."),
        ("Machines started on a bench per day", f"={D.format('D')}", "0.0", "Average of Daily column D. Matches inflow: the workshop keeps pace with what arrives."),
        ("Jobs finished per day", f"={D.format('E')}", "0.0", "Repairs, quote assessments and stock preparations (Daily column E). A quoted machine can count twice, on different days."),
        ("Queue at close of day", f"={D.format('F')}", "0", "Average machines still in Queue at the end of the day (Daily column F)."),
        ("Technicians with logged work per day", f"={D.format('G')}", "0.0", "People with a bench visit or a stock preparation that day (Daily column G)."),
        ("Jobs per technician per day", f"={D.format('I')}", "0.0", "Jobs finished divided by technicians with logged work."),
        ("Bench hours logged per day, whole team", f"={D.format('H')}", "0.0", "Time with a job in an on-bench status (Daily column H). The measured work content of a day."),
        ("Bench hours logged per technician per day", f"={D.format('J')}", "0.0", "Average over technicians on the bench that day."),
        ("Paid bench hours per day, whole team", f"={T.format('O')}", "0.0", "Days worked x paid hours (B6) x each person's bench share (Technicians column N, 100% for everyone until set)."),
        ("Logged bench time as a share of paid hours", f"={T.format('P')}", "0%", "Bench hours logged divided by paid bench hours. Rises as non-bench people are set below 100%."),
        ("Bench minutes per bench job", f"=Technicians!L{tot}", "0", "Bench minutes divided by jobs that left a bench status finished (TechDays columns H and L)."),
        ("Technicians needed for the same work at target", "=IF(B6*B7=0,0,B17/(B6*B7))", "0.0", "Bench hours logged per day divided by (paid hours x target share). Compare with technicians per day above."),
        ("Jobs per technician per day at target", "=IF(B22=0,0,B13/B22)", "0.0", "The same daily work spread over the technicians needed at target."),
        ("Logged share of paid hours, reliable bench logs only", f"=Technicians!P{rel}", "0%", "Logged bench hours divided by paid hours, leaving out people marked 'No' in Technicians column S. The better guide to spare capacity."),
        ("Jobs per technician per day, reliable bench logs only", f"=IF(Technicians!B{rel}=0,0,Technicians!C{rel}/Technicians!B{rel})", "0.0", "Jobs finished divided by technician-days, for the same people."),
    ]
    for name, row in site_rows.items():      # the two sites are separate factories, so each gets its own figures
        rows += [
            (f"{name}: technicians with logged work per day", f"=Technicians!B{row}", "0.0", "People based at this site (Technicians column U)."),
            (f"{name}: jobs finished per day", f"=Technicians!C{row}", "0.0", "Repairs, quote assessments and stock preparations by those people."),
            (f"{name}: jobs per technician per day", f"=IF(Technicians!B{row}=0,0,Technicians!C{row}/Technicians!B{row})", "0.0", "Jobs finished divided by technician-days at this site."),
            (f"{name}: bench hours logged per day", f"=Technicians!G{row}", "0.0", "Technicians column G, this site."),
            (f"{name}: logged bench time as a share of paid hours", f"=Technicians!P{row}", "0%", "Logged bench hours divided by paid hours, this site."),
        ]
    if ext_rows:
        rows += [
            ("Extended warranty: jobs on a bench in the period", f"=ExtendedWarranty!B{ext_rows}", "0",
             f"Jobs charged to {', '.join(ext)} with a bench visit in the period. See the ExtendedWarranty sheet."),
            ("Extended warranty: bench hours per job", f"=ExtendedWarranty!D{ext_rows}", "0.00",
             "Bench hours logged on those jobs divided by the jobs. Square Trade pays a fixed fee per job, so there fewer hours means a higher return per bench hour."),
        ]
    for i, (label, formula, fmt, how) in enumerate(rows, 11):
        put(sm, i, 1, label)
        put(sm, i, 2, formula, fmt, F_BOLD, None, "center")
        put(sm, i, 3, how)
    r = 11 + len(rows) + 1
    sm.cell(row=r, column=1, value="How to read this").font = F_BOLD
    for text in [
        "Bench time is measured from the moment a technician sets a job to 'On bench repair' or 'On bench quote' until its next status. "
        "Technicians do this reliably: 99% of bench visits start and finish on the same day, one job at a time.",
        "Time off the bench is not all idle. It includes lunch, breaks, fetching parts, machines running on Test, counter and phone work, "
        "field jobs and anything not logged against a job. The gap to paid hours is the upper limit on spare capacity, not a measure of it.",
        "Only jobs created in the 60 days before the export are included, so bench work on older jobs is missing. Output and bench hours "
        "are slightly understated.",
"Two rows do not record real bench time and are marked 'No' in Technicians column S: David L and Bailey F. Both set the bench "
        "status differently from the others and spend much of their time preparing stock for sale (Nick, 07/12/2026). Team bench hours "
        "and 'technicians needed' include only their logged time, so both are understated.",
        "The Nespresso factory is a separate site (Nick, 07/12/2026): Kevin Y, Jeff N, Brian Z, Hong D and Glenn L. It does the "
        "Nes-Queue jobs and the capsule machines booked in the main Queue (models starting EN, BNE, BVE). Compare people within a "
        "site, not across the two.",
        "Bench work is credited to the technician assigned to the job, not the login that set the on-bench status. Scott P's login "
        "starts jobs for Kyle B, Jesse J and JP R, and Glenn L worked under the David K login until 18/11/2026, so the login "
        "alone credits their work to the wrong person. Stock preparation is still counted by login.",
        "Stock preparation counts as output (Nick, 07/12/2026): a machine moved to 'BRC Stock Ready For Sale' by a rostered technician. "
        f"Moves by people not on the roster ({a['stock_other_users']} in the period) are left out. Kyle B is new and still learning, "
        "so a slower pace is expected on that row.",
        "Extended warranty is third-party work (Nick, 07/12/2026): Square Trade, Lumley and Brightside, and Assurant "
        "(Adam, 16/12/2026). Square Trade pays a fixed fee per job; the others now vary in price. Brightside claims are raised by Harvey Norman stores and are assessed and approved before repair. "
        "It is not manufacturer warranty and not customer-quoted work, so it has its "
        "own sheet and its own rows on the Turnaround sheet.",
        "Sheets: Daily (flow per day), Technicians (per person, with inputs), FixTimes (minutes by brand and model), "
        "Turnaround (arrival to repair), ExtendedWarranty (fixed-fee jobs), TechDays and BenchVisits (the underlying data)."]:
        r += 1
        c = sm.cell(row=r, column=1, value=text)
        c.font = F_BASE
        c.alignment = Alignment(wrap_text=True, vertical="top")
        sm.merge_cells(start_row=r, start_column=1, end_row=r, end_column=3)
        sm.row_dimensions[r].height = 30
    for i in range(6, 11 + len(rows)):
        sm.cell(row=i, column=3).alignment = Alignment(wrap_text=True, vertical="top")
    sm.sheet_view.showGridLines = False

    wb.move_sheet("TechDays", offset=5 if ext_rows else 4)
    for ws in wb.worksheets:
        ws.sheet_properties.tabColor = "0B5C7A" if ws.title not in ("TechDays", "BenchVisits") else "D9DEE3"
        if ws.title != "Summary":
            ws.sheet_view.showGridLines = False
        ws.page_setup.orientation = "landscape"
        ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
        ws.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
    out.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out)
    return tat_rows


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--jobs", required=True, type=Path, help="result of queries/history/1_jobs.sql (CSV)")
    ap.add_argument("--status", required=True, type=Path, help="result of queries/history/2_status_history.sql (CSV, with times)")
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--config", type=Path, default=ROOT / "config")
    ap.add_argument("--start", help="first day YYYY-MM-DD (default: five full weeks before the export)")
    ap.add_argument("--end", help="last day YYYY-MM-DD (default: the last full weekday in the export)")
    ap.add_argument("--paid-hours", type=float, default=7.6)
    ap.add_argument("--target-share", type=float, default=0.85)
    args = ap.parse_args()

    settings = yaml.safe_load((args.config / "settings.yaml").read_text(encoding="utf-8"))
    roster = yaml.safe_load((args.config / "technicians.yaml").read_text(encoding="utf-8"))
    names = {int(t["id"]): t["name"] for t in roster["technicians"]}
    accounts = {str(k): v for k, v in (settings.get("accounts") or {}).items()}
    extended = {str(k): v for k, v in (settings.get("extended_warranty") or {}).items()}
    with (args.config / "reference" / "statuses.csv").open(encoding="utf-8") as fh:
        statuses = {int(r["StatusCNTR"]): r["StatusName"] for r in csv.DictReader(fh)}
    jobs, seq = load(args.jobs, args.status)
    to_date = lambda s: datetime.strptime(s, "%Y-%m-%d").date() if s else None  # noqa: E731
    a = analyse(jobs, seq, names, settings.get("brand_aliases") or {}, {**accounts, **extended}, statuses,
                to_date(args.start), to_date(args.end))
    a["family_pattern"] = (settings.get("machine_family") or {}).get("pattern")
    a["extended"] = list(extended.values())      # extended warranty accounts (third-party work)
    unreliable = {t["name"] for t in roster["technicians"] if t.get("bench_log_reliable") is False}
    notes = {t["name"]: str(t["bench_note"]) for t in roster["technicians"] if t.get("bench_note")}
    paid = {t["name"]: float(t["paid_hours"]) for t in roster["technicians"] if t.get("paid_hours")}
    sites = {t["name"]: "Nespresso factory" for t in roster["technicians"] if t.get("site") == "nespresso"}
    build(a, args.out, args.paid_hours, args.target_share, unreliable, notes, paid, sites)
    print(f"{args.out}: {a['start']:%d/%m/%Y} to {a['end']:%d/%m/%Y}, {len(a['workdays'])} working days, "
          f"{len(a['tech_days'])} technician-days, {len(a['visits'])} bench visits")


if __name__ == "__main__":
    main()
