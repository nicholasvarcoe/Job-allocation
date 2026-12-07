-- History extract 2 of 2. Read only.
-- Every status change on the same jobs as extract 1 (jobs created in the last 120 days).
-- One row per status change: the job, when it changed, the status it moved to, and the user who moved it.
-- From this the program works out, per job: arrival (entered Queue), start on bench,
-- waits for parts or quotes, and completion.
-- Expect a large result: roughly 60,000 to 90,000 rows for about 8,300 jobs.
SELECT
  sd.JobCNTR, sd.DateCreate AS StatusDate, sd.RealCNTR AS StatusCNTR, sd.UserCNTR
FROM statusdates sd
JOIN sales s ON s.CNTR = sd.JobCNTR
WHERE s.DateCreate >= DATE_SUB(CURDATE(), INTERVAL 120 DAY)
ORDER BY sd.JobCNTR, sd.DateCreate;
