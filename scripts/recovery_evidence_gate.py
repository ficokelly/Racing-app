"""Evidence-first historical recovery planning, independent of racing date.

A worklist is not a reconciliation authorization. Only an independently
reviewed, valid complete field with an exact historical identity link may enter
the reviewed repair route. Unverified tasks are exported for validation.
"""
from collections import defaultdict

def plan(impact,cards,fields,*,parse_field,source_urls,digest,normal,identity_link,task_key,attempted,approved_field=None):
    ready=defaultdict(set)
    receipts={}
    pending=[]
    for day,ids in sorted(impact.items()):
        for hid in sorted(ids):
            card=cards[hid]
            name=normal(card["horse"])
            key=task_key(day,hid,card)
            matched=[]
            blockers=[]
            for e in fields:
                if e.get("date")!=day or e.get("verified_by")!="external_review" or not source_urls(e):continue
                if not any(normal(h.get("horse"))==name for h in e.get("result",{}).get("runners",[])):continue
                if approved_field is not None and not approved_field(day,hid,e):
                    blockers.append("EXTERNAL_INTAKE_NOT_APPROVED")
                    continue
                try:r=parse_field(e)
                except (AssertionError,KeyError,ValueError,TypeError):
                    blockers.append("INCOMPLETE_OR_INVALID_EXTERNAL_FIELD")
                    continue
                if not identity_link(day,card,r):
                    blockers.append("EXTERNAL_FIELD_IDENTITY_NOT_CORROBORATED")
                    continue
                matched.append(e)
            if matched:
                fingerprint=digest(sorted(digest(e) for e in matched))
                receipts[key]={"horse_id":hid,"horse":card["horse"],"date":day,"evidence_sha256":fingerprint,"fields":matched}
                if attempted.get(key)!=fingerprint:
                    ready[day].add(hid)
                    continue
                blockers.append("REVIEWED_REPAIR_ALREADY_ATTEMPTED_REQUIRES_NEW_EVIDENCE_OR_DIAGNOSIS")
            pending.append({"task_key":key,"horse_id":hid,"horse":card["horse"],"sire":card.get("sire"),"dam":card.get("dam"),"date":day,"reasons":sorted(set(blockers)) or ["EXTERNAL_VALIDATION_REQUIRED"]})
    return dict(ready),receipts,pending

def selftest():
    from hashlib import sha256
    import json
    from scripts.stage250_exact_queue import task_key
    digest=lambda x:sha256(json.dumps(x,sort_keys=True).encode()).hexdigest()
    d="2026-11-27";cards={"a":{"horse":"A","sire":"S","dam":"D"},"b":{"horse":"B","sire":"T","dam":"E"}}
    e={"date":d,"verified_by":"external_review","sources":["review"],"result":{"runners":[{"horse":"A"}]}}
    def run(fields,attempted={},link=True,approved=None):
        return plan({d:{"a","b"}},cards,fields,parse_field=lambda e:e["result"],source_urls=lambda e:bool(e.get("sources")),digest=digest,normal=lambda x:str(x).lower(),identity_link=lambda day,c,r:link,task_key=task_key,attempted=attempted,approved_field=approved)
    assert not run([])[0]
    ready,receipt,pending=run([e])
    assert ready=={d:{"a"}} and pending[0]["horse_id"]=="b"
    assert not run([e],link=False)[0]
    assert not run([e],approved=lambda d,h,e:False)[0]
    assert run([e],approved=lambda d,h,e:h=="a")[0]=={d:{"a"}}
    assert not run([{**e,"verified_by":"provider_crosscheck"}])[0]
    assert not run([e],{k:v["evidence_sha256"] for k,v in receipt.items()})[0]
    assert run([{**e,"sources":["new review"]}],{k:v["evidence_sha256"] for k,v in receipt.items()})[0]=={d:{"a"}}
    print("RECOVERY_EVIDENCE_FIRST_OK: no unverified writes, exact horse/date isolation, no identical evidence retry")

if __name__=="__main__":selftest()
