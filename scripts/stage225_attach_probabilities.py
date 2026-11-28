"""Attach Stage225 estimates to a copy of the ranked feed, without modifying selections."""
import argparse, collections, copy, datetime as dt, json
from pathlib import Path
from zoneinfo import ZoneInfo
from scripts.stage225_probability_layer import estimate

def vector(rows,key):
    try:
        values=[float(r[key]) for r in rows]
        return values
    except (TypeError,KeyError,ValueError):
        return None

def attach(feed,bundle,days):
    result=copy.deepcopy(feed)
    report=collections.Counter()
    by_model=collections.Counter()
    for r in result['races']:
        if r.get('date') not in days:continue
        model=r.get('source_model')
        runners=r.get('runners') or []
        if not model or len(runners)<2 or r.get('field_size')!=len(runners):
            report['INCOMPLETE_FIELD_OR_MODEL']+=1
            continue
        try:
            ordered=sorted(runners,key=lambda x:int(float(x['rank'])))
            selection=r.get('selection')
            if selection and selection.get('horse')!=ordered[0]['horse']:
                raise ValueError('Selection does not match original rank 1')
            native=vector(ordered,'win_probability') if model.startswith('G') else None
            if native is None and model.startswith('G'):
                native=vector(ordered,'raw_source_probability')
            estimates=estimate(ordered,model,r['race_type'],bundle,native=native,scores=vector(ordered,'research_score'))
            # Preserve source fields, original order, and all selection metadata.
            by_rank={int(float(x['rank'])):x for x in estimates}
            for h in runners:
                e=by_rank[int(float(h['rank']))]
                for k in ('estimated_win_probability','estimated_win_pct','probability_basis','calibration_races'):
                    h[k]=e[k]
            r['probability_calibration_source_run']=bundle['source_run']
            r['probability_estimate_status']='AVAILABLE'
            report[estimates[0]['probability_basis']]+=1
            by_model[model]+=1
        except (ValueError,TypeError,KeyError,StopIteration) as exc:
            report['ESTIMATE_UNAVAILABLE']+=1
            r['probability_estimate_status']='UNAVAILABLE'
            r['probability_estimate_reason']=str(exc)
    return result,{'counts':dict(report),'models':dict(by_model)}

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--input',required=True,type=Path)
    p.add_argument('--bundle',required=True,type=Path)
    p.add_argument('--output',required=True,type=Path)
    p.add_argument('--report',required=True,type=Path)
    a=p.parse_args()
    feed=json.loads(a.input.read_text());bundle=json.loads(a.bundle.read_text())
    assert bundle['parity']['status']=='PASS'
    today=dt.datetime.now(ZoneInfo('Europe/Dublin')).date()
    days={today.isoformat(),(today+dt.timedelta(days=1)).isoformat()}
    # No historical probability is represented as having been computed before the race.
    result,report=attach(feed,bundle,days)
    report.update(status='SHADOW_PREVIEW_NOT_LIVE',dates=sorted(days),production_changed=False,original_selections_changed=False,generated_at=dt.datetime.now(dt.timezone.utc).isoformat())
    for original,new in zip(feed['races'],result['races']):
        assert original.get('selection')==new.get('selection')
        assert [(h.get('horse'),h.get('rank')) for h in original.get('runners',[])]==[(h.get('horse'),h.get('rank')) for h in new.get('runners',[])]
        if new.get('probability_estimate_status')=='AVAILABLE':
            assert abs(sum(h['estimated_win_probability'] for h in new['runners'])-1)<1e-9
    a.output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    a.report.write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))

if __name__=='__main__':main()
