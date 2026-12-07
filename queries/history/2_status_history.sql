-- History extract 2 of 2. Read only.
-- Every status change on the same jobs as extract 1 (jobs created in the last 60 days).
-- One row per status change: the job, when it changed, the status it moved to, and the user who moved it.
-- From this the program works out, per job: arrival (entered Queue), start on bench,
-- waits for parts or quotes, and completion.
-- Expect a large result: roughly 30,000 to 45,000 rows for about 4,000 jobs.
SELECT
  sd.JobCNTR,
  DATE_FORMAT(sd.DateCreate, '%Y-%m-%d %H:%i:%s') AS StatusDate,   -- text, so the export keeps the time of day
  sd.RealCNTR AS StatusCNTR, sd.UserCNTR
FROM statusdates sd
JOIN sales s ON s.CNTR = sd.JobCNTR
WHERE s.DateCreate >= DATE_SUB(CURDATE(), INTERVAL 60 DAY)
ORDER BY sd.JobCNTR, sd.DateCreate;
