-- Discovery 1 of 3. Read only.
-- Lists the columns of the tables the allocation needs. Returns no job or customer data.
SELECT table_name, ordinal_position, column_name, column_type, is_nullable, column_key
FROM information_schema.columns
WHERE table_schema = 'main'
  AND table_name IN ('sales', 'statustypes', 'statusdates', 'employees', 'models',
                     'manufacturers', 'customers', 'inventory', 'saleitems',
                     'orders', 'orderitems', 'suppliers', 'saleextranumbers',
                     'customreferences', 'customreferencevalues')
ORDER BY table_name, ordinal_position;
