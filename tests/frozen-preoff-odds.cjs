// Regression: final displayed prices must not be erased by the next live snapshot.
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const html=fs.readFileSync(path.join(__dirname,'../index.html'),'utf8');
const lines=html.split('\n');
const section=(start,end)=>{
 const a=html.indexOf(start),b=html.indexOf(end,a);
 assert(a>=0&&b>a,start);return html.slice(a,b);
};
const decls=['const num=','const dateFmt=','const dateKey=','const raceClockFmt=','const clock=','const key=p=>','const personKey=','const horseMatchKey=','function courseMatchKey(','function rhpCourseDisplay(','function racecardKey(','function marketDateFor('];
const code=decls.map(n=>{const line=lines.find(l=>l.trim().startsWith(n));assert(line,n);return line;}).join('\n')+'\n'+
 section('const bookName=b=>{','const key=p=>')+section('function finishedRaceKey(','function resultForRace(')+section('function rhpChartKey(','function rhpDecodeChartHistory(')+section('function build(latest,history)','const rhpMultiControls=new Map();')+`
 let rows=[],rhpRetainedDisplayRows=[],rhpMarketRows=[],racecardIndex=new Map(),rhpChartHistoryReady=true;
 const rhpIsAbandoned=(course,day,time)=>course==='Cancelled';
 const rhpIsWithdrawnRunner=x=>x?.non_runner===true;
 return {rhpRefreshOddsDisplay,rhpDisplayOddsRows,rhpMarketDisplayRows,racecardKey,racecardIndex,dateKey};
 `;
const api=new Function(code)();
const {priceMoves}=require('../scripts/hot_pots_all_runners.js');
const now=Date.now(),off=now-60*60000,iso=t=>new Date(t).toISOString();
const q=(horse,rid,at,od,over={})=>({race_id:rid,course:'Thurles',race_time:iso(off),horse,bookmaker:'Paddy Power',decimal_odds:od,collected_at:iso(at),...over});
const snap=(at,prices)=>({collected_at:iso(at),prices});
const a=q('Mahollia','r1',off-40*60000,4),b=q('Mahollia','r1',off-10*60000,3),c=q('Mahollia','r1',off+60000,1.2),u=q('Palinca','r1',off-10*60000,5),future=q('Next','r2',now-1000,2.5,{race_time:iso(now+3600000)}),stale=q('Mahollia','r1',off-5*60000,2,{stale:true});
const history=[snap(off-40*60000,[a]),snap(off-10*60000,[b,u]),snap(off-5*60000,[stale]),snap(off+60000,[c])],latest=snap(now,[future]);
api.rhpRefreshOddsDisplay(latest,history);
const m=api.rhpDisplayOddsRows().find(x=>x.horse==='Mahollia');
assert.equal(m.current,3);assert.equal(m.quoteAt,b.collected_at);assert.equal(m.historicPreoff,true);
assert.deepEqual(m.points.map(x=>x.od),[4,3]);
const moves=priceMoves(m);
assert.equal(moves.first.price,4);assert.equal(moves.recent.price,4);assert(Math.abs(moves.recent.change-100/3)<1e-8);
assert(api.rhpDisplayOddsRows().some(x=>x.horse==='Palinca'));
assert.deepEqual(api.rhpMarketDisplayRows().map(x=>x.horse),['Next']);
api.rhpRefreshOddsDisplay(snap(now,[c,future]),history);
assert(api.rhpMarketDisplayRows().some(x=>x.horse==='Mahollia'&&x.current===3));
assert(api.rhpMarketDisplayRows().some(x=>x.horse==='Palinca'&&x.current===5));
const otherBook=q('Mahollia','r1',off-10*60000,6,{bookmaker:'William Hill'});
api.rhpRefreshOddsDisplay(latest,[...history,snap(off-10*60000,[otherBook])]);
assert.equal(api.rhpDisplayOddsRows().filter(x=>x.horse==='Mahollia').length,2);
const nr=q('Withdrawn','r1',off-10*60000,2),cancel=q('Abandoned','r3',off-10*60000,2,{course:'Cancelled'});
api.racecardIndex.set(api.racecardKey('Withdrawn','Thurles',api.dateKey(off)),{non_runner:true});
api.rhpRefreshOddsDisplay(latest,[...history,snap(off-10*60000,[nr,cancel])]);
assert(!api.rhpDisplayOddsRows().some(x=>['Withdrawn','Abandoned'].includes(x.horse)));
console.log('PASS: last pre-off price, first/30-minute comparison, graphs, bookmaker separation, market race visibility and withdrawn/abandoned filtering');
