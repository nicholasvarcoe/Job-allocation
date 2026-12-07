-- Discovery 3 of 3. Read only.
-- Number of jobs sitting in each status right now.
SELECT statuscntr, COUNT(*) AS jobs
FROM sales
GROUP BY statuscntr
ORDER BY statuscntr;
