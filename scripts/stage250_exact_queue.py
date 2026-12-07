"""Stage250 exact task scheduling. No database or provider calls."""
import datetime as D
import hashlib
import json

def task_key(day, hid, card):
    # Declaration identity changes reopen the specific task, not the entire date.
    ident=[str(card.get(k)) for k in ("horse","sire","dam")]
    return json.dumps([day,str(hid),*ident],separators=(",",":"))

def tasks(impact,cards):
    return {d:{task_key(d,h,cards[h]) for h in hs} for d,hs in impact.items()}

def eligible(work,attempted,reviews,reviewed,temporary,now):
    generic={d for d,keys in work.items() if keys-set(attempted)}
    exact={d for d,keys in work.items() if d in reviews and any(reviewed.get(k)!=reviews[d] for k in keys)}
    retry=set()
    waiting={}
    for d,keys in work.items():
        for k in keys:
            t=temporary.get(k,{})
            if t.get("retried") or not t.get("retry_after"):continue
            due=D.datetime.fromisoformat(t["retry_after"])
            if due<=now:retry.add(d)
            else:waiting[k]=t["retry_after"]
    return generic,exact,retry,waiting

def selftest():
    day="2026-11-18"; cards={"a":{"horse":"A","sire":"S","dam":"D"},"b":{"horse":"B","sire":"X","dam":"Y"}}
    a=task_key(day,"a",cards["a"]);b=task_key(day,"b",cards["b"])
    now=D.datetime(2026,12,7,18,tzinfo=D.timezone.utc)
    def run(w,attempted,ev={},reviewed={},temp={}):
        return eligible(tasks({day:w},cards),attempted,ev,reviewed,temp,now)
    assert run({"a"},{a})[:3]==(set(),set(),set())
    assert run({"a","b"},{a})[0]=={day}
    assert run({"a"},{a},{day:"new"},{a:"old"})[1]=={day}
    assert not run({"a"},{a},{day:"new"},{a:"new"})[1]
    assert run({"a"},{a},temp={a:{"retry_after":now.isoformat()}})[2]=={day}
    assert not run({"a"},{a},temp={a:{"retry_after":now.isoformat(),"retried":True}})[2]
    assert run({"a"},{a},temp={a:{"retry_after":(now+D.timedelta(minutes=1)).isoformat()}})[3]
    assert task_key(day,"a",{**cards["a"],"dam":"Different"})!=a
    print("Stage250 exact-task scheduling regressions passed")

if __name__=="__main__":selftest()
