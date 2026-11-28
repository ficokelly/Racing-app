"""Apply separately validated standalone rank calibration to an exact model version."""
import math
import numpy as np

def load_parameters(report):
    if report.get('status')!='RESEARCH_CANDIDATES_ONLY' or report.get('production_changed') is not False:
        raise ValueError('Unexpected standalone calibration report')
    results={(r['model'],r['model_version']):r for r in report['version_results']}
    params={}
    for r in report['parameters']:
        key=(r['model'],r['model_version'])
        v=results[key]
        if key in params or r['mode']!='rank' or r['scope']!='EXACT_MODEL_VERSION':
            raise ValueError('Unexpected or duplicate calibration identity')
        if v['status']!='RANK_MODEL_VERSION_CANDIDATE' or v['training']<30 or v['holdout']<15 or v['verified_races']!=r['n'] or r['holdout_log_loss']>=r['uniform_log_loss']:
            raise ValueError('Standalone validation gate failed')
        b=r['coefficients']
        if len(b)!=1 or not math.isfinite(b[0]) or not 0<=b[0]<=8:
            raise ValueError('Invalid coefficient')
        params[key]=dict(r,history_cutoff_exclusive=report['cutoff_exclusive'])
    return params

def estimate_exact(rows,model,version,params,race_date):
    entry=params.get((model,version))
    if entry is None:return None
    if not race_date or race_date<entry['history_cutoff_exclusive']:
        raise ValueError('Calibration includes outcomes on or after this race')
    if len(rows)<2 or [int(float(r['rank'])) for r in rows]!=list(range(1,len(rows)+1)):
        raise ValueError('Incomplete original ranks')
    if len({str(r.get('horse_id') or r['horse']) for r in rows})!=len(rows):
        raise ValueError('Duplicate runner')
    logits=-np.log(np.arange(1,len(rows)+1,dtype=float))*entry['coefficients'][0]
    p=np.exp(logits-logits.max());p/=p.sum()
    if not np.all(np.isfinite(p)) or abs(p.sum()-1)>1e-9 or np.any(np.diff(p)>1e-9):
        raise ValueError('Invalid distribution')
    return [dict(r,estimated_win_probability=float(q),estimated_win_pct=float(q*100),probability_basis='RANK_EXACT_MODEL_VERSION',calibration_races=entry['n']) for r,q in zip(rows,p)]
