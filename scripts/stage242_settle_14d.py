#!/usr/bin/env python3
"""Independent rank-1 SP ledger for Combined 14D; never mutate 196F."""
import datetime as D,json,pathlib as P,re,unicodedata,math
from fractions import Fraction
DATA=P.Path('data');FEED=DATA/'strategy-combined-14d.json';OUT=DATA/'strategy-combined-14d-results.json'
def norm(s):return re.sub('[^a-z0-9]','',unicodedata.normalize('NFKD',str(s or '')).encode('ascii','ignore').decode().lower())
def horse(s):return norm(re.sub(r'\s*\([A-Za-z]{2,3}\)\s*$','',str(s or '')))
def course(s):
 n=norm(re.sub(r'\s*\((?:AW|GB|IRE|UK)\)\s*$','',str(s or ''),flags=re.I))
 return {'kemptonpark':'kempton','chelmsfordcity':'chelmsford','bangor':'bangorondee','dundalkaw':'dundalk'}.get(n,n)
def stamp(s):
 t=D.datetime.fromisoformat(str(s).replace('Z','+00:00'))
 if t.tzinfo is None:raise ValueError('Missing timezone')
 return t.astimezone(D.timezone.utc)
def key(r):
 t=stamp(r.get('race_time') or r.get('off_dt'));return t.strftime('%Y-%m-%d %H:%M'),course(r['course'])
def sp(s):
 try:
  if str(s).lower() in ('evs','evens','even'):return 2.
  v=float(1+Fraction(s)) if '/' in str(s) else float(s)
  return v if math.isfinite(v) and v>=1 else None
 except (ValueError,TypeError,ZeroDivisionError):return None
def nr(h):return norm(h.get('status')) in ('nr','nonrunner','withdrawn','scratched','dns','didnotstart')
def read(p,default):return json.loads(p.read_text()) if p.is_file() else default
# Confirmed date-specific abandonment; stale declarations must not reverse it.
CONFIRMED_ABANDONED={('2026-12-12','doncaster')}
def abandoned(r):return (str(r.get('date') or r.get('race_time') or '')[:10],course(r.get('course'))) in CONFIRMED_ABANDONED

def settle(r,result):
 rr=sorted(r['runners'],key=lambda x:int(x['rank']));assert len(rr)>=2
 pub=r.get('selection',{}).get('published_at') or r.get('published_at') or r.get('verified_at')
 if not pub or stamp(pub)>=stamp(r['race_time']):return None
 row={k:r.get(k) for k in ('date','course','time','race_time','race_id','race_type','race_group','source_model','requested_model','alternate_status','nap_nb')}
 row.update(model='Combined 14D',horse=rr[0]['horse'],original_rank1=rr[0]['horse'],rank2=rr[1]['horse'],published_at=pub,status='Pending',position=None,sp=None,pl_units=None,promoted=False)
 if abandoned(r):row['status']='Void';row['result_source']='Racing TV: confirmed meeting abandonment';return row
 if not result:return row
 if norm(result.get('status')) in ('void','abandoned','cancelled','canceled'):row['status']='Void';return row
 if result.get('status')!='final':return row
 hs=result.get('runners',[])
 def get(name):
  found=[h for h in hs if horse(h.get('horse'))==horse(name)]
  return found[0] if len(found)==1 else None
 h=get(rr[0]['horse'])
 if not h:return row
 if nr(h):
  h=get(rr[1]['horse'])
  if h is None:return row
  if nr(h):row.update(status='Non-runner');return row
  row.update(horse=rr[1]['horse'],promoted=True)
 winners=[x for x in hs if str(x.get('position'))=='1' and not nr(x)]
 if not winners:return row
 position=h.get('position');win=str(position)=='1';st=norm(h.get('status'));terminal={'f':'Fell','fell':'Fell','pu':'Pulled Up','pulledup':'Pulled Up','ur':'Unseated Rider','unseatedrider':'Unseated Rider','bd':'Brought Down','broughtdown':'Brought Down','rr':'Refused','refused':'Refused','ro':'Unplaced','ranout':'Unplaced','su':'Unplaced','dnf':'Unplaced'}
 if not win and not str(position).isdigit() and st not in terminal:return row
 price=sp(h.get('sp'));pl=price/len(winners)-1 if win and price is not None else -1. if not win else None
 row.update(status='Won' if win else terminal.get(st,'Unplaced'),position=position,sp=h.get('sp'),pl_units=pl,result_source=result.get('source') or 'Verified final race result',finishers=hs,dead_heat=len(winners) if win else None)
 return row
def main():
 feed=read(FEED,{'races':[]});old=read(OUT,{'selections':[]})
 rows={key(r):({**r,'status':'Void','position':None,'sp':None,'pl_units':None,'result_source':'Racing TV: confirmed meeting abandonment'} if abandoned(r) else r) for r in old['selections']}
 results={}
 for day in {r['date'] for r in feed['races']}:
  doc=read(DATA/'racing-results'/(day+'.json'),{})
  for r in doc.get('results',[]):
   try:k=key(r)
   except (ValueError,KeyError,TypeError):continue
   if k in results:results[k]=None
   else:results[k]=r
 for r in feed['races']:
  k=key(r);row=settle(r,results.get(k))
  if row is None:continue
  if row['status']=='Pending' and rows.get(k,{}).get('status') not in (None,'Pending'):continue
  rows[k]=row
 ordered=sorted(rows.values(),key=lambda x:(x['date'],x['time'],x['course']),reverse=True)
 if ordered!=old['selections'] or not OUT.exists():OUT.write_text(json.dumps({'model':'Combined 14D','updated_at':D.datetime.now(D.timezone.utc).isoformat(),'selections':ordered},indent=2)+'\n')
 print('COMBINED_14D_SETTLEMENT',len(ordered))
if __name__=='__main__':main()
