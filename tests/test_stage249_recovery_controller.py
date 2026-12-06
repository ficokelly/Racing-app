"""Offline regression fixtures; no network, real database, or live selections."""
import unittest
from scripts.stage249_recovery_controller import blocking,batches,key
from scripts.stage249_start_gate import publication_ready

class Diagnostics(unittest.TestCase):
    def test_unknown_status_blocks(self):
        r={"horse":"Example","horse_id":"h1","status":"UNRECOGNIZED"}
        self.assertEqual(blocking(r,{},set())[0]["kind"],"FORM_OR_IDENTITY")
    def test_known_debut_passes_only_without_conflicts(self):
        r={"horse":"Example","horse_id":"h1","status":"VERIFIED_DEBUTANT"}
        self.assertFalse(blocking(r,{},set()))
        self.assertEqual(blocking(r,{"unresolved_identity_or_scope_rows":1},set())[0]["kind"],"UNRESOLVED_SOURCE_IDENTITY")
    def test_multiple_older_gaps_not_lost(self):
        r={"horse":"Example","horse_id":"h1","status":"VERIFIED_RULES_HISTORY"}
        m={"missing_starts":[{"date":"2026-10-01","course":"A","source_race_id":"1"},{"date":"2026-10-02","course":"A","source_race_id":"2"}]}
        self.assertEqual(len(blocking(r,m,set())),2)
    def test_required_feature_not_silent(self):
        r={"horse":"Example","horse_id":"h1","status":"VERIFIED_RULES_HISTORY"}
        m={"richer_source_fields":[{"date":"2026-10-01","fields":["comment","rpr"]}]}
        self.assertEqual(blocking(r,m,{"comment"})[0]["fields"],["comment"])
    def test_bounded_batches_cover_every_task(self):
        tasks=[{"horse_id":str(i),"date":f"2026-11-{1+i%15:02d}","kind":"MISSING_SOURCE_START","source_race_id":str(i)} for i in range(60)]
        groups=list(batches(tasks))
        self.assertEqual({key(t) for g in groups for t in g},{key(t) for t in tasks})
        self.assertTrue(all(len({t["horse_id"] for t in g})<=25 and len({t["date"] for t in g})<=10 for g in groups))
        self.assertFalse(list(batches(tasks,{key(t) for t in tasks})))
    def test_selection_date_and_ranks(self):
        day="2026-12-06"
        cards={"runners":[{"date":day,"race_id":"r","horse_id":"a"},{"date":day,"race_id":"r","horse_id":"b"}]}
        ranks={"day":day,"pending_race_ids":[],"races":[{"date":day,"race_id":"r","runners":[{"horse_id":"a","rank":1},{"horse_id":"b","rank":2}]}]}
        self.assertTrue(publication_ready(cards,ranks,day)[0])
        self.assertFalse(publication_ready(cards,{**ranks,"day":"2026-12-05"},day)[0])
        self.assertFalse(publication_ready(cards,{**ranks,"pending_race_ids":["r"]},day)[0])
        ranks["races"][0]["runners"][0]["horse_id"]="other"
        self.assertFalse(publication_ready(cards,ranks,day)[0])

if __name__=="__main__":unittest.main()
