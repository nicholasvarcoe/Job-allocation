# Bravo Repair Centre: morning job allocation

Proposes each weekday morning's technician job allocation from the Business Manager Queue, and emails it for approval.

**Phase 1 (this repo): proposal only.** The program reads an export of the Queue and writes nothing to Business Manager. Phase 2 (approval capture, status writes, commit audit) is designed for but not built. See [Phase 2](#phase-2-not-built).

| | |
|---|---|
| Queue statuses | 10 "Queue" and 54 "Nes-Queue" |
| Send time | 6:00am Sydney, Monday to Friday |
| Recipient during build | Nick only |
| Data source today | Manual export of three read-only queries |
| Data source planned | Power BI, which is already connected to Business Manager |
| Sample output | `samples/proposal_2026-12-07.html` |
| Assumptions and open decisions | `docs/ASSUMPTIONS.md` |

## How a run works

1. **Extract.** Load the Queue export (`queries/daily`).
2. **Allocate.** Apply the rules in `config/rules.yaml` to the roster in `config/technicians.yaml`.
3. **Render.** Build the HTML email: load by technician, jobs grouped by technician, then unallocated and flagged jobs.
4. **Send.** Email it (only when `--send` is given).
5. **Log.** Write the input job set, the proposal, and the rule behind every decision to `runs/`.

## Setup

Python 3.10 or later.

```bash
pip install -e ".[dev]"
```

```bash
pytest
```

```bash
allocate check
```

Copy `config/settings.local.example.yaml` to `config/settings.local.yaml` and set the recipients, sender and mail server. That file is ignored by git. Mail credentials come from the environment variables `ALLOC_SMTP_USER` and `ALLOC_SMTP_PASSWORD`, never from a config file.

## Daily run (manual, while building)

STE-style procedure.

1. Open the Business Manager report screen.
2. Run `queries/daily/1_queue.sql`. Paste the result into sheet 1 of a new workbook.
3. Run `queries/daily/2_prior_jobs.sql`. Paste the result into sheet 2.
4. Run `queries/daily/3_parts.sql`. Paste the result into sheet 3.
5. Run `queries/daily/4_last_activity.sql`. Paste the result into sheet 4.
6. Keep the column headings in row 1 of each sheet. Sheet names do not matter.
7. Save the workbook as `data/latest.xlsx`.
8. Run the command below.

```bash
allocate run --send
```

Only the first query is required. Without queries 2 and 3, the rework rule uses the parent job link only and the parts rule has no part lines to test. Without query 4, the email has no "Last active" column.

### Who is away

The run happens before anyone logs in, so it cannot see who is in today. It works from three things:

| Source | How it is used |
|---|---|
| `leave` and `works` in `technicians.yaml` | Planned leave and regular days off. The technician gets no jobs |
| Reply to the morning email | Adam replies with who is away. Re-run with `--away` (below) |
| Last activity (query 4) | The email marks "check" beside anyone with no status change on their last working day. They still get jobs |

STE-style procedure for a re-run.

1. Read the reply to the morning email.
2. Run the command below with the names of the people who are away.
3. Send the new proposal.

```bash
allocate run --away "Jeff N, Saud A" --send
```

A first name is enough when only one enabled technician has it. The run log records who was left out. A leave feed from Xero can supply the same list later; it is not built.

Useful options:

| Option | Use |
|---|---|
| `--data PATH` | Read a different workbook, or a folder of CSV files |
| `--date YYYY-MM-DD` | Build the proposal for another date |
| `--out FILE` | Also save the email as an HTML file |
| `--eml FILE` | Also save the email as an unsent draft. Open the `.eml` file in Outlook to check it or send it by hand |
| `--plain-out FILE` | Also save a plain layout: headings and lists, no styling. Use it where the mail system strips styling, such as the Outlook connector |
| `--previous RUN_ID` | Carry jobs over from this run instead of the latest earlier run. `none` switches carry-over off. Default: the latest run up to `run_log.carry_over_max_days` (4) calendar days earlier |
| `--label "DRY RUN"` | Put a banner on the email and a tag in the subject |
| `--away "NAME, NAME"` | Leave these technicians out of this run only |
| `--send` | Send the email. Without it, nothing is sent |
| `--force` | Run on a day outside `schedule.weekdays` |

## Scheduling

The program does one run each time it is called. A scheduler calls it at 6:00am Sydney time, Monday to Friday. It also checks the weekday itself and does nothing on other days.

Windows Task Scheduler (set the server's time zone to Sydney, or use a Sydney-time trigger):

```bat
schtasks /Create /TN "Bravo job allocation" /SC WEEKLY /D MON,TUE,WED,THU,FRI /ST 06:00 /TR "C:\bravo-job-allocation\.venv\Scripts\allocate.exe --config C:\bravo-job-allocation\config run --send"
```

Linux cron:

```cron
CRON_TZ=Australia/Sydney
0 6 * * 1-5 cd /opt/bravo-job-allocation && .venv/bin/allocate run --send
```

Unattended scheduling needs an automatic data source. That is the Power BI step: `PowerBIDataSource` in `src/allocator/datasource.py` is a stub with the same interface as the file source, so nothing else changes when it is built.

## Config

Three files in `config/`. No rule values are held in code.

### `settings.yaml`

Queue statuses, account labels, brand aliases, capacity unit, email settings, privacy, run log folder.

| Key | Meaning |
|---|---|
| `queue.statuses` | Business Manager status numbers that count as Queue, each with a `stream` (`main` or `nespresso`) |
| `accounts` | Manufacturer charge-to account numbers and the label to show (De'Longhi 11451, Breville 21827, Nespresso 3075). A job on one of these is a warranty job |
| `extended_warranty` | Extended warranty account numbers and labels (Square Trade 218157, Lumley 10241, Brightside 8851; Assurant to be added). Square Trade is a fixed fee per job; the others vary in price (Adam, 16/12/2026). These jobs get the tag `extended_warranty`, their own bench-hour estimates and their own line in the email. Queue order and who gets the job do not change |
| `brand_aliases` | Misspelt manufacturer names and the name to use instead |
| `business.public_holidays` | Dates left out of business-day counts and the attendance check |
| `capacity.unit` | `bench_hours` (current) loads each technician by bench hours. `jobs` loads by `daily_capacity`, one unit a job |
| `capacity.paid_hours`, `capacity.target_share` | A full bench day = paid hours x target share (7.6 x 85% = 6.5 hours). Confirmed by Nick 07/12/2026 |
| `capacity.fix_times` | File with the bench hours a job is expected to use, by model and job class. See "Capacity in bench hours" |
| `capacity.overrun` | Bench hours the last job of the day may run past a technician's capacity |
| `capacity.default_effort` | Unit `jobs` only: capacity units one job uses, unless a rule sets `effort` |
| `privacy.redact_contact_details` | Strips emails, phone numbers and pasted contact blocks from fault text |
| `email.fault_chars` | Characters of fault text shown per job |

### `technicians.yaml`

One entry per technician. The current file is a **draft generated from 120 days of job history**, for Adam to correct.

| Field | Meaning |
|---|---|
| `id` | Business Manager employee number |
| `enabled` | `false` = never allocated |
| `streams` | Queues the technician works: `main`, `nespresso` |
| `site` | `main` (default) or `nespresso`. A job goes only to technicians at its site. The `site.nespresso_factory` rule in `rules.yaml` decides which jobs belong to the Nespresso factory |
| `brands` | Brand and level. 3 = main brand, 2 = regular, 1 = occasional. `"*": 1` = any brand |
| `daily_capacity` | Jobs a day. Used when `capacity.unit` is `jobs` |
| `bench_share` | Share of the paid day planned for Queue jobs on a bench. 1.0 = full-time bench. Used when `capacity.unit` is `bench_hours` |
| `families` | Machine families the person started 5 or more of in the last 5 weeks (BES980BSS and BES980BKS are both BES980). The `skills.family_experience` rule gives them those machines first; others can still take one when they are full. Window, threshold and the family pattern are under `machine_family` in `settings.yaml` |
| `pace` | Bench hours the person logs on their Queue jobs against the fix-time table's hours for the same jobs. Under 1.00 is faster. A job's hours are multiplied by it |
| `bench_hours` | Optional. Bench hours a day for this person, in place of paid hours x target share x `bench_share` |
| `paid_hours` | Optional. This person's paid hours a day, when not the standard in `settings.yaml` |
| `works_from_queue` | `true` = not given jobs. Everyone else is allocated first; the email lists what is left in Queue that fits this person's day. Jobs pinned to them (rework, already allocated in Business Manager) still go to them |
| `works` | Working days |
| `leave` | Date ranges away. `{from: 2026-12-21, to: 2027-01-04, note: annual leave}` |
| `excludes` | Conditions for jobs this technician must not get |
| `queue_status_id` | Phase 2: the technician's personal queue status |

Regenerate the draft from a workbook holding the results of discovery queries 5 and 6:

```bash
allocate roster-draft --workbook data/history.xlsx --out config/technicians.draft.yaml
```

### `rules.yaml`

Six sections, applied in this order. Every rule has an `id`, an `area` and `enabled`.

| Section | What it does | Rule areas it covers |
|---|---|---|
| `derive` | Sets attributes or tags on a job | data quality, balance, capacity |
| `hold` | Sends a job to the flagged list with a reason | parts, data quality |
| `priority` | Adds points; highest points are placed first | priority |
| `eligibility` | Hard filter on technician and job | skills and brand |
| `pin` | Sends a job straight to one technician | continuity |
| `score` | Chooses between eligible technicians | skills and brand, balance |

Capacity is always enforced. Pinned jobs (already allocated in Business Manager, or rework) claim their technician's capacity first.

### Capacity in bench hours

With `capacity.unit: bench_hours` the allocator fills each technician's bench hours, not a job count.

| Item | How it is set |
|---|---|
| Technician's bench hours | `paid_hours` x `target_share` x `bench_share`, or `bench_hours` when given |
| Job's bench hours | Looked up in `config/fix_times.yaml`: model, then machine family, then brand, then the class average. Class is warranty (manufacturer account), extended (extended warranty account) or other |
| Hours charged to the technician | Job's bench hours x the technician's `pace` |
| Email | Shows bench hours the Queue needs against bench hours rostered, and hours planned per technician |

A job's hours cover its whole life on the bench: the first day and any later visit (repair after a quote is accepted, return from test). The allocator cannot see follow-on work waiting with each technician, so it charges the whole job on the day it is allocated. Over a run of days the two come to the same total.

Rebuild the fix-time table from a fresh history extract:

```bash
python analysis/fix_times.py --jobs jobs.csv --status status_history.csv
```

It writes `config/fix_times.yaml` and prints, per technician, the figures behind `pace` and `bench_share` and the `families` list. Those three are set by hand in `technicians.yaml`. To go back to job counts, set `capacity.unit: jobs`.

Adding or changing a rule needs no code change, as long as it uses an existing rule type:

| Section | Types |
|---|---|
| `derive`, `hold`, `priority` | Any condition (`when:`). `priority` also has `type: per_unit` (points per day, hour and so on) and `type: turnaround` (points that rise as a job nears its turnaround target) |
| `eligibility` | `stream_skill`, `brand_skill`, `tech_excludes` |
| `pin` | `preallocated`, `continuity` |
| `score` | `brand_level`, `load_balance`, `spread_tag`, `prefer_specialist` |

Conditions are written in YAML. The job fields and tests available are listed at the top of `rules.yaml`. Example:

```yaml
- id: priority.square_trade_urgent
  area: priority
  enabled: true
  when: {is_urgent: true, fault: {contains: "SQUARE TRADE"}}
  points: 20
  note: Square Trade urgent job
```

### Warranty turnaround

A job charged to a manufacturer account (De'Longhi, Breville, Nespresso) is tagged `warranty`. The rule `priority.warranty_turnaround` then scores it against the turnaround target.

| Setting | Value now | Meaning |
|---|---|---|
| `target_days` | 5 | Days from the machine arriving to the repair being completed. Confirmed by Nick |
| `targets_by_account` | none | Optional different target for one account |
| `day_count` | business | Monday to Friday, less `business.public_holidays` in `settings.yaml` |
| `base_points`, `max_points` | 10, 45 | Points on the day of arrival, and at or past the target. Placeholders for Adam |
| `at_risk_days_left` | 1 | The email marks the job from this many days left |

The clock starts on the day the job entered Queue. The email shows `TAT 1 DAY`, `TAT DUE` or `TAT OVERDUE` under the job number, and a summary line above the technician table. Non-warranty jobs keep the days-in-Queue rule (`priority.age_in_queue`).

A new rule *type* (a new kind of logic) is a small function in `src/allocator/engine.py`.

## History extract (for fix times and back-testing)

Two read-only queries in `queries/history/` pull 60 days of jobs and their status changes (change `INTERVAL 60 DAY` in both files to widen it). They are run by hand, on request, not daily.

| Query | One row per | Used for |
|---|---|---|
| `1_jobs.sql` | Job created in the last 60 days | Brand, model, account, technician, labour allowance |
| `2_status_history.sql` | Status change on those jobs | Arrival, start on bench, parts and quote waits, completion |

Export each result as a CSV file, then build the bench baseline workbook:

```bash
python analysis/bench_baseline.py --jobs jobs.csv --status status_history.csv --out dist/bench_baseline.xlsx
```

The workbook shows daily flow, output and bench hours per technician, fix times by brand and model, and turnaround. It holds per-person figures, so `dist/` is ignored by git.

## Run log

One folder per run in `runs/`, named by run id (`YYYYMMDD-HHMMSS`, Sydney time).

| File | Content |
|---|---|
| `input_jobs.json` | The job set the rules saw |
| `proposal.json` | One record per job: decision, technician, every rule applied with its points or score, and the other candidates considered |
| `proposal.html` | The email |
| `run.json` | Run time, data source, config fingerprint, counts, email outcome, `database_writes: 0` |

`runs/index.jsonl` has one line per run. `runs/` and `data/` are ignored by git because they hold live job data.

## Phase 2 (not built)

The design leaves room for it:

- Every proposal record carries `job_id`, `from_status_id`, and empty `approval` and `commit` fields.
- `approval.json` and `commit.json` will sit in the same run folder, keyed by run id and job id, so proposed, approved and committed can be compared job by job. Adam's amendments become the tuning data for the rules.
- Each technician has a `queue_status_id`. Once set, jobs in that status are read as carry-over and count against capacity. The data source already accepts a carry-over table (`TechCNTR`, `CarryOverUnits`).
- The commit step must guard each write: change a job only if it is still in status 10 or 54.

Open before Phase 2: how Business Manager expects status changes to be written. See `docs/ASSUMPTIONS.md`.

## Repo layout

```
config/            settings, roster, rules, status reference list
queries/daily/     the four read-only extracts for each run
queries/discovery/ the read-only queries used to learn the schema and draft the roster
src/allocator/     conditions, engine, data sources, renderer, mailer, run log, CLI
tests/             19 tests
samples/           dry run output
docs/              assumptions and decisions
```
