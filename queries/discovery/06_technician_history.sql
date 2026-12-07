-- Round 2, query 6. Read only.
-- Jobs created in the last 120 days, counted by technician, current status,
-- manufacturer and product type. Seeds the skills and brand draft for Adam,
-- and shows how the two technician fields are used today.
SELECT
  s.PrimaryAllocatedToCNTR, s.SecondaryAllocatedToCNTR, s.StatusCNTR,
  s.ManufacturerCNTR, mf.Description AS Manufacturer, s.DescriptionCNTR, s.IsCommercial,
  COUNT(*) AS Jobs,
  SUM(s.DateCompleted IS NOT NULL) AS JobsWithCompletedDate,
  SUM(s.IsRepeatRepair = 1) AS RepeatRepairs,
  ROUND(AVG(s.Hours), 2) AS AvgHours,
  ROUND(AVG(s.ActualHours), 2) AS AvgActualHours
FROM sales s
LEFT JOIN manufacturers mf ON mf.CNTR = s.ManufacturerCNTR
WHERE s.DateCreate >= DATE_SUB(CURDATE(), INTERVAL 120 DAY)
GROUP BY s.PrimaryAllocatedToCNTR, s.SecondaryAllocatedToCNTR, s.StatusCNTR,
         s.ManufacturerCNTR, mf.Description, s.DescriptionCNTR, s.IsCommercial
ORDER BY Jobs DESC;
