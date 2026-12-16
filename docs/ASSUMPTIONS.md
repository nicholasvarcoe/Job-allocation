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
| 6 | A job is rework when the same machine was completed in the last 90 days. Adam 16/12/2026: 90 days is right (Q55). He answered **No** to sending it back to the last technician (Q54) but **Yes** to "someone else the same day if that technician is away or full" (Q56) | Conflict. The rework pin stays on until Nick confirms which is meant |
| 7 | A job in Queue for 60 days or more is stale and is flagged, not allocated. Confirmed by Adam 16/12/2026 (Q57) | 26 jobs on 08/12, created 2014 to 2021 (job 1554 is the oldest). Adam (Q58): "something not right here". They are never allocated; they need checking in Business Manager |
| 8 | "Hard" job = labour allowance of 2.5 hours or more | Placeholder only, to show the balance rule working |
| 9 | Priority points: carried over 60, urgent 50, repeat repair 30, De'Longhi and Nespresso warranty turnaround 10 rising to 45 at the target, every other job 3 a day in Queue up to 30. Adam 16/12/2026: the urgent flag on extended warranty jobs (Square Trade) does not count (Q52); other jobs oldest first (Q51) | Points are placeholders for Adam |
| 9a | A warranty job is any job charged to De'Longhi, Breville or Nespresso (confirmed by Nick). Target is 5 business days, arrival to repair completed (confirmed by Nick) | An in-warranty job booked under a private customer is not treated as warranty |
| 9b | The turnaround clock starts the day the job entered Queue | Right for 104 of 107 live jobs. A job that sat in another status after arriving shows fewer days than it has really had |
| 10 | A job uses the bench hours measured for its model and class (warranty, extended warranty or other), 02/11 to 04/12/2026. Model when 15 or more jobs, else machine family (BES980BSS and BES980BKS are both BES980), else brand, else the class average (0.89 hours warranty, 0.97 extended warranty, 1.39 other) | 34 of 133 jobs today matched a model, 85 a brand, 14 the average. A brand average hides big differences: a BES980 takes 3.1 hours, a BES870 0.5 to 0.75 |
| 10a | A job's hours cover its whole life (first bench day plus later visits) and are charged on the day it is allocated | Right over a run of days. On one day it overstates quote jobs just allocated and ignores accepted quotes waiting. A carry-over query would fix this |
| 10b | `pace` = bench hours a technician logged on their Queue jobs, against the table's hours for the jobs they started. It is set so the plan, at the hours they log now, gives the jobs they start now. David L and Bailey F are set to 1.00 because their bench logs are not reliable | A slow pace can be job mix the model lookup does not catch. Hong D is 1.75 |
| 10c | `bench_share`, confirmed or corrected by Adam 16/12/2026: Scott P 0.7, David L 0.5 (half Queue, half other work), Bailey F 0.7 (was 0.5), Brian Z 0.775 (75 to 80% on the bench; midpoint), Saud A 0.875 (85 to 90% on Queue jobs; midpoint), Jesse J 0.35 (varies by day). Khan Q varies week to week, so he works from the Queue (10j). Kyle B and Glenn L are full-time bench. Jasper N, Anita S and David K have left | Midpoints are a choice; change them in `technicians.yaml` |
| 10d | Patrick H is allocated like everyone else, at 10.4 paid hours a day (Adam confirmed), so 8.8 bench hours. Nick asked on 16/12/2026 whether to leave him out like Khan Q: on the 08/12 export that left him 2 jobs (1.6 of 8.8 bench hours, against 3.3 when allocated), because the others took his Barista-range and De'Longhi jobs first, at a slower pace. Kept in, pending Nick. Kevin Y: overtime is 8 hours on Saturday plus 4 extra hours on 3 weekdays (Adam and Nick, 16/12/2026), averaged to 10.0 paid hours a day until the 3 days are known. Saturdays are not planned (Nick, 16/12/2026) | Nick's working definition of a high-profit job is a customer-paid job; no rule uses it yet |
| 10g | Bench work is credited to the technician assigned to the job, not the login. Scott P's login sets the on-bench status on jobs assigned to Kyle B (79 visits), JP R (26) and Jesse J (22); the David K login recorded Glenn L's work | If the assigned technician is changed after the work, the credit moves with it. 1,480 of 1,697 bench visits have login and assigned technician the same |
| 10h | **Machine families.** Technicians repair different machines: in five weeks Patrick H started 138 of the 183 Barista-range jobs (BES870 to BES881) and none of the 174 Oracle and Dual Boiler jobs (Scott P 63, Kyle B 48, JP R 39, Jesse J 13, Khan Q 11). Nick 07/12/2026: keep Patrick off Oracle and Dual Boiler machines; for everyone, technicians who repaired a family get it first, and others can still take it when they are full. A technician's `families` are those with 5 or more jobs started in 5 weeks. `pace` is now measured within families, so it compares like with like | Nick: five weeks is long enough for now; the window stays open to review (`machine_family` in settings). Refresh `families` and `pace` from `analysis/fix_times.py` when the history is re-extracted |
| 10i | **Scott P should get Oracles** (Nick 07/12/2026). A technician who repairs Oracle or Dual Boiler machines is kept for them while one still waiting fits their day; other jobs go to someone else first (`skills.hold_for_oracle`). A preference: if nobody else can take the other job, the held technician still does | No change on the 07/12 export. Scott P's two Sunbeam jobs are rework of his own earlier jobs, which the rework rule returns to him, and his day is 4.5 bench hours at a 70% bench share. Open: should rework of a job finished up to 90 days ago still go back to the same technician, and should Scott's bench share rise? |
| 10e | Saud A works Monday to Friday (Adam, 16/12/2026; the data showed no Fridays up to 04/12) | Resolved |
| 10j | **Khan Q** works at both sites (Adam, 16/12/2026) and is left out of the allocation (Nick, 16/12/2026): he works from what is left in Queue at either site, and the email lists what fits his day. Jobs that return to him as rework still go to him. He does not repair Oracle or Dual Boiler machines, or main workshop De'Longhi (Adam) | `also_sites: [nespresso]`, `works_from_queue: true` and two `excludes` in `technicians.yaml` |
| 10k | **Who repairs what** (Adam, 16/12/2026). Oracle and Dual Boiler: Scott P, Kyle B, JP R; Jesse J Dual Boiler (BES920) only; never Patrick H or Khan Q. Kyle B repairs only Oracle and Dual Boiler for now. Main workshop De'Longhi: Patrick H, David L, Saud A. Sunbeam: Patrick H, Scott P. Saeco: Khan Q. Fellow: Brian Z. Meraki: Brian Z and Kevin Y. Barista range goes first to Patrick H, JP R and Bailey F | Restrictions are `excludes` and `brands` in `technicians.yaml`; the Barista-range order comes from machine families. Adam's "Jesse J: only BES920" is read as "no Oracles"; he still takes other Breville machines |
| 10l | **Refresh, 17/12/2026.** Fix times and machine families re-measured on 16/11 to 16/12/2026 (1,091 jobs, 23 working days). Jesse J limited to BES920 and BEP920: those were all he repaired. Pace not changed yet | About 1 job in 5 goes on a bench the same day it reaches Queue (Patrick H 2 in 5, Saud A and David L about 1 in 3, Square Trade 2 in 3). The morning proposal cannot see these, so it fills days that same-day arrivals also need. David L and Bailey F set a bench status on 92% and 85% of their completed Queue jobs: their low bench hours come from doing few Queue jobs, not from not recording. Kevin Y has had no status change since 01/12/2026 |
| 10f | Attendance: everyone enabled is assumed in unless on `leave`, on a day off, or named with `--away`. The email marks "check" beside anyone with no activity on their last working day, and asks Adam to reply with who is away | A reply is applied by a manual re-run for now. Reading the reply automatically, and a Xero leave feed, are not built |
| 11 | Carry-over of bench hours is zero. Carry-over of jobs (Adam 16/12/2026): a job allocated by the latest earlier run (4 calendar days or less) and still in Queue goes first, to the same technician, marked CARRIED OVER with the first date | Read from the run log, so it follows the proposal, not what was done by hand. A technician set on the job in Business Manager wins. Jobs taken to the bench and not finished leave Queue and are not shown; listing them needs the bench statuses added to the Queue query |
| 12 | The proposal is for the run date, built from whatever is in Queue at 6:00am | Jobs checked in later that day wait for the next run |

