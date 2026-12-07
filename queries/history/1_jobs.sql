-- History extract 1 of 2. Read only.
-- One row for every job created in the last 120 days.
-- Used to measure fix time, jobs completed per technician per day, and turnaround,
-- and to back-test the priority rules. No customer names, phones, addresses or fault text.
-- Account name shows for manufacturer/agent accounts only.
SELECT
  s.CNTR AS JobCNTR, s.CardNumber, s.CardType, s.StatusCNTR AS CurrentStatusCNTR,
  s.DateCreate, s.DateIn, s.DateCompleted, s.DateCompletedEstimate, s.DatePartsAvailable,
  s.ChargeToCNTR,
  CASE WHEN c.IsManufacturerOrServiceAgent = 1 THEN c.TradingName END AS ChargeToAccount,
  s.ManufacturerCNTR, mf.Description AS Manufacturer,
  s.ModelCNTR, m.ModelNumber, m.GroupIndex AS ModelGroupIndex, s.DescriptionCNTR,
  s.WarrantyType, s.WarrantyClassIndex, s.IsUrgent, s.IsCommercial, s.IsServiceCall,
  s.IsRepeatRepair, s.IsMajor, s.MajorMinor,
  s.Hours, s.ActualHours,
  s.PrimaryAllocatedToCNTR, s.SecondaryAllocatedToCNTR, s.Technician3CNTR,
  s.ParentCNTR
FROM sales s
LEFT JOIN models m         ON m.CNTR  = s.ModelCNTR
LEFT JOIN manufacturers mf ON mf.CNTR = s.ManufacturerCNTR
LEFT JOIN customers c      ON c.CNTR  = s.ChargeToCNTR
WHERE s.DateCreate >= DATE_SUB(CURDATE(), INTERVAL 120 DAY)
ORDER BY s.CNTR;
