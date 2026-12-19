// Run from the repository root: node tests/course-alias-regression.cjs
// Test the production identity, market join, racecard fallback, and ranking lookup
// directly, without depending on changing live odds or a browser.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const html = fs.readFileSync(path.join(__dirname, '..', 'index.html'), 'utf8');
const hotScript=fs.readFileSync(path.join(__dirname,'..','scripts','hot_pots_all_runners.js'),'utf8');
new vm.Script(hotScript,{filename:'scripts/hot_pots_all_runners.js'});
for (const match of html.matchAll(/<script\b([^>]*)>([\s\S]*?)<\/script>/gi)) {
  if (!/\bsrc\s*=|type\s*=\s*["'](?:application\/json|application\/ld\+json)/i.test(match[1])) {
    new vm.Script(match[2], {filename:'index.html inline script'});
  }
}
function section(from,to) {
  const start=html.indexOf(from), end=html.indexOf(to,start+from.length);
  assert.ok(start>=0&&end>start,'missing production section: '+from);
  return html.slice(start,end);
}
const source = [
  section('const num=x=>','let rows=[]'),
  section('function courseMatchKey(c)','function saveWatch()'),
  section('let racecardIndex=new Map()','const rhpMultiControls'),
  section('let rhpChartHistoryReady=false;','function rhpDecodeChartHistory'),
  section('function finishedRaceKey(course,off,day)','function resultLabel(info)'),
  section('function commentaryKey(course,date,time)','\n'),
  section('function s38key(c,d,t)','function s38field'),
  section('function rcKind(r)','// Racecards date selection.'),
  section('function rcRunnersForDate(day, resultsOnly=false)','function rcViewingRunners'),
  section('function rcAllScheduledRaces()','function rcMeetingCode'),
  hotScript.match(/const raceId=r=>[^;]+;/)[0],
].join('\n');
const ctx=vm.createContext({assert,console});
vm.runInContext(`
let rows=[],rhpRetainedDisplayRows=[],rhpMarketRows=[],finishedRaceIndex=new Map(),finishedRaceDetails=new Map(),finishedRaceUpdatedAt=0;
const day='2026-12-19';
function marketDateFor(choice){return choice==='tomorrow'?'2026-12-20':day;}
let rhpRaceDetailActive=false,rcSelectedDay='today',rcOverviewDays=['today'];
const rcDateKey=()=>day,rcViewingRunners=()=>rcRunnersForDate(day),rhpSelected=()=>['all'],rhpMatches=()=>true,rcField=(r,...fields)=>fields.map(f=>r[f]).find(Boolean);
const $=()=>({value:'William Hill'});
`+source,ctx);
const fixture=vm.runInContext(`
const times=['11:40','12:15','12:50','13:25','14:00','14:38','15:15'];
const off=t=>day+'T'+t+':00Z';
const horseFor=(t,i)=>t==='12:15'?(i===0?'Authodidacte':'Ubatuba'):'Runner '+t+' '+i;
const fixtureCards={runners:times.flatMap(t=>[0,1].map(i=>({date:day,course:'Haydock',race_time:off(t),horse:horseFor(t,i),type:'Chase',trainer:'Trainer '+i,jockey:'Jockey '+i})))};
const fixtureOdds={collected_at:day+'T11:49:00Z',prices:times.slice(1).flatMap(t=>[0,1].map(i=>({course:'Haydock Park',race_time:off(t),race_id:'odds-'+t,horse:horseFor(t,i)+(i===1?' (IRE)':''),bookmaker:'William Hill',decimal_odds:i===1?2.2:3.0})))};
const fixtureRankings={races:times.map(t=>({date:day,course:'Haydock',time:t,runners:[{horse:horseFor(t,0),rank:1},{horse:horseFor(t,1),rank:2}]}))};
({cards:fixtureCards,odds:fixtureOdds,rankings:fixtureRankings})
`,ctx);
function check({cards,odds,rankings},label,strict=true) {
  ctx.cards=cards; ctx.odds=odds; ctx.rankings=rankings;
  const stats=vm.runInContext(`
    (()=>{loadRacecardIndex(cards);
    const before=racecardRunners.filter(r=>courseMatchKey(r.course)==='haydock'&&(r.date||dateKey(r.race_time))===day);
    rows=build(odds,[]);rhpRetainedDisplayRows=rows;
    supplementRacecardsFromMarket();
    const after=racecardRunners.filter(r=>courseMatchKey(r.course)==='haydock'&&(r.date||dateKey(r.race_time))===day);
    const schedule=rcAllScheduledRaces().filter(r=>courseMatchKey(r.course)==='haydock');
    const card=after.find(r=>horseMatchKey(r.horse)==='ubatuba'&&clock(r.race_time)==='12:15');
    const price=card&&rcRow(card);
    const rank=card&&s38find(rankings,card.course,day,'12:15')?.runners.find(r=>horseMatchKey(r.horse)==='ubatuba')?.rank;
    return ({before:before.length,after:after.length,meetings:[...new Set(schedule.map(r=>r.course))],races:schedule.length,partial:after.filter(r=>r.marketListingOnly).length,trainer:card?.trainer,jockey:card?.jockey,price:price?.current,rank});})()
  `,ctx);
  assert.equal(stats.races,7,label);
  assert.deepEqual(Array.from(stats.meetings),['Haydock'],label);
  assert.equal(stats.before,stats.after,label);
  assert.equal(stats.partial,0,label);
  assert.ok(stats.trainer&&stats.jockey,label);
  assert.ok(stats.price>1,label);
  assert.equal(Number(stats.rank),2,label);
  if(strict)assert.equal(stats.price,2.2,label);
  console.log(label,JSON.stringify(stats));
}
vm.runInContext(`
  for(const [a,b] of [['Haydock','Haydock Park'],['Sandown','Sandown Park'],['Fontwell','Fontwell Park'],['Catterick','Catterick BR'],['Catterick','Catterick Bridge'],['Newcastle','Newcastle (AW)']])assert.equal(courseMatchKey(a),courseMatchKey(b));
  assert.equal(rhpCourseDisplay('Haydock Park'),'Haydock');
  assert.equal(raceId({race_id:'odds-123',course:'Haydock Park',race_time:off('12:15'),date:day}),raceId({race_id:'card-456',course:'Haydock',time:'12:15',date:day}));
  assert.equal(rhpCourseDisplay('Newcastle (AW)'),'Newcastle (AW)');
  assert.notEqual(courseMatchKey('Haydock'),courseMatchKey('Hereford'));
  assert.equal(finishedRaceKey('Haydock',off('12:15'),day),finishedRaceKey('Haydock Park',off('12:15'),day));
  assert.equal(commentaryKey('Haydock',day,'12:15'),commentaryKey('Haydock Park',day,'12:15'));
  assert.equal(rhpChartKey({course:'Haydock',race_time:off('12:15'),horse:'Ubatuba',bookmaker:'William Hill'}),rhpChartKey({course:'Haydock Park',race_time:off('12:15'),horse:'Ubatuba (IRE)',bookmaker:'William Hill'}));
`,ctx);
check(fixture,'Fixed Haydock regression');
if(process.argv[2])check(JSON.parse(fs.readFileSync(process.argv[2],'utf8')),'Captured live feeds',false);

 // Live-field regression: explicit NR/reserve status, withdrawn-only probability
 // rebalancing, and newly promoted runners must all agree across the app tabs.
vm.runInContext(
  section('const rhpIsWithdrawnRunner=x=>','// RHP_STAGE227_SHARED_PROBABILITY_V1')+
  section('function rhpCurrentProbabilityField(race)','function rhp227ChanceText'),ctx);
vm.runInContext(`
  (() => {
    const off='2026-12-19T12:07:00Z',course='Thurles';
    const base=(id,horse,number)=>({horse_id:id,horse,number,course,date:day,race_time:off});
    const a=base('a','A','1'),b=base('b','B','2'),c=base('c','C','3'),d=base('d','D','R4');
    const r={course,date:day,time:'12:07',race_time:off,field_size:3,probability_estimate_status:'AVAILABLE',
      runners:[{horse_id:'a',rank:1,estimated_win_probability:.5},{horse_id:'b',rank:2,estimated_win_probability:.3},{horse_id:'c',rank:3,estimated_win_probability:.2}]};
    racecardRunners=[a,b,c,d];
    assert.equal(rhp227Chance(r,r.runners[0]),.5);
    assert.ok(!rhpIsActiveDeclaration(d));
    racecardRunners=[{...a,number:'NR'},b,c,d];
    const conditional=rhpCurrentProbabilityField(r);
    assert.equal(conditional.conditional,true);assert.equal(conditional.runners[0].rank,1);
    assert.ok(Math.abs(rhp227Chance(r,r.runners[1])-.6)<1e-12);
    assert.equal(rhp227Chance(r,r.runners[0]),null);
    racecardRunners=[{...a,number:'NR'},b,c,{...d,number:'4'}];
    assert.equal(rhpCurrentProbabilityField(r),null);
    assert.equal(rhp227Chance(r,r.runners[1]),null);
    console.log('Late withdrawal and promoted reserve probability regression passed');
  })()
`,ctx);
