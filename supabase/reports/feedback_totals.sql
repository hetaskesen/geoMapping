-- Run separately in the Supabase SQL editor. This report only reads data.
-- Database-wide report counts, including submissions without an account.
select 'Feedback' as report_type, count(*) as total,
       count(*) filter (where user_id is null) as without_account
from public.feedback
union all
select 'Location corrections', count(*), count(*) filter (where user_id is null)
from public.location_corrections;
