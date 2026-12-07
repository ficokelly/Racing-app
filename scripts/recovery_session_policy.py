"""Bounded in-process recovery support. No network, DB writes or scoring here."""

def affected_ids(cards, selected_impact, approved_fields, normalize):
    # A full-field write may change another currently declared horse as well
    # as the requested target. Conservatively include every matching name/ID.
    focus={str(h) for ids in selected_impact.values() for h in ids}
    names={normalize(h.get("horse")) for e in approved_fields for h in e["result"]["runners"]}
    ids={str(h.get("horse_id")) for e in approved_fields for h in e["result"]["runners"] if h.get("horse_id")}
    return focus | {hid for hid,h in cards.items() if normalize(h["horse"]) in names or hid in ids}

def replace_audit_rows(prior, delta, focus, census):
    # Never silently drop an unrelated row or trust an incomplete delta.
    assert set(prior)==set(delta)
    focus=set(focus); census=set(census)
    assert focus<=census
    result={}
    for v in prior:
        old={str(r["horse_id"]):r for r in prior[v]}
        new={str(r["horse_id"]):r for r in delta[v]}
        assert len(old)==len(prior[v]) and set(old)==census,("INCOMPLETE_OR_DUPLICATE_PRIOR",v)
        assert len(new)==len(delta[v]) and set(new)==focus,("INCOMPLETE_OR_DUPLICATE_DELTA",v)
        result[v]=[new.get(str(r["horse_id"]),r) for r in prior[v]]
    return result

def selftest():
    cards={"a":{"horse":"Target"},"b":{"horse":"Same field"},"c":{"horse":"Other"},"d":{"horse":"Same Field"}}
    norm=lambda x:str(x or "").casefold()
    focus=affected_ids(cards,{"2026-10-19":{"a"}},[{"result":{"runners":[{"horse":"Same field"},{"horse":"Else","horse_id":"c"}]}}],norm)
    assert focus==set(cards)
    focus=affected_ids(cards,{"2026-10-19":{"a"}},[{"result":{"runners":[{"horse":"Same field"}]}}],norm)
    assert focus=={"a","b","d"}
    old={"shared":[{"horse_id":h,"state":"old"} for h in cards],"g5-stage167":[{"horse_id":h,"state":"old"} for h in cards]}
    delta={v:[{"horse_id":h,"state":"new"} for h in sorted(focus)] for v in old}
    new=replace_audit_rows(old,delta,focus,cards)
    assert all(r["state"]==("new" if r["horse_id"] in focus else "old") for rr in new.values() for r in rr)
    for bad in ({v:rr[:-1] for v,rr in delta.items()},{v:rr+[rr[0]] for v,rr in delta.items()}):
        try:replace_audit_rows(old,bad,focus,cards)
        except AssertionError:pass
        else:raise AssertionError("Invalid delta accepted")
    print("RECOVERY_SESSION_POLICY_OK: all field participants included; exact delta coverage; unrelated rows preserved")

if __name__=="__main__":selftest()
