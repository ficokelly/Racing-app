#!/usr/bin/env python3
"""Stage243: read-only, pre-off form context and recorded ranking evidence.
No raw historical comments are copied and no score, rank or selection is changed.
"""
import collections as C, datetime as D, json, math, pathlib as P, re, sqlite3, unicodedata
METHODS={'tree_median_sensitivity','exact_eight_pillar_additive','exact_logistic_logodds','exact_weighted_components'}
def norm(x):return re.sub('[^a-z0-9]','',unicodedata.normalize('NFKD',str(x or '')).encode('ascii','ignore').decode().lower())
def horse(x):return norm(re.sub(r'\s*\([A-Za-z]{2,3}\)\s*$','',str(x or '')))
def course(x):
 n=norm(re.sub(r'\s*\((?:AW|GB|IRE|UK)\)\s*$','',str(x or ''),flags=re.I));return {'kemptonpark':'kempton','chelmsfordcity':'chelmsford','bangor':'bangorondee','dundalkaw':'dundalk'}.get(n,n)
def number(x):
 try:
  f=float(x);return f if math.isfinite(f) else None
 except (TypeError,ValueError):return None
def driver(row):
 v=row.get('model_drivers') or row.get('driver_json') or row.get('raw_driver_json')
 if isinstance(v,str):
  try:v=json.loads(v)
  except (TypeError,ValueError):return None
 if not isinstance(v,dict) or v.get('method') not in METHODS:return None
 return v
def pack(vals):
 a=sorted(((k,float(v)) for k,v in vals.items() if math.isfinite(float(v)) and abs(v)>1e-5),key=lambda kv:-abs(kv[1]))
 return {'positive':[[k,round(v,5)] for k,v in a if v>0][:4],'negative':[[k,round(v,5)] for k,v in a if v<0][:3]}
def direct_drivers(rows,model,rt):
 # D uses exact original weighted pillars; D(c) is the original 75/25
 # standardized blend. Verify reconstructed differences against stored scores.
 if model not in ('D','D(c)'):return
 try:
  import numpy as np
  if model=='D':
   from scripts.stage38_model_dz_live import METRICS
   frozen=json.loads(P.Path('reports/stage30/stage30-summary.json').read_text())['model_results']['D']
   w=np.array([float(frozen['weights_pct'][k])/100 for k in METRICS])
   w[4 if not rt.startswith(('AW_','TURF_')) else 7]=0;w/=w.sum()
   x=np.array([[float(h['category_signals'][k]['score']) for k in METRICS] for h in rows]);parts=x*w
   labels=[str(k).lower()+' pillar' for k in METRICS]
  else:
   x=np.array([[float(h['original_d_score']),float(h['race_type_score'])] for h in rows])
   parts=(x-x.mean(axis=0))/(x.std(axis=0)+1e-8)*np.array([.75,.25])
   labels=['original D historical evidence','learned race-type form assessment']
  raw=np.array([float(h['research_score']) for h in rows])
  sums=parts.sum(axis=1)
  if not np.all(np.isfinite(parts)) or not np.allclose(sums-sums.mean(),raw-raw.mean(),atol=2e-4,rtol=0):return
  for i,h in enumerate(rows):
   j=1 if i==0 else i-1
   h['model_drivers']={'method':'exact_weighted_components','units':'weighted score',**pack(dict(zip(labels,parts[i]-parts.mean(axis=0)))),'rank_comparison':pack(dict(zip(labels,parts[i]-parts[j])))}
 except (ImportError,KeyError,ValueError,TypeError,ZeroDivisionError,AttributeError,OSError):return
