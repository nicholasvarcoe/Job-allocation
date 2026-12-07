-- Daily extract 2 of 4. Read only.
-- For jobs now in Queue: earlier jobs in the last 12 months on the same machine
-- (same serial number and model), with who worked on them. Feeds the rework rule.
-- LIMIT guards against placeholder serial numbers shared by many jobs.
SELECT
  q.CNTR AS QueueJobCNTR, q.CardNumber AS QueueCardNumber,
  p.CNTR AS PriorJobCNTR, p.CardNumber AS PriorCardNumber,
  p.DateCreate AS PriorDateCreate, p.DateCompleted AS PriorDateCompleted,
  p.StatusCNTR AS PriorStatusCNTR,
  p.PrimaryAllocatedToCNTR AS PriorPrimaryTech,
  p.SecondaryAllocatedToCNTR AS PriorSecondaryTech
FROM sales q
JOIN sales p ON p.SerialNumber = q.SerialNumber
            AND p.ModelCNTR   = q.ModelCNTR
            AND p.CNTR       <> q.CNTR
WHERE q.StatusCNTR IN (10, 54)
  AND q.SerialNumber IS NOT NULL
  AND CHAR_LENGTH(TRIM(q.SerialNumber)) >= 6
  AND p.DateCreate >= DATE_SUB(CURDATE(), INTERVAL 12 MONTH)
  AND p.DateCreate <  q.DateCreate
ORDER BY q.CNTR, p.DateCreate DESC
LIMIT 5000;
