// Trend line is fit against elapsed time, not observation number, and is separate from the actual odds.
const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path');
const html=fs.readFileSync(path.join(__dirname,'../index.html'),'utf8');
const start=html.indexOf('function rhpOddsTrend'),end=html.indexOf('function rhpSelectOddsPoint',start);
assert(start>=0&&end>start);
const {rhpOddsTrend,rhpOddsInteractivePlot}=new Function('safe','when','rhpGraphTimeAxis',html.slice(start,end)+';return {rhpOddsTrend,rhpOddsInteractivePlot}')(String,String,()=>'');
const p=(hour,od)=>({at:'2026-12-20T'+String(hour).padStart(2,'0')+':00:00Z',od});
for(const [pts,first,last] of [[[p(8,5),p(9,4),p(10,3)],5,3],[[p(8,2),p(9,2),p(10,2)],2,2],[[p(8,2),p(9,3),p(12,6)],2,6]]){
 const fit=rhpOddsTrend(pts);
 assert(Math.abs(fit.start-first)<1e-8&&Math.abs(fit.end-last)<1e-8);
 const graph=rhpOddsInteractivePlot(pts);
 assert(graph.includes('data-rhp-odds-trend')&&graph.includes('stroke-dasharray="1 4"')&&graph.includes('<polyline'));
}
assert.equal(rhpOddsTrend([p(8,2)]),null);
assert.equal(rhpOddsTrend([p(8,2),p(8,3)]),null);
assert(!rhpOddsInteractivePlot([p(8,2)]).includes('data-rhp-odds-trend'));
console.log('PASS: dotted trend line over elapsed time, existing history line, and insufficient observations');
