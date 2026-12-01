"""Wednesday trial: verified scope/debut exceptions, independently rechecked against restored history."""
import sqlite3,json
DEBUTS=json.loads("[[\"hrs_17396347927\",\"Wicked Intentions\",\"Walk In The Park\",\"Desirable Court\",\"Catterick\",[\"https://www.irishracing.com/horse/Wicked-Intentions-GB/895270\",\"https://www.irishracing.com/racecards/Wed-2nd-Dec-2026/Catterick\"],\"FORM_PROFILE_AND_DECLARATION_NO_PRIOR_RUN\"],[\"hrs_17396177918\",\"Provencal\",\"Dark Angel\",\"Easter Lily\",\"Newcastle\",[\"https://www.irishracing.com/horse/Provencal-FR/894780\",\"https://paddocksense.com/races/2026-12-02/newcastle-aw/1620/\"],\"EXPLICIT_DEBUT_AND_FORM_PROFILE\"],[\"hrs_17396355228\",\"Alittleluck\",\"Sioux Nation\",\"Mystify Me\",\"Southwell\",[\"https://m.attheraces.com/festivals/racingleague/racecard/Southwell/02-December-2026/1700\",\"https://www.irishracing.com/racecards/Wed-2nd-Dec-2026/Southwell/1700\"],\"EXPLICIT_DEBUT_AND_DECLARATION\"],[\"hrs_17389253441\",\"Backstage Pass\",\"Showcasing\",\"Velvet Revolver\",\"Southwell\",[\"https://m.attheraces.com/festivals/racingleague/racecard/Southwell/02-December-2026/1700\",\"https://www.irishracing.com/racecards/Wed-2nd-Dec-2026/Southwell/1700\"],\"EXPLICIT_DEBUT_AND_DECLARATION\"],[\"hrs_17396313508\",\"Namrood\",\"Oasis Dream\",\"Platinum Pearl\",\"Southwell\",[\"https://m.attheraces.com/festivals/racingleague/racecard/Southwell/02-December-2026/1700\",\"https://www.irishracing.com/racecards/Wed-2nd-Dec-2026/Southwell/1700\"],\"EXPLICIT_DEBUT_AND_DECLARATION\"],[\"hrs_17396356271\",\"Rogue Prince\",\"Golden Horn\",\"Gracefilly\",\"Southwell\",[\"https://m.attheraces.com/festivals/racingleague/racecard/Southwell/02-December-2026/1700\",\"https://www.irishracing.com/racecards/Wed-2nd-Dec-2026/Southwell/1700\"],\"EXPLICIT_DEBUT_AND_DECLARATION\"],[\"hrs_17396357314\",\"Windy Ridge\",\"Ardad\",\"Malika I Jahan\",\"Southwell\",[\"https://m.attheraces.com/festivals/racingleague/racecard/Southwell/02-December-2026/1700\",\"https://www.irishracing.com/horse/Windy-Ridge-GB/895273\"],\"FORM_PROFILE_AND_DECLARATION_NO_PRIOR_RUN\"],[\"hrs_17396348970\",\"Lira Na Realta\",\"Lucky Vega\",\"Ivory Charm\",\"Dundalk\",[\"https://www.irishracing.com/racecards/Wed-2nd-Dec-2026/Dundalk/1540\",\"https://www.irishracing.com/horse/Lira-Na-Realta-IRE/895257\"],\"EXPLICIT_NEWCOMER_AND_FORM_PROFILE\"],[\"hrs_17396350013\",\"The Little Things\",\"Havana Grey\",\"Barroche\",\"Dundalk\",[\"https://www.irishracing.com/racecards/Wed-2nd-Dec-2026/Dundalk/1540\",\"https://www.irishracing.com/horse/The-Little-Things-IRE/895258\",\"https://www.racingpost.com/racecards/1138/dundalk-aw/2026-12-02/\"],\"FORM_DECLARATION_NO_PRIOR_RUN\"],[\"hrs_17392457537\",\"Rosay Queen\",\"Blue Point\",\"Mirai\",\"Dundalk\",[\"https://www.irishracing.com/racecards/Wed-2nd-Dec-2026/Dundalk/1540\",\"https://www.irishracing.com/horse/Rosay-Queen-IRE/885581\",\"https://www.racingpost.com/racecards/1138/dundalk-aw/2026-12-02/\"],\"FORM_DECLARATION_NO_PRIOR_RUN\"],[\"hrs_17396351056\",\"Callhimasulike\",\"Alkumait\",\"Bint Australia\",\"Dundalk\",[\"https://sharpbetting.co.uk/racecards/dundalkawire-202612021610\",\"https://www.sportinglife.com/racing/profiles/horse/1247339\",\"https://gg.co.uk/horse/callhimasulike/\",\"https://www.irishracing.com/racecards/Wed-2nd-Dec-2026/Dundalk/1610\"],\"EXPLICIT_UNRACED_NO_PREVIOUS_RUNS_AND_MATCHED_PEDIGREE\"]]")
def install(T):
    if getattr(T,'_stage247_scope_installed',False):return T
    T._stage247_scope_installed=True
    old_eligible=T.eligible_ref
    def eligible(ref):
        return old_eligible(ref) or bool(ref and ref.get('stage2_race_id')=='kaggle-deltaromeo-ukie:2026-10-27:bangor_on_dee:946215' and ref.get('date')=='2026-10-27' and ref.get('region_scope')=='GB' and T.venue(ref.get('course'))==T.venue('Bangor-on-Dee') and T.V.n(ref.get('race_type')).lower()=='hurdle' and T.V.n(ref.get('race_name'))==T.V.n("Jodie Standing's Point-To-Point Recruits Novices' Hurdle (GBB Race)") and ref.get('source_race_id')=='946215' and ref.get('evidence','').startswith('STAGE247W_VERIFIED_RULES_HURDLE|'))
    T.eligible_ref=eligible
    original=T.audit
    original_gaps=T.review_gaps
    def audit(db,ref,active,overlaps,final,ev):
        rows,hits,others=original(db,ref,active,overlaps,final,ev)
        cards={h['horse_id']:h for h in active}
        refs=T.refmap(ref)
        debut={x[0]:x for x in DEBUTS}
        for row in rows:
            hid=row['horse_id'];card=cards.get(hid)
            if not card:continue
            if row['status']=='POSSIBLE_DEBUT':
                proof=debut.get(hid)
                if not proof or T.V.n(card['horse'])!=T.V.n(proof[1]) or T.E.parent(card.get('sire'))!=T.E.parent(proof[2]) or T.E.parent(card.get('dam'))!=T.E.parent(proof[3]) or T.venue(card['course'])!=T.venue(proof[4]) or T.E.expected(card,T.TARGET):continue
                raw,_=T.E.scan(db,[card],T.TARGET)
                if not raw.get(hid):
                    row.update(status='VERIFIED_DEBUTANT',scope_sources=proof[5],debut_evidence=proof[6])
                continue
            if row['status']!='MISSING_FORM':continue
            if T.V.n(card['horse'])==T.V.n('National History') and hid=='hrs_55545735' and T.E.parent(card.get('sire'))==T.E.parent('Maxfield') and T.E.parent(card.get('dam'))==T.E.parent('American Victory') and T.E.expected(card,T.TARGET)=='2026-01-30':
                expected={'2025-08-06':('Kempton',5),'2025-08-27':('Kempton',2)}
                classification='OVERSEAS_FORM_EXCLUDED'; foreign_required=True
                sources=['https://www.irishracing.com/punchestown/horse/National-History-USA/834167','https://m.attheraces.com/form/horse/National-History/USA/3799668']
            elif T.V.n(card['horse'])==T.V.n('Blues Singer') and T.E.parent(card.get('sire'))==T.E.parent('Blue Bresil') and T.E.parent(card.get('dam'))==T.E.parent('Mayfair Music') and T.E.expected(card,T.TARGET)=='2026-11-10':
                expected={'2026-04-13':('Hexham',4),'2026-03-11':('Huntingdon',1),'2026-02-21':('Kempton',9),'2025-12-29':('Newbury',3),'2025-02-22':('Kempton',4),'2024-12-20':('Ascot',12),'2024-11-22':('Ascot',2),'2024-03-16':('Kempton',1)}
                classification='VOID_NONSTART_EXCLUDED';foreign_required=False
                sources=['https://www.racingpost.com/results/26/huntingdon/2026-11-10/930563/','https://www.irishracing.com/news/huntingdon-race-abandoned-after-withdrawn-horse-galloped-towards-runners/268547','https://www.irishracing.com/horse//Blues-Singer-GB/750785','https://race.watch/horses/blues-singer-40186391']
            else:continue
            raw,_=T.E.scan(db,[card],T.TARGET);matched={};foreign=[];unexpected=[]
            with sqlite3.connect(db) as c:
                for e in raw.get(hid,[]):
                    full=T.get_full(c,e['race_id'])
                    if not full:continue
                    rr=[h for h in full[1] if T.E.exact(card,T.V.aid(h))]
                    if len(rr)!=1:continue
                    if eligible(refs.get(e['race_id'])):
                        x=expected.get(e['date'])
                        if x and T.venue(e['course'])==T.venue(x[0]) and T.V.st(rr[0])==('FINISHED',x[1]):matched.setdefault(e['date'],[]).append(e['race_id'])
                        else:unexpected.append(e)
                    elif foreign_required and e['date']=='2026-01-30' and T.venue(e['course'])==T.venue('Meydan') and T.R.region(e['course']) not in ('GB','IRELAND') and T.V.st(rr[0])==('FINISHED',2):foreign.append(e['race_id'])
            if set(matched)==set(expected) and all(len(x)==1 for x in matched.values()) and not unexpected and (not foreign_required or len(foreign)==1):
                row.update(status=classification,scope_sources=sources,verified_eligible_dates=sorted(matched),excluded_date=T.E.expected(card,T.TARGET))
        return rows,hits,others
    def gaps(rows):
        # Unreviewed blank form must block scoring, not be silently treated as a debut.
        return original_gaps(rows)+[r for r in rows if r['status']=='POSSIBLE_DEBUT']
    T.audit=audit
    T.review_gaps=gaps
    return T
