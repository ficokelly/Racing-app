"""Compare canonical declaration snapshots; emit only changed race IDs.
Input: {"races":[{"race_id":"...", "runners":[{"runner_id":"...", "status":"ACTIVE"}]}]}.
"""
import argparse,json,pathlib
def load(path):
    data=json.loads(pathlib.Path(path).read_text())
    races={}
    for race in data["races"]:
        rid=str(race["race_id"])
        if rid in races: raise ValueError("duplicate race ID: "+rid)
        runners={}
        for runner in race["runners"]:
            hid=str(runner["runner_id"])
            if hid in runners: raise ValueError("duplicate runner ID: "+hid)
            runners[hid]=str(runner["status"]).upper()
        races[rid]=runners
    return races
def compare(old,new):
    result=[]
    for rid in sorted(old.keys()|new.keys()):
        a,b=old.get(rid,{}),new.get(rid,{})
        added=sorted(b.keys()-a.keys())
        removed=sorted(a.keys()-b.keys())
        changed=sorted(k for k in a.keys()&b.keys() if a[k]!=b[k])
        if rid not in old or rid not in new or added or removed or changed:
            result.append({"race_id":rid,"added":added,"removed":removed,"status_changed":changed,"race_removed":rid not in new,"rescore":rid in new,"form_check":added})
    return result
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("previous");p.add_argument("current");a=p.parse_args()
    print(json.dumps({"changed_races":compare(load(a.previous),load(a.current))},indent=2))
