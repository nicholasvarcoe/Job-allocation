# Assumptions and decisions for Nick

Phase 1, as at 07/12/2026. Dry run: `samples/proposal_2026-12-07.html`.

## What the dry run showed

| Measure | Result |
|---|---|
| Jobs in Queue and Nes-Queue | 133 |
| Allocated | 59, to 17 technicians |
| Over capacity, stay in Queue | 47 |
| Flagged for review | 27 (26 stale, 1 handling instruction) |
| Sent back to a previous technician | 11 (7 rework, 4 already allocated in Business Manager) |
| Database writes | 0 |

Every enabled technician ends the run at 100% of drafted capacity. The drafted capacities add to 59 jobs a day against 106 current jobs, so capacity, not skill, is what limits the proposal.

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
| 9 | Priority points: urgent 50, repeat repair 30, De'Longhi account 20, 3 a day in Queue up to 30 | Placeholders for Adam |
| 10 | One job uses one unit of capacity | No allowance yet for long jobs |
| 11 | Carry-over is zero | Correct until technician queue statuses exist in Phase 2 |
| 12 | The proposal is for the run date, built from whatever is in Queue at 6:00am | Jobs checked in later that day wait for the next run |

## Decisions needed

| # | Decision | Why it matters | My recommendation |
|---|---|---|---|
| 1 | **Power BI integration method.** A dataset the program queries, or a refreshed file it reads? | It is the only thing between manual runs and a 6:00am schedule | Ask whoever maintains the Power BI model which is simpler. Either fits the existing data source interface |
| 2 | **Where the scheduled job runs** | Needs a machine that is on at 6:00am and can reach the data and a mail server | Decide with decision 1 |
| 3 | **Nespresso queue.** Share technician capacity with the main queue, or ring-fence it? | Under the placeholder rules main-queue jobs outrank Nespresso jobs: 9 of 40 current Nes-Queue jobs were allocated, against 50 of 66 main | Adam to say how he splits it today. Either answer is a config change |
| 4 | **Adam's review of the roster draft** | Skills, brands, capacities and who is in scope are all inferred | Walk him through `config/technicians.yaml` with the sample email beside it |
| 5 | **The 26 stale jobs** | They sit in Queue and will be flagged every morning until closed | Review once and move them to their true status in Business Manager |
| 6 | **Pre-allocated jobs.** Should a technician already set on a queued job always be honoured? | Four Fellow jobs were pre-set to Brian Z and took all his capacity, which left an urgent Meraki job (790304) unallocated | Keep honouring them, and let Adam decide whether they may exceed capacity |
| 7 | **Meaning of warranty class 0 to 3** | 14 of the main-queue jobs are class 3 and most urgent jobs are class 3. A warranty priority rule is in the config but switched off | Adam or Sam to confirm |
| 8 | **Mail sender for the scheduled run** | The program sends by SMTP and needs an account | A shared mailbox, not a personal one |
| 9 | **Repository home** | The code is committed locally only. This session cannot create a GitHub repository | Create an empty private repository and I will push to it |
| 10 | **Shape of the days-on-hand rule.** Today: 3 points a day, capped at 30 (10 days) | With the cap, an old job never outranks an urgent job (50), and a De'Longhi job on hand 4 days (32) outranks any other job however old (30) | Adam to choose: keep the cap, remove it, or score against a turnaround target per account. Decide after a week of shadow runs |

## Questions for Intelogy before Phase 2

1. Is a direct `UPDATE` of `sales.StatusCNTR` supported, or must status changes go through the application or an API? The documented API covers models, parts and job creation, with no status endpoint.
2. Does a status change also need a row in `statusdates`, and does anything else fire on a change (status SMS, emails to customers, the warranty portal)? A direct SQL write may skip these or trigger them.
3. Is one interim status per technician the right mechanism, or should allocation set `PrimaryAllocatedToCNTR` and use one shared "Allocated" status? The second needs one new status, not seventeen, and survives staff changes.
4. Can the read-only login be limited to the columns reporting needs? The staff and customer tables hold tax file number, bank account, password and card fields. I did not check whether they are populated.

## Known limits

- Fault text is free text. Emails, phone numbers and pasted contact blocks are stripped, but a customer name written in the fault text would still show.
- The parts rule is in place but has nothing to act on, because queued jobs have no part lines.
- No public holiday calendar. The run would go ahead on a weekday public holiday.
- The dry run used an export taken about 1:00pm on Monday 07/12/2026. 58 of the 107 live jobs entered Queue that same day. A 6:00am export will show a different Queue, so treat the over-capacity count as indicative only.
- The email is tested in a browser only. It uses tables and inline styles for Outlook, but has not been viewed in Outlook yet.
