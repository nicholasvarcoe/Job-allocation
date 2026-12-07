# Assumptions and decisions for Nick

Phase 1, as at 07/12/2026. Dry run: `samples/proposal_2026-12-07.html`.

## What the dry run showed

| Measure | Result |
|---|---|
| Jobs in Queue and Nes-Queue | 133 |
| Allocated | 65, to 14 technicians |
| Over capacity, stay in Queue | 40 (6 main workshop, all Oracle or Dual Boiler machines; 34 Nespresso factory), plus 1 Fellow job assigned to Brian Z beyond his hours |
| Flagged for review | 27 (26 stale, 1 handling instruction) |
| Sent back to a previous technician | 11 (7 rework, 4 already allocated in Business Manager) |
| Warranty jobs to allocate | 61. None overdue, 3 due today, 1 with one day left. All 4 allocated |
| By site | Main workshop: 30 of 36 jobs allocated; 54 bench hours needed, 43 rostered, 35 planned. Nespresso factory: 35 of 70; 67 needed, 28 rostered |
| By job type | Manufacturer warranty 31 of 61 allocated; extended warranty 13 of 14; customer-paid and other 21 of 31 |
| Bench hours | The 106 allocatable jobs need 121 bench hours. 14 technicians are rostered with 71. The proposal plans 64. In the main workshop the limit is who repairs Oracle and Dual Boiler machines: Patrick H has 2.7 hours unplanned while six of those machines wait |
| Database writes | 0 |

Capacity is counted in bench hours from 07/12/2026 (Nick). A full bench day is 6.5 hours: 85% of 7.6 paid hours. The roster assumes all 14 enabled technicians are in. Over 02/11 to 04/12/2026 an average of 10.9 logged work on a given day, so leave must be entered in `technicians.yaml` or the proposal will load people who are away.

## Facts confirmed from the data

| Item | Finding |
|---|---|
| Platform | Business Manager on MySQL. Read through an existing read-only login |
| Queue | `sales.StatusCNTR` 10 = "Queue", 54 = "Nes-Queue" |
| How jobs reach Queue | From Waiting Arrival, New, or Nes-BrownBox-waiting-arrival. No queued job came back from a later status |
| Assignment field | `sales.PrimaryAllocatedToCNTR` holds the technician on completed jobs. It is blank on almost all queued jobs |
| Parts | Queued jobs have no stocked part lines. Parts are added after diagnosis, and waiting jobs sit in "Parts On Order" |
| Rework | `IsRepeatRepair`, the parent job link, and a serial number match all identify earlier jobs and who did them |
| Availability | The working-day and leave fields on the staff record are blank for everyone |
| Job age | "Days" counts from the day the job entered Queue. For 104 of the 107 live jobs that is the day the machine arrived, so it is also days on hand. `sales.DateIn` is not reliable for this: on 15 jobs it holds the booking date while the machine was still in transit |

## Assumptions made

