-- Daily extract 1 of 3. Read only.
-- Every job now in Queue (status 10 or 54) with the fields the rules need.
-- No customer names, phones or addresses. Account name shows for manufacturer/agent accounts only.
SELECT
  s.CNTR AS JobCNTR, s.CardNumber, s.CardType, s.StatusCNTR,
  s.DateCreate, s.DateIn, s.DateCompletedEstimate, s.DatePartsAvailable,
  (SELECT MAX(sd.DateCreate) FROM statusdates sd WHERE sd.JobCNTR = s.CNTR) AS LastStatusChange,
  s.ChargeToCNTR,
  CASE WHEN c.IsManufacturerOrServiceAgent = 1 THEN c.TradingName END AS ChargeToAccount,
  s.ManufacturerCNTR, mf.Description AS Manufacturer, s.BrandCNTR,
  s.ModelCNTR, m.ModelNumber, m.GroupIndex AS ModelGroupIndex, s.DescriptionCNTR,
  m.IsMajor AS ModelIsMajor, m.IsMultiTech,
  s.WarrantyType, s.WarrantyClassIndex, s.IsUrgent, s.IsCommercial, s.IsServiceCall,
  s.IsRepeatRepair, s.IsRequireAssessment, s.IsStopped, s.IsMajor, s.MajorMinor, s.FlagIndex,
  s.Hours, s.ShelfLocation,
  s.PrimaryAllocatedToCNTR, s.SecondaryAllocatedToCNTR, s.Technician3CNTR,
  s.ParentCNTR, p.CardNumber AS ParentCardNumber, p.DateCompleted AS ParentDateCompleted,
  p.PrimaryAllocatedToCNTR AS ParentPrimaryTech, p.SecondaryAllocatedToCNTR AS ParentSecondaryTech,
  REPLACE(REPLACE(LEFT(s.Fault, 150), '\r', ' '), '\n', ' ') AS FaultSummary
FROM sales s
LEFT JOIN models m         ON m.CNTR  = s.ModelCNTR
LEFT JOIN manufacturers mf ON mf.CNTR = s.ManufacturerCNTR
LEFT JOIN customers c      ON c.CNTR  = s.ChargeToCNTR
LEFT JOIN sales p          ON p.CNTR  = s.ParentCNTR
WHERE s.StatusCNTR IN (10, 54)
ORDER BY s.DateIn;
