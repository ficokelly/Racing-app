"""Reconstruct legacy model views from the verified Stage177 seed, never assuming v134 == v132.
Candidate only: every old repair uses its existing guards; a failed hook is rolled back.
"""
import collections as C,csv,datetime as D,hashlib,importlib,json,os,pathlib as P,shutil,sqlite3,subprocess,traceback
from zoneinfo import ZoneInfo
W=P.Path('stage220c-work');OUT=P.Path('stage220c-report');payload=W/'payload'
target=(D.datetime.now(ZoneInfo('Europe/Dublin')).date()+D.timedelta(days=1)).isoformat()
assert target>'2026-11-23'
def copy(a,b):
    subprocess.run(['cp','--reflink=auto',str(a),str(b)],check=True)
def digest(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def snapshot(db,ref,verify=True):
    with sqlite3.connect(db.resolve().as_uri()+'?mode=ro',uri=True) as c:
        if verify:
            assert c.execute('pragma quick_check').fetchall()==[('ok',)]
            assert not c.execute('pragma foreign_key_check').fetchone()
            assert not c.execute('select 1 from historical_runs u left join historical_races r on u.race_id=r.id where r.id is null limit 1').fetchone()
        first,last,n=c.execute('select min(race_date),max(race_date),count(*) from historical_races').fetchone()
        rows=c.execute('select count(*) from historical_runs').fetchone()[0]
        assert last<target
    with ref.open(encoding='utf-8-sig',newline='') as f:
        rd=csv.DictReader(f);assert {'stage2_race_id','date','race_type','race_name'}<=set(rd.fieldnames)
        ids=set();last_ref='';dupes=0
        for r in rd:
            assert r['date']<target and r['stage2_race_id']
            dupes+=r['stage2_race_id'] in ids;ids.add(r['stage2_race_id']);last_ref=max(last_ref,r['date'])
    return {'first':first,'through':last,'races':n,'runner_records':rows,'reference_distinct_ids':len(ids),'reference_duplicate_ids':dupes,'reference_through':last_ref}
seed=W/'restored/seed';db=seed/'candidate.sqlite';ref=seed/'candidate-reference.csv'
assert digest(db)=='eefdb981ba949069cf20fa41d9d2e343125d797b008452a8df00ea90f3d8b17c'
assert digest(ref)=='a4349c1e3644ac688ff86132063a8762c139c7a413c6872edc1b0694a1f3d7e1'
before=snapshot(db,ref);assert (before['through'],before['races'],before['runner_records'])==('2026-11-23',506390,5115811)
g=payload/'g5-stage167';g.mkdir(parents=True,exist_ok=True)
gdb=g/'candidate.sqlite';gref=g/'candidate-reference.csv';copy(db,gdb)
# Stage177 was Stage167 base + Stage171 append only. Remove just that append, not any other data.
with sqlite3.connect(gdb) as c:
    c.execute('pragma foreign_keys=on')
    extra=c.execute("select id,race_date,source from historical_races where race_date>'2026-11-20'").fetchall()
    assert len(extra)==58 and all(r[0].startswith('stage171:') for r in extra), 'Unexpected post-base races'
    extra_ids={r[0] for r in extra}
    c.execute("delete from historical_runs where race_id in (select id from historical_races where race_date>'2026-11-20')")
    c.execute("delete from historical_races where race_date>'2026-11-20'")
    c.commit()
with ref.open(encoding='utf-8-sig',newline='') as f,gref.open('w',encoding='utf8',newline='') as o:
    rd=csv.DictReader(f);wr=csv.DictWriter(o,fieldnames=rd.fieldnames);wr.writeheader()
    removed=set()
    for r in rd:
        if r['date']>'2026-11-20':
            assert r['stage2_race_id'] in extra_ids;removed.add(r['stage2_race_id'])
        else:wr.writerow(r)
    assert removed==extra_ids
gmeta=snapshot(gdb,gref)
assert (gmeta['through'],gmeta['races'],gmeta['runner_records'])==('2026-11-20',506332,5115256)
print('G5 logical legacy history restored:',json.dumps(gmeta),flush=True)
shared=payload/'shared';shared.mkdir(exist_ok=True)
db=shared/'candidate.sqlite';ref=shared/'candidate-reference.csv';copy(gdb,db);copy(gref,ref)
# Source-backed repairs still enforce their old manifest hashes/approval rules.
# Stage196 uses aggregate approved date counts rather than a full v132 row checksum,
# so even a successful replay is a v134 candidate, never exact legacy parity.
source_file=W/'source-path.txt'
src=P.Path(source_file.read_text().strip()) if source_file.exists() else None
if src is not None:assert src.exists()
hooks=[
 ('stage182c_verified_source','apply',True,True),
 ('stage182h_verified_history','apply',True,True),
 ('stage180_archive_overlay','apply',False,False),
 ('stage194_recent_bridge','append_bridge',False,False),
 ('stage196_verified_backfill','append',True,True),
 ('stage201_recent_history','append',False,False),
 ('stage202b_verified_history','append',False,False),
 ('stage203_identity_recovery','append',False,False),
 ('stage203c_consolidated_history','append',True,True),
 ('stage203d_archive_recovery','append',True,True),
 ('stage203e_final_nine','append',True,True),
 ('stage203f_final_four','append',True,True),
 ('stage203g_final_cork','append',True,True),
 ('stage203h_targeted_history','append',False,True),
 ('stage203i_verified_history','append',False,True),
 ('stage203j_domestic_recovery','append',False,True),
 ('stage203k_final_two','append',False,True),
 ('stage203m_legend_repair','append',False,True),
 ('stage204g_history_corrections','apply',False,True)]
def race_names(p):
    with p.open(encoding='utf-8-sig',newline='') as f:
        return {r['stage2_race_id']:(r['race_type'],r['race_name']) for r in csv.DictReader(f)}
def ptp(typ,name):
    text=(str(typ)+' '+str(name)).lower().replace('-',' ')
    return 'point to point' in text or 'pointtopoint' in text or str(typ).strip().lower() in ('ptp','p2p')
def summary_counts(value):
    # No raw runner records or source rows in the published diagnostics.
    if isinstance(value,dict):
        if isinstance(value.get('counts'),dict):return summary_counts(value['counts'])
        return {k:v for k,v in value.items() if isinstance(v,(int,float)) and not isinstance(v,bool)}
    if isinstance(value,list):
        return dict(C.Counter(str(x.get('status','UNKNOWN') if isinstance(x,dict) else x)[:60] for x in value if isinstance(x,(dict,str))))
    if isinstance(value,tuple) and value and isinstance(value[0],dict):return summary_counts(value[0])
    if isinstance(value,int):return {'reported_count':value}
    return {'return_type':type(value).__name__}
checkpoint=W/'checkpoint';checkpoint.mkdir(exist_ok=True)
report=[]
for name,fn,requires_source,source_arg in hooks:
    if requires_source and src is None:
        report.append({'hook':name,'status':'DEFERRED_SOURCE_UNAVAILABLE'});continue
    print('Replay',name,flush=True)
    backup=checkpoint/'candidate.sqlite';br=checkpoint/'candidate-reference.csv'
    copy(db,backup);copy(ref,br)
    try:
        prior=snapshot(db,ref,verify=False);old_names=race_names(ref)
        module=importlib.import_module(('' if name=='stage194_recent_bridge' else 'scripts.')+name)
        args=[db,ref]+([src] if source_arg else [])+[target]
        value=getattr(module,fn)(*args)
        after=snapshot(db,ref)
        new_names=race_names(ref);new_ids=new_names.keys()-old_names.keys()
        assert not any(ptp(*new_names[k]) for k in new_ids),'New point-to-point race excluded'
        assert after['reference_duplicate_ids']<=prior['reference_duplicate_ids'],'New duplicate reference IDs'
        record={'hook':name,'status':'REPLAYED_CANDIDATE','source_version':134 if requires_source else None,'race_delta':after['races']-prior['races'],'runner_delta':after['runner_records']-prior['runner_records'],'counts':summary_counts(value)}
    except Exception as exc:
        # Hooks own their transactions; restore both files on any failure, including post-checks.
        for suffix in ('-wal','-shm','-journal'):
            P.Path(str(db)+suffix).unlink(missing_ok=True)
        backup.replace(db);br.replace(ref)
        frames=traceback.extract_tb(exc.__traceback__);last=frames[-1] if frames else None
        record={'hook':name,'status':'ROLLED_BACK','error_type':type(exc).__name__,'error_location':f'{P.Path(last.filename).name}:{last.lineno}' if last else None}
        assert snapshot(db,ref)==prior
    finally:
        backup.unlink(missing_ok=True);br.unlink(missing_ok=True)
    report.append(record);print('HOOK_AUDIT',json.dumps(record),flush=True)
# Retain verified API append semantics on candidate only, re-evaluating the current archive.
# Do not call build here: its ledger writes would change source evidence; the prior hook used existing ledgers.
final=snapshot(db,ref)
for view,meta in [(g,gmeta),(shared,final)]:
    meta['database_sha256']=digest(view/'candidate.sqlite')
    meta['reference_sha256']=digest(view/'candidate-reference.csv')
manifest={'schema':'stage220c-candidate-v1','status':'RECONSTRUCTED_CANDIDATE_NOT_DEPLOYED','target_exclusive':target,'seed':before,'source_version':134 if src else None,'views':{'shared':final,'g5-stage167':gmeta},'hooks':report,'replayed':sum(x['status']=='REPLAYED_CANDIDATE' for x in report),'rolled_back':sum(x['status']=='ROLLED_BACK' for x in report),'deferred':sum(x['status']=='DEFERRED_SOURCE_UNAVAILABLE' for x in report),'model_parity_verified':False,'production_changed':False,'limitations':['Logical legacy G5 base restored from verified append-only Stage177 seed, not byte-identical proof.','v134 source-backed replay remains a candidate; Stage196 validates aggregate totals not full historic byte equality.','No automatic promotion, no new v134 race import or full API reconciliation beyond existing validated repair hooks.','Any deferred or rolled-back hook remains unresolved; G5 downstream state and all model/HPR parity still require validation.']}
for p in (payload/'manifest.json',OUT/'manifest.json'):p.write_text(json.dumps(manifest,indent=2)+'\n')
print(json.dumps({k:v for k,v in manifest.items() if k!='hooks'},indent=2),flush=True)
