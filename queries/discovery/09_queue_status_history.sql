-- Round 2, query 9. Read only.
-- Status history of every job now in Queue (status 10 or 54).
-- Shows when each job entered Queue, and whether it has been there before
-- (for example back from Parts On Order or a quote), which marks it as a returning job.
SELECT sd.JobCNTR, s.CardNumber, sd.DateCreate, sd.RealCNTR, sd.UserCNTR, sd.AllocCNTR
FROM statusdates sd
JOIN sales s ON s.CNTR = sd.JobCNTR
WHERE s.StatusCNTR IN (10, 54)
ORDER BY sd.JobCNTR, sd.DateCreate;
