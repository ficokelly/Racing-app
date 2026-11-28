"""Reusable Stage216 probability calculation; no scoring or model-rank changes."""
import math
import numpy as np

def estimate(field, model, race_type, bundle, native=None, scores=None):
    """Field must be original rank order. Caller must verify exact current field/horse IDs."""
    n=len(field)
    if n<2 or [int(float(r['rank'])) for r in field]!=list(range(1,n+1)):
        raise ValueError('Incomplete original ranks')
    if len(set(str(r.get('horse_id') or r['horse']) for r in field))!=n:
        raise ValueError('Duplicate runner identity')
    params={(r['mode'],r['model'],r['race_type']):r for r in bundle['parameters']}
    p=None
    if native is not None and model.startswith('G'):
        a=np.asarray(native,dtype=float)
        if a.shape==(n,) and np.all(np.isfinite(a)) and np.all(a>=0) and abs(a.sum()-1)<1e-4:
            p=a/a.sum()
    if p is not None:
        basis='NATIVE_MODEL_PROBABILITY';fit_n=None
    else:
        z=None
        if scores is not None and not model.startswith('G') and model in bundle['score_models_passing_holdout']:
            a=np.asarray(scores,dtype=float)
            if a.shape==(n,) and np.all(np.isfinite(a)) and np.all(np.diff(a)<=1e-6) and np.std(a)>=1e-10:
                z=(a-a.mean())/a.std()
        mode='score' if z is not None and ('score',model,'ALL') in params else 'rank'
        r=next(params[k] for k in [(mode,model,race_type),(mode,model,'ALL'),(mode,'ALL','ALL')] if k in params)
        rank=-np.log(np.arange(1,n+1,dtype=float))
        features=np.column_stack((rank,z)) if mode=='score' else rank[:,None]
        b=np.asarray(r['coefficients'],dtype=float)
        if not np.all(np.isfinite(b)) or np.any(b<0) or np.any(b>8): raise ValueError('Invalid coefficients')
        logits=features@b;e=np.exp(logits-logits.max());p=e/e.sum()
        basis=mode.upper()+'_'+r['scope'];fit_n=r['n']
    if not (np.all(np.isfinite(p)) and np.all(p>=0) and abs(p.sum()-1)<1e-9 and np.all(np.diff(p)<=1e-6)):
        raise ValueError('Probability or original rank invariant failed')
    return [dict(r,estimated_win_probability=float(q),estimated_win_pct=float(100*q),probability_basis=basis,calibration_races=fit_n) for r,q in zip(field,p)]
