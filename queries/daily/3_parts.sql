-- Daily extract 3 of 3. Read only.
-- Part lines on jobs now in Queue, with stock on hand and purchase order state.
-- Tests which fields signal parts availability.
SELECT
  si.SaleCNTR AS JobCNTR, s.CardNumber, si.CNTR AS SaleItemCNTR, si.SaleItemType,
  si.PartCNTR, i.PartNumberA, LEFT(i.Description, 60) AS PartDescription,
  si.Quantity, si.HasOrdered, si.Transferred, si.HasDoneStockControl, si.DateETA,
  i.AmountTotal AS StockOnHand, i.NonInventory,
  oi.CNTR AS OrderItemCNTR, oi.Quantity AS OrderedQty, oi.Received, oi.BackOrder,
  oi.ETA AS OrderETA, oi.ETAStatus, oi.ReceivedDate
FROM sales s
JOIN saleitems si      ON si.SaleCNTR = s.CNTR
LEFT JOIN inventory i  ON i.CNTR  = si.PartCNTR
LEFT JOIN orderitems oi ON oi.CNTR = si.OrderItemCNTR
WHERE s.StatusCNTR IN (10, 54)
ORDER BY si.SaleCNTR, si.CNTR;
