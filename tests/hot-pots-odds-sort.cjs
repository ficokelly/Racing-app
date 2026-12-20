// Regression: odds display sorting must not change model ranks or hide unpriced horses.
const assert=require('node:assert/strict');
const {sortHorseRows}=require('../scripts/hot_pots_all_runners.js');
const runners=[
 {rank:1,p:.35,quote:{current:10}},
 {rank:2,p:.25,quote:{current:2}},
 {rank:3,p:.2,quote:null},
 {rank:4,p:.1,quote:{current:2,historicPreoff:true}},
 {rank:5,p:.08,quote:{current:4}},
 {rank:6,p:.02,quote:{current:0}},
];
const ranks=rows=>rows.map(h=>h.rank);
assert.deepEqual(ranks(sortHorseRows(runners,'rank')),[1,2,3,4,5,6]);
assert.deepEqual(ranks(sortHorseRows(runners,'oddsAsc')),[2,4,5,1,3,6]);
assert.deepEqual(ranks(sortHorseRows(runners,'oddsDesc')),[1,5,2,4,3,6]);
assert.deepEqual(ranks(sortHorseRows(runners.filter(h=>h.rank<=3),'oddsAsc')),[2,1,3]);
assert.deepEqual(ranks(runners),[1,2,3,4,5,6]);
assert.equal(sortHorseRows(runners,'oddsAsc')[0],runners[1]);
console.log('PASS: odds order, ties, missing prices, retained pre-off quotes and unchanged model ranks');