def read_form(db,cards,day):
 from scripts.stage203_identity_recovery import scan,state
 hits,_=scan(db,cards,day)
 output={}; race_lines={}; peer_cache={}
 with sqlite3.connect(P.Path(db).resolve().as_uri()+'?mode=ro',uri=True) as c:
  for card in cards:
   hid=card['horse_id'];events=hits[hid];rows=[]
   for e in events:
    row=c.execute('select r.race_date,r.course,r.race_type,r.surface,r.distance_f,r.going,r.race_class,u.finish_pos,u.outcome,u.official_rating,u.weight_lbs,u.rpr from historical_runs u join historical_races r on r.id=u.race_id where u.race_id=? and u.runner_key=?',(e['race_id'],e['runner_key'])).fetchone()
    if not row or row[0]>=day or state({'position':row[7],'status':row[8]})[0] in ('NR','UNKNOWN'):continue
    rows.append(dict(zip(('date','course','type','surface','distance_f','going','class','position','outcome','official_rating','weight','rpr'),row),race_id=e['race_id']))
   rows.sort(key=lambda x:x['date'],reverse=True)
   # Duplicate same-date identity is ambiguous, not a basis for a precise claim.
   days=C.Counter(r['date'] for r in rows);rows=[r for r in rows if days[r['date']]==1]
   if not rows:continue
   recent=rows[:5];wins=lambda rr:sum(str(r['position'])=='1' for r in rr)
   placed=lambda rr:sum(str(r['position']) in ('1','2','3') for r in rr)
   dist=number(card.get('distance_f'));co=course(card.get('course'));g=norm(card.get('going'));typ=norm(card.get('type') or card.get('race_type'));surface=norm(card.get('surface'))
   same_type=[r for r in rows if typ and norm(r['type'])==typ and (not surface or norm(r['surface'])==surface)]
   filters={'course':[r for r in same_type if course(r['course'])==co],
            'trip':[r for r in same_type if dist and number(r['distance_f']) is not None and abs(float(r['distance_f'])-dist)<=.5],
            'going':[r for r in same_type if g and norm(r['going'])==g],
            'race_type':same_type}
   stats={k:{'runs':len(rr),'wins':wins(rr),'top3':placed(rr)} for k,rr in filters.items() if rr}
   race_lines[hid]=recent
   last={k:v for k,v in recent[0].items() if k!='race_id'};rating=number(card.get('ofr') or card.get('official_rating'))
   # Only derived facts used in commentary, not the underlying licensed text.
   output[hid]={'source':'verified pre-target history','as_of':day,'last':last,'recent_count':len(recent),'recent_wins':wins(recent),'recent_top3':placed(recent),'recent_noncompletions':sum(not str(r['position']).isdigit() for r in recent),'records':stats,'days_since_last':(D.date.fromisoformat(day)-D.date.fromisoformat(last['date'])).days,'current_rating':rating}
  # Only tie today's runners together through verified historical fields.
  # Restrict to recent completed starts; never infer a tie from similar names.
  def finish(x):
   v=number(x)
   return int(v) if v is not None and v>=1 and v.is_integer() else None
  def opponents(rid):
   if rid not in peer_cache:
    peers={}
    for sid,name,sire,dam,pos in c.execute('select horse_source_id,horse_name,sire,dam,finish_pos from historical_runs where race_id=?',(rid,)):
     if sid and name and finish(pos):
      ident=(str(sid),horse(name))
      if ident in peers:peers[ident]=None
      else:peers[ident]=(name,sire,dam,finish(pos))
    peer_cache[rid]=peers
   return peer_cache[rid]
  def compatible(a,b):
   return all(not x or not y or horse(x)==horse(y) for x,y in zip(a[1:3],b[1:3]))
  groups=C.defaultdict(list)
  for card in cards:
   if card.get('race_id') and card['horse_id'] in race_lines:groups[card['race_id']].append(card)
  for group in groups.values():
   for a in group:
    aid=a['horse_id'];direct=[];indirect=[]
    for b in group:
     bid=b['horse_id']
     if aid==bid:continue
     head=[];shared_lines=[]
     for x in race_lines[aid]:
      px=finish(x['position'])
      if not px:continue
      for y in race_lines[bid]:
       py=finish(y['position'])
       if not py:continue
       if x['race_id']==y['race_id']:
        head.append({'kind':'head_to_head','rival':b['horse'],'date':x['date'],'course':x['course'],'position':px,'rival_position':py})
       else:
        xo=opponents(x['race_id']);yo=opponents(y['race_id'])
        for ident in xo.keys() & yo.keys():
         u,v=xo[ident],yo[ident]
         if not u or not v or not compatible(u,v) or ident[0] in (str(aid),str(bid)):continue
         if px==u[3] or py==v[3]:continue
         shared_lines.append({'kind':'shared_opponent','rival':b['horse'],'opponent':u[0],'date':x['date'],'course':x['course'],'position':px,'opponent_position':u[3],'rival_date':y['date'],'rival_course':y['course'],'rival_position':py,'rival_opponent_position':v[3]})
     if head:direct.append(max(head,key=lambda z:z['date']))
     elif shared_lines:
      indirect.append(max(shared_lines,key=lambda z:min(z['date'],z['rival_date'])))
    # Bound publication size; favor actual meetings and most recent links.
    links=sorted(direct,key=lambda z:z['date'],reverse=True)+sorted(indirect,key=lambda z:min(z['date'],z['rival_date']),reverse=True)
    if links:output[aid]['form_lines']=links[:2]
 return output
def enrich(feed,cards,shared=None,g5=None):
 # Evidence-only pass: assert original numerical ranks and probabilities survive.
 snap=lambda:[(r.get('race_id'),r.get('source_model'),r.get('selection'),[(h.get('horse_id'),h['rank'],h.get('research_score'),h.get('estimated_win_probability')) for h in r['runners']]) for r in feed['races']]
 before=json.dumps(snap(),sort_keys=True)
 day=feed['day'];byid={str(c['horse_id']):c for c in cards.get('runners',[]) if c.get('date')==day and c.get('horse_id')}
 views={'shared':set(),'g5':set()}
 for r in feed['races']:
  if r.get('date')!=day:continue
  view='g5' if str(r.get('source_model','')).startswith('G5_') else 'shared'
  views[view].update(str(h['horse_id']) for h in r['runners'] if h.get('horse_id'))
 evidence={};issues=[]
 for view,db in [('shared',shared),('g5',g5)]:
  if not db or not views[view]:continue
  try:evidence[view]=read_form(db,[byid[k] for k in views[view] if k in byid],day)
  except Exception as e:issues.append({'view':view,'error':str(e)[:250]})
 for r in feed['races']:
  if r.get('date')!=day:continue
  view='g5' if str(r.get('source_model','')).startswith('G5_') else 'shared'
  for h in r['runners']:
   card=byid.get(str(h.get('horse_id')),{});ev=evidence.get(view,{}).get(card.get('horse_id'))
   if ev:h['form_evidence']=ev
   if card and 'preoff_form' not in h:h['preoff_form']=str(card.get('form') or '')
 feed['commentary_audit']={'schema':'stage243-v1','day':day,'verified_history_runners':sum(len(z) for z in evidence.values()),'issues':issues,'score_changes':False}
 assert json.dumps(snap(),sort_keys=True)==before
 return feed
