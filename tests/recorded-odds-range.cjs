// Presentation selects exactly one extreme, without changing the model or the 30-minute calculation.
const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path');
const html=fs.readFileSync(path.join(__dirname,'../index.html'),'utf8');
const start=html.indexOf('function rhpRecordedMoves(q)'),end=html.indexOf('const rhpMoveCache=',start);
assert(start>=0&&end>start);
const marketMoves=new Function(html.slice(start,end)+';return rhpRecordedMoves')();
const {priceMoves,matchesMove}=require('../scripts/hot_pots_all_runners.js');
const q={current:4,quoteAt:'2026-12-20T12:00:00Z',historicPreoff:true,points:[
 {at:'2026-12-20T10:00:00Z',od:8},{at:'2026-12-20T11:00:00Z',od:2},
 {at:'2026-12-20T11:30:00Z',od:5},{at:'2026-12-20T11:35:00Z',od:1},
 {at:'2026-12-20T12:01:00Z',od:99}
]};
for(const compute of [marketMoves,priceMoves]){
 const m=compute(q);
 assert.equal(m.high.price,8);assert(Math.abs(m.high.change-400/7)<1e-8);
 assert.equal(m.low.price,2);assert.equal(m.low.change,-200);
 assert.equal(m.extreme.basis,'low');assert.equal(m.extreme.change,-200);
 assert.equal(m.recent.price,5);assert.equal(m.recent.change,25);
 const short=compute({...q,current:2.1});assert.equal(short.extreme.basis,'high');assert(short.extreme.change>0);
 assert.equal(compute({...q,current:10}).high.change,0);
 assert.equal(compute({...q,current:1.5}).low.change,0);
 assert.equal(compute({...q,points:[]}).extreme,null);
 assert.equal(compute({...q,points:q.points.slice(0,2)}).recent,null);
}
assert(!matchesMove(priceMoves(q),'total'));
assert(matchesMove(priceMoves({...q,current:2.1}),'total'));
assert(matchesMove(priceMoves({...q,current:2.1}),'both'));
console.log('PASS: single strongest recorded extreme, pre-off cutoff, 30 min, no invented history and matching movement filters');
