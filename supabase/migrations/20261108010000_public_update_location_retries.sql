-- Retry only actual errors; unresolved geography remains a valid processed result.
create function public.retry_public_update_locations(target_source uuid) returns integer
language plpgsql security definer set search_path = '' as $$
declare affected integer;
begin
  if not exists(select 1 from public.sources s join public.maps m on m.id=s.map_id
    where s.id=target_source and s.kind='public_updates' and m.owner_id=auth.uid()) then
    raise exception 'Public update source not found.' using errcode='42501';
  end if;
  update public.location_jobs j set status='queued', attempts=0, revision=j.revision+1,
    next_attempt_at=now(),error=null,updated_at=now()
    from public.messages m where m.id=j.message_id and m.source_id=target_source
    and j.status='failed';
  get diagnostics affected = row_count;
  return affected;
end;
$$;
revoke all on function public.retry_public_update_locations(uuid) from public,anon;
grant execute on function public.retry_public_update_locations(uuid) to authenticated;

-- Once the corrected worker is deployed, replay the existing public failures.
-- Do not rewrite successful results, invent coordinates, or affect Telegram jobs.
update public.location_jobs j set status='queued',attempts=0,revision=j.revision+1,
  next_attempt_at=now(),error=null,updated_at=now()
  from public.messages m join public.sources s on s.id=m.source_id
  where m.id=j.message_id and s.kind='public_updates' and j.status='failed';

-- Retry incomplete source pagination using the collector that follows all pages.
update public.government_imports j set status='queued',detail=null,next_attempt_at=now()
  from public.sources s where s.id=j.source_id and s.kind='public_updates'
  and j.status in ('partial','failed','needs_review');
