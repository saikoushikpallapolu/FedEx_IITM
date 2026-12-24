-- Install only on a new dedicated Supabase demo project.
begin;
create extension if not exists pg_cron;
create schema relay_lab;
revoke all on schema relay_lab from public, anon, authenticated;
create table relay_lab.sessions (
 sid uuid primary key, touched timestamptz not null default now(),
 stalled boolean not null default false, changed timestamptz default now(),
 samples jsonb default '[]', reports jsonb default '[]', checks jsonb default '[]',
 late int default 0, fresh int default 0, status text default 'Learning'
);
create table relay_lab.scans (
 sid uuid references relay_lab.sessions on delete cascade,
 scan_id bigint generated always as identity, received_at timestamptz default clock_timestamp(),
 primary key(sid,scan_id)
);
create table relay_lab.tracking_updates (
 sid uuid, scan_id bigint, published_at timestamptz default clock_timestamp(),
 primary key(sid,scan_id), foreign key(sid,scan_id) references relay_lab.scans on delete cascade
);
create index on relay_lab.scans(sid,received_at desc);
create index on relay_lab.tracking_updates(sid,published_at desc);
create role relay_observer nologin;
grant usage on schema relay_lab to relay_observer;
grant select on relay_lab.scans, relay_lab.tracking_updates to relay_observer;
create function relay_lab.observe(s uuid) returns jsonb language sql stable security definer
set search_path=pg_catalog as $$
select jsonb_build_object('at',n,'latest',p,'age',extract(epoch from n-p),'scanAge',extract(epoch from n-a))
from (select clock_timestamp() n,
(select max(published_at) from relay_lab.tracking_updates where sid=s) p,
(select max(received_at) from relay_lab.scans where sid=s) a) v
$$;
grant relay_observer to postgres;
grant create on schema relay_lab to relay_observer;
alter function relay_lab.observe(uuid) owner to relay_observer;
revoke create on schema relay_lab from relay_observer;
revoke all on function relay_lab.observe(uuid) from public;
create function relay_lab.tick(s uuid) returns void language plpgsql set search_path=pg_catalog,relay_lab as $$
declare r sessions; i bigint; v jsonb; age numeric; incident jsonb; opened boolean;
begin
 select * into strict r from sessions where sid=s for update;
 insert into scans(sid) values(s) returning scan_id into i;
 if not r.stalled then insert into tracking_updates(sid,scan_id) values(s,i); end if;
 v:=observe(s);
 age:=(v->>'age')::numeric;
 r.samples:=r.samples||jsonb_build_array(v);
 if jsonb_array_length(r.samples)>20 then r.samples:=r.samples-0; end if;
 r.checks:=jsonb_build_array(
 jsonb_build_array('Observer','Check publisher table write privileges',case when not has_table_privilege('relay_observer','relay_lab.tracking_updates','INSERT,UPDATE,DELETE') then 'Passed' else 'Check access' end),
 jsonb_build_array('Schema','Check scan and publication timestamp types',case when (select count(*) from pg_attribute where (attrelid,attname) in (('relay_lab.scans'::regclass,'received_at'),('relay_lab.tracking_updates'::regclass,'published_at')) and atttypid='timestamptz'::regtype and not attisdropped)=2 then 'Matched' else 'Changed' end),
 jsonb_build_array('Freshness','Compare latest publication with 10s target',round(age,1)||'s old'));
 incident:=r.reports->0;
 opened:=incident is not null and not (incident ? 'recovered');
 if age>10 then
  r.fresh:=0; r.late:=r.late+1;
  r.status:=case when opened or r.late>=2 then 'Stale output' else 'Late sample' end;
  if not opened and r.late>=2 then
   incident:=jsonb_build_object('id',gen_random_uuid(),'opened',v->'at','review','Pending','threshold',10,
   'evidence',jsonb_build_array(r.samples->-2,v),
   'checks',r.checks||jsonb_build_array(jsonb_build_array('Scan input','Latest scan age',round((v->>'scanAge')::numeric,2)||'s'),jsonb_build_array('Publisher','Last control event at '||r.changed,case when r.stalled then 'Paused' else 'Running' end)),
   'cause',case when r.stalled and r.changed >= (v->>'latest')::timestamptz and (v->>'scanAge')::numeric<5 then 'Publishing paused while hub scans continued' else 'Insufficient evidence' end,
   'action','Resume publishing and check for two fresh readings.');
   r.reports:=(jsonb_build_array(incident)||r.reports)-10;
  end if;
 else
  r.late:=0; r.fresh:=r.fresh+1;
  r.status:=case when r.fresh=1 then 'Learning' else 'Healthy' end;
  if opened then
   r.status:='Verifying recovery';
   if r.fresh>=2 and (v->>'latest')::timestamptz > (incident#>>'{evidence,1,latest}')::timestamptz then
    r.status:='Recovered';
    r.reports:=jsonb_set(r.reports,'{0}',incident||jsonb_build_object('recovered',v->'at','verification',jsonb_build_array(r.samples->-2,v)));
   end if;
  end if;
 end if;
 update sessions set samples=r.samples,reports=r.reports,checks=r.checks,status=r.status,fresh=r.fresh,late=r.late where sid=s;
 delete from scans where sid=s and received_at<now()-interval '5 minutes' and scan_id<>(select max(scan_id) from tracking_updates where sid=s);
end $$;
create function relay_lab.pump() returns void language plpgsql set search_path=pg_catalog,relay_lab as $$
begin
 delete from sessions where touched<now()-interval '20 minutes';
 perform tick(sid) from sessions order by sid;
end $$;
revoke all on all functions in schema relay_lab from public;
create table relay_lab.gateway (token text not null);
insert into relay_lab.gateway values ('__RELAY_TOKEN__');
create function public.relay_session(visitor uuid, operation text, proof text) returns jsonb
language plpgsql security definer set search_path=pg_catalog,relay_lab as $$
declare r sessions; g jsonb;
begin
 if not exists(select 1 from gateway where token=proof) or visitor is null or operation not in ('read','stall','resume') then raise exception 'Denied'; end if;
 if not exists(select 1 from sessions where sid=visitor) then
  perform pg_advisory_xact_lock(215701);
  if (select count(*) from sessions)>=80 then raise exception 'Busy'; end if;
  insert into sessions(sid) values(visitor) on conflict do nothing;
  if found then perform tick(visitor); end if;
 end if;
 update sessions set touched=now(),
 changed=case when operation<>'read' and stalled<>(operation='stall') then now() else changed end,
 stalled=case when operation='read' then stalled else operation='stall' end
 where sid=visitor returning * into r;
 select jsonb_build_object('nodes',jsonb_agg(jsonb_build_object('id',c.oid,'name',relname,'schema','relay_lab','kind','r','columns',
 (select jsonb_agg(jsonb_build_object('name',attname,'id',attnum::text,'primary',attname in ('sid','scan_id'),'type',format_type(atttypid,atttypmod),'indexed',attname in ('received_at','published_at')) order by attnum) from pg_attribute where attrelid=c.oid and attnum>0 and not attisdropped)) order by c.oid),
 'edges',coalesce((select jsonb_agg(jsonb_build_array(conrelid::int,confrelid::int)) from pg_constraint where conrelid='relay_lab.tracking_updates'::regclass and confrelid='relay_lab.scans'::regclass and contype='f'),'[]')) into g
 from pg_class c where c.oid in ('relay_lab.scans'::regclass,'relay_lab.tracking_updates'::regclass);
 return jsonb_build_array(jsonb_build_object('id','demo','graph',g,'stalled',r.stalled,'status',r.status,'controls',true,'seconds',10,'paused',false,'expires',null,
 'target',jsonb_build_object('id','published_at','node','relay_lab.tracking_updates'::regclass::oid::int,'label','relay_lab.tracking_updates.published_at'),
 'samples',r.samples,'checks',r.checks,'reports',r.reports,'attempt',r.samples->-1->'at','overdue',now()-(r.samples->-1->>'at')::timestamptz>interval '16 seconds'));
end $$;
revoke all on function public.relay_session(uuid,text,text) from public,authenticated;
grant execute on function public.relay_session(uuid,text,text) to anon;
select cron.schedule('relay-shipment-sampler','5 seconds','select relay_lab.pump()');
commit;
