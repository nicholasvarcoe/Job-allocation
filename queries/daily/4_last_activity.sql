-- Daily extract 4 of 4. Read only. Optional: the run works without it.
-- Last status change made under each login in the past 14 days.
-- Used for the attendance check in the morning email ("no activity since ...").
SELECT
  sd.UserCNTR AS TechCNTR,
  DATE_FORMAT(MAX(sd.DateCreate), '%Y-%m-%d %H:%i:%s') AS LastActivity,
  COUNT(DISTINCT DATE(sd.DateCreate)) AS ActiveDays
FROM statusdates sd
WHERE sd.DateCreate >= DATE_SUB(CURDATE(), INTERVAL 14 DAY)
GROUP BY sd.UserCNTR
ORDER BY sd.UserCNTR;