A yes/no checklist of these assumptions for Adam is built by hand as a Word document (`dist/`, not in git): 72 questions under ten headings. Adam returned questions 1 to 48 on 16/12/2026; his answers are applied in rows 10c to 10k and decisions 4 and 7.

## Decisions needed

| # | Decision | Why it matters | My recommendation |
|---|---|---|---|
| 1 | **Power BI integration method.** A dataset the program queries, or a refreshed file it reads? | It is the only thing between manual runs and a 6:00am schedule | Ask whoever maintains the Power BI model which is simpler. Either fits the existing data source interface |
| 2 | **Where the scheduled job runs** | Needs a machine that is on at 6:00am and can reach the data and a mail server | Decide with decision 1 |
| 3 | **Two sites.** RESOLVED by Nick 07/12/2026: Nespresso work is done at a separate factory (Kevin Y, Jeff N, Brian Z, Hong D, Glenn L) | A job is placed at the Nespresso factory when it is in Nes-Queue, or its model starts EN, BNE, BVE, BNV, BEC, GCV or GDV, or its brand is Nespresso, Fellow or Meraki. In the history the factory did all such jobs and the main workshop none (EN 241 to 0, BNE 299 to 6). 25 of the 75 main-Queue jobs on 07/12 were capsule machines that earlier proposals gave to main-workshop technicians | Fellow and Meraki at the factory with Brian Z: confirmed by Nick 07/12/2026. Still to confirm: the capsule model list |
| 4 | **Adam's review of the roster draft.** ANSWERED in full on 16/12/2026 (72 questions, 8 pages). Open from his answers: returns (Q54 against Q55 and Q56), the 26 old Queue jobs (Q58), how David L and Bailey F record bench time (Q62, Adam to check) | Nick to settle returns |
| 5 | **The 26 stale jobs** | They sit in Queue and will be flagged every morning until closed | Review once and move them to their true status in Business Manager |
| 6 | **Jobs already assigned to a technician in Business Manager.** RESOLVED by Nick 07/12/2026: they take precedence, ahead of urgent jobs | The allocator gives such a job to its technician first, without the brand and skill checks, up to the technician's bench hours. On 07/12 four Fellow jobs assigned to Brian Z used all his hours, so urgent Meraki job 790304 stayed in Queue. It is listed as URGENT under the jobs not allocated | None |
| 7 | **Extended warranty.** Square Trade (account 218157), Lumley (account 10241) and Brightside (account 8851, claims raised by Harvey Norman stores) are extended warranty (Nick 07/12/2026). Adam 16/12/2026: Assurant is one too, and only Square Trade is still a fixed fee per job; the others vary in price. Square Trade and Lumley have no quote step. Brightside jobs are assessed, approved by Brightside, then repaired. Nearly all carry warranty class 3 | Listed under `extended_warranty` in settings; report only. Assurant's account number is still needed: until then its jobs count as customer-paid. Square Trade's fee per job would give its return per bench hour |
| 8 | **Mail sender for the scheduled run** | The program sends by SMTP and needs an account | A shared mailbox, not a personal one |
| 9 | **Repository home** | Nick created `nicholasvarcoe/Job-allocation` | See the hand-over message for push status |
| 10 | **Turnaround points.** De'Longhi and Nespresso warranty jobs score 10 on arrival rising to 45 at 5 business days (Adam 16/12/2026, Q49: not Breville). Every other job, Breville warranty included, scores 3 a day, capped at 30. No separate target for extended warranty (Q53) and no on-bench-by-day-3 rule (Q50) | On 08/12, Breville warranty jobs allocated fell from 3 to 1; De'Longhi rose from 19 to 20 and Nespresso from 8 to 10 | Adam to set the points |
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