| # | Assumption | Effect if wrong |
|---|---|---|
| 1 | The technician recorded on a completed job is the person who repaired it | Roster skills and capacities are drafted from the wrong people |
| 2 | Daily capacity = jobs in the last 120 days divided by working days | Includes work that never came through Queue, and understates anyone who started recently |
| 3 | Brand level is set from share of a technician's history: 40% or more = 3, 15% or more = 2, otherwise 1 | Brand strength scoring favours the wrong people |
| 4 | A technician works the Nespresso queue if they have 10 or more jobs in Nespresso statuses | Finished Nespresso jobs that end in "Completed" are not counted, so some Nespresso technicians may be missing |
| 5 | Technicians whose history is field or commercial brands only are set `enabled: false` | Eight people drafted out: Peter E, Victor F, Hien T, Tim B, Harvey W, Mike L, Jerome R, Adam S |
| 6 | A job is rework when the same machine was completed in the last 90 days | A wider window sends more jobs back to the original technician |
| 7 | A job in Queue for 60 days or more is stale and is flagged, not allocated | 26 jobs today, dated 2017 to 2022 |
| 8 | "Hard" job = labour allowance of 2.5 hours or more | Placeholder only, to show the balance rule working |
| 9 | Priority points: urgent 50, repeat repair 30, warranty turnaround 10 rising to 45 at the target, other jobs 3 a day in Queue up to 30 | Placeholders for Adam |
| 9a | A warranty job is any job charged to De'Longhi, Breville or Nespresso (confirmed by Nick). Target is 5 business days, arrival to repair completed (confirmed by Nick) | An in-warranty job booked under a private customer is not treated as warranty |
| 9b | The turnaround clock starts the day the job entered Queue | Right for 104 of 107 live jobs. A job that sat in another status after arriving shows fewer days than it has really had |
| 10 | A job uses the bench hours measured for its model and class (warranty, extended warranty or other), 02/11 to 04/12/2026. Model when 15 or more jobs, else machine family (BES980BSS and BES980BKS are both BES980), else brand, else the class average (0.89 hours warranty, 0.97 extended warranty, 1.39 other) | 34 of 133 jobs today matched a model, 85 a brand, 14 the average. A brand average hides big differences: a BES980 takes 3.1 hours, a BES870 0.5 to 0.75 |
| 10a | A job's hours cover its whole life (first bench day plus later visits) and are charged on the day it is allocated | Right over a run of days. On one day it overstates quote jobs just allocated and ignores accepted quotes waiting. A carry-over query would fix this |
| 10b | `pace` = bench hours a technician logged on their Queue jobs, against the table's hours for the jobs they started. It is set so the plan, at the hours they log now, gives the jobs they start now. David L and Bailey F are set to 1.00 because their bench logs are not reliable | A slow pace can be job mix the model lookup does not catch. Hong D is 1.75 |
| 10c | `bench_share`: 0.5 for David L and Bailey F (Nick). DRAFTS from data: Brian Z 0.4, Khan Q and Saud A 0.6 (stock jobs), Jesse J 0.35 (bench hours on his own jobs). Scott P is 0.7, confirmed by Nick: he also hands out jobs to Kyle B, Jesse J and JP R. Kyle B is full-time bench. Glenn L is full-time bench (Nick); his pace comes from the David K login, which recorded his bench work until 18/11/2026. Jasper N, Anita S and David K have left and are switched off (Nick, 07/12/2026) | Each draft changes how many jobs that person gets. Nick or Adam to confirm |
| 10d | Patrick H is allocated like everyone else, at 10.4 paid hours a day (Nick: 50 to 54 a week), so 8.8 bench hours. 'Works from the Queue' was tried and backed out on 07/12/2026; the option stays in the roster, switched off. Kevin Y is on a standard 7.6-hour weekday; his extra hours are Saturdays | Patrick's role is still to be decided. Nick's working definition of a high-profit job is a customer-paid job (not charged to De'Longhi, Breville or Nespresso); no rule uses it yet. 162 of 565 such jobs in the period are warranty class 3 and mostly not quoted, so they may not be customer-paid |
| 10g | Bench work is credited to the technician assigned to the job, not the login. Scott P's login sets the on-bench status on jobs assigned to Kyle B (79 visits), JP R (26) and Jesse J (22); the David K login recorded Glenn L's work | If the assigned technician is changed after the work, the credit moves with it. 1,480 of 1,697 bench visits have login and assigned technician the same |
| 10h | **Machine families.** Technicians repair different machines: in five weeks Patrick H started 138 of the 183 Barista-range jobs (BES870 to BES881) and none of the 174 Oracle and Dual Boiler jobs (Scott P 63, Kyle B 48, JP R 39, Jesse J 13, Khan Q 11). Nick 07/12/2026: keep Patrick off Oracle and Dual Boiler machines; for everyone, technicians who repaired a family get it first, and others can still take it when they are full. A technician's `families` are those with 5 or more jobs started in 5 weeks. `pace` is now measured within families, so it compares like with like | Nick: five weeks is long enough for now; the window stays open to review (`machine_family` in settings). Refresh `families` and `pace` from `analysis/fix_times.py` when the history is re-extracted |
| 10i | **Scott P should get Oracles** (Nick 07/12/2026). A technician who repairs Oracle or Dual Boiler machines is kept for them while one still waiting fits their day; other jobs go to someone else first (`skills.hold_for_oracle`). A preference: if nobody else can take the other job, the held technician still does | No change on the 07/12 export. Scott P's two Sunbeam jobs are rework of his own earlier jobs, which the rework rule returns to him, and his day is 4.5 bench hours at a 70% bench share. Open: should rework of a job finished up to 90 days ago still go back to the same technician, and should Scott's bench share rise? |
| 10e | Saud A does not work Fridays (no activity on any Friday in the period) | Confirm |
| 10f | Attendance: everyone enabled is assumed in unless on `leave`, on a day off, or named with `--away`. The email marks "check" beside anyone with no activity on their last working day, and asks Adam to reply with who is away | A reply is applied by a manual re-run for now. Reading the reply automatically, and a Xero leave feed, are not built |
| 11 | Carry-over is zero | Correct until technician queue statuses exist in Phase 2 |
| 12 | The proposal is for the run date, built from whatever is in Queue at 6:00am | Jobs checked in later that day wait for the next run |

A yes/no checklist of these assumptions for Adam is built by hand as a Word document (`dist/`, not in git): 72 questions under ten headings.

## Decisions needed

| # | Decision | Why it matters | My recommendation |
|---|---|---|---|
| 1 | **Power BI integration method.** A dataset the program queries, or a refreshed file it reads? | It is the only thing between manual runs and a 6:00am schedule | Ask whoever maintains the Power BI model which is simpler. Either fits the existing data source interface |
| 2 | **Where the scheduled job runs** | Needs a machine that is on at 6:00am and can reach the data and a mail server | Decide with decision 1 |
| 3 | **Two sites.** RESOLVED by Nick 07/12/2026: Nespresso work is done at a separate factory (Kevin Y, Jeff N, Brian Z, Hong D, Glenn L) | A job is placed at the Nespresso factory when it is in Nes-Queue, or its model starts EN, BNE, BVE, BNV, BEC, GCV or GDV, or its brand is Nespresso, Fellow or Meraki. In the history the factory did all such jobs and the main workshop none (EN 241 to 0, BNE 299 to 6). 25 of the 75 main-Queue jobs on 07/12 were capsule machines that earlier proposals gave to main-workshop technicians | Fellow and Meraki at the factory with Brian Z: confirmed by Nick 07/12/2026. Still to confirm: the capsule model list |
| 4 | **Adam's review of the roster draft** | Skills, brands, capacities and who is in scope are all inferred | Walk him through `config/technicians.yaml` with the sample email beside it |
| 5 | **The 26 stale jobs** | They sit in Queue and will be flagged every morning until closed | Review once and move them to their true status in Business Manager |
| 6 | **Jobs already assigned to a technician in Business Manager.** RESOLVED by Nick 07/12/2026: they take precedence, ahead of urgent jobs | The allocator gives such a job to its technician first, without the brand and skill checks, up to the technician's bench hours. On 07/12 four Fellow jobs assigned to Brian Z used all his hours, so urgent Meraki job 790304 stayed in Queue. It is listed as URGENT under the jobs not allocated | None |
| 7 | **Extended warranty.** RESOLVED by Nick 07/12/2026: Square Trade (account 218157), Lumley (account 10241) and Brightside (account 8851, claims raised by Harvey Norman stores) are extended warranty, all paid at a fixed fee per job. Square Trade and Lumley have no quote step. Brightside jobs are assessed on the bench, wait for Brightside's approval, then are repaired. Nearly all carry warranty class 3 | Listed under `extended_warranty` in settings. The jobs get the tag `extended_warranty`, their own class in the fix-time table and their own line in the email and workbook. Report only: no priority or eligibility rule uses the tag. In the five weeks to 04/12: 159 jobs on a bench, 0.94 bench hours a job; Patrick H did half at 0.61, on different machines from the others (see 10h) | None. The fee per job by provider would be needed to measure return per bench hour |
| 8 | **Mail sender for the scheduled run** | The program sends by SMTP and needs an account | A shared mailbox, not a personal one |
| 9 | **Repository home** | Nick created `nicholasvarcoe/Job-allocation` | See the hand-over message for push status |
| 10 | **Turnaround points.** Warranty jobs score 10 on arrival rising to 45 at 5 business days. Other jobs score 3 a day, capped at 30 | An overdue warranty job ranks under an urgent job (50) and over any non-warranty job. The target is to *complete* by day 5, so a job first allocated on day 5 will probably miss | Adam to set the points, and to say by which day a warranty job must be on a bench to finish in time |
| 11 | **Public holidays** | Business-day counts ignore public holidays until the dates are listed in `settings.yaml` | Add the NSW dates for the Christmas period before the first live run |

## Questions for Intelogy before Phase 2

1. Is a direct `UPDATE` of `sales.StatusCNTR` supported, or must status changes go through the application or an API? The documented API covers models, parts and job creation, with no status endpoint.
2. Does a status change also need a row in `statusdates`, and does anything else fire on a change (status SMS, emails to customers, the warranty portal)? A direct SQL write may skip these or trigger them.
3. Is one interim status per technician the right mechanism, or should allocation set `PrimaryAllocatedToCNTR` and use one shared "Allocated" status? The second needs one new status, not seventeen, and survives staff changes.
4. Can the read-only login be limited to the columns reporting needs? The staff and customer tables hold tax file number, bank account, password and card fields. I did not check whether they are populated.

## Known limits

- Fault text is free text. Emails, phone numbers and pasted contact blocks are stripped, but a customer name written in the fault text would still show.
- The parts rule is in place but has nothing to act on, because queued jobs have no part lines.
- No public holiday calendar is loaded. The run would go ahead on a weekday public holiday, and turnaround counts treat it as a working day.
- The dry run used an export taken about 1:00pm on Monday 07/12/2026. 58 of the 107 live jobs entered Queue that same day. A 6:00am export will show a different Queue, so treat the over-capacity count as indicative only.
- The email is tested in a browser only. It uses tables and inline styles for Outlook, but has not been viewed in Outlook yet.
