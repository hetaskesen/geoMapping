begin;
insert into auth.users(id) values('45454545-4545-4545-8545-454545454545');
update public.profiles set plan='individual' where id='45454545-4545-4545-8545-454545454545';
select set_config('request.jwt.claim.sub','45454545-4545-4545-8545-454545454545',true);
insert into public.maps(owner_id,name) values
('45454545-4545-4545-8545-454545454545','Keep'),('45454545-4545-4545-8545-454545454545','Extra');
set local role authenticated;
do $$ begin
  begin
    perform public.downgrade_to_free();
    raise exception 'Downgrade bypassed map quota';
  exception when check_violation then null; end;
  if (select plan from public.profiles)<>'individual' then raise exception 'Failed downgrade changed plan'; end if;
end $$;
delete from public.maps where name='Extra';
insert into public.sources(map_id,title,url) select id,'Source '||n,'https://t.me/downgrade_'||n from public.maps cross join generate_series(1,4) n;
do $$ begin
  begin
    perform public.downgrade_to_free();
    raise exception 'Downgrade bypassed source quota';
  exception when check_violation then null; end;
end $$;
delete from public.sources where title='Source 4';
select public.downgrade_to_free();
select public.downgrade_to_free();
do $$ begin
  if (select plan from public.profiles)<>'free' then raise exception 'Downgrade not saved'; end if;
  if (select count(*) from public.sources)<>3 then raise exception 'Downgrade deleted sources'; end if;
  begin
    perform public.create_map_share((select id from public.maps));
    raise exception 'Free account still allowed to create shares';
  exception when insufficient_privilege then null; end;
end $$;
reset role;
select set_config('request.jwt.claim.sub','',true);
set local role authenticated;
do $$ begin
  begin
    perform public.downgrade_to_free();
    raise exception 'Unauthenticated downgrade accepted';
  exception when insufficient_privilege then null; end;
end $$;
rollback;
