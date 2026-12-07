-- Round 2, query 5. Read only.
-- Staff list for the roster. First name and last initial only.
-- Leaves out tax file numbers, bank details, passwords, addresses and phones.
SELECT CNTR, FirstName, LEFT(LastName, 1) AS LastInitial, Type, CanLogin,
       DateStart, DateCease, NotAvailableDays, CanHandle,
       CanHandleMon, CanHandleTues, CanHandleWed, CanHandleThur, CanHandleFri,
       IsAFieldCallTech, Priority
FROM employees
ORDER BY CNTR;
