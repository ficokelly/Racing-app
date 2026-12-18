/* Hot Pots All Runners: read-only presentation of published Balanced rankings. */
(function(){
'use strict';
const prob=h=>{const x=h?.estimated_win_probability??h?.win_probability;return typeof x==='number'&&Number.isFinite(x)&&x>=0&&x<=1?x:null};
const active=h=>!!h&&!['abandoned','cancelled','canceled','void'].includes(String(h.race_status||'').toLowerCase())&&!rhpIsWithdrawnRunner(h)&&!/^R\d+$/i.test(String(h.number||''))&&!['reserve','res','reservepending','standby'].includes(String(h.runner_status||h.reserve_status||h.status||'').toLowerCase().replace(/[^a-z]/g,''))&&!['true','1','yes'].includes(String(h.is_reserve??'').toLowerCase())&&!['true','1','yes'].includes(String(h.reserve_pending??'').toLowerCase());
function assess(r,cards,finished=false){
 const ordered=[...(r.runners||[])].sort((a,b)=>Number(a.rank)-Number(b.rank));
 if(ordered.length<2||ordered.length!==Number(r.field_size)||ordered.some((h,i)=>Number(h.rank)!==i+1||prob(h)===null)||Math.abs(ordered.reduce((s,h)=>s+prob(h),0)-1)>1e-6)return {runners:[],reason:'Complete published probabilities not available'};
 const id=h=>String(h.horse_id||'');
 const all=new Map(cards.map(h=>[id(h),h]));
 if(!cards.length||all.size!==cards.length||ordered.some(h=>!id(h)||!all.has(id(h)))||new Set(ordered.map(id)).size!==ordered.length)return {runners:[],reason:'Current declarations cannot be matched to the published field'};
 const ids=new Set(ordered.map(id));
 if(!finished&&cards.some(h=>active(h)&&!ids.has(id(h))))return {runners:[],reason:'New active runner awaits assessment'};
 const kept=finished?ordered:ordered.filter(h=>active(all.get(id(h))));
 if(kept.length<2)return {runners:[],reason:'Insufficient active runners'};
 const mass=kept.reduce((s,h)=>s+prob(h),0);
 if(!(mass>0))return {runners:[],reason:'Published probability unavailable'};
 const conditional=kept.length!==ordered.length;
 const runners=kept.map((h,i)=>({...h,rank:i+1,p:conditional?prob(h)/mass:prob(h),card:all.get(id(h))}));
 const p=runners[0].p,q=runners[1].p;
 return {runners,gap:100*(p-q),relative:q>0?100*(p-q)/q:null,conditional};
}
// Presentation-only grouping: explicit non-handicap wins over the word handicap.
function handicapGroup(r){
 const fields=[r.category,r.type,r.race_type,r.race_name].map(v=>String(v||'').toLowerCase().replace(/[_-]+/g,' ').trim()).filter(v=>v&&!/^(unclassified|unknown|other|n\/a)$/.test(v));
 if(fields.some(v=>/\b(?:non|not)\s+(?:a\s+)?(?:handicap|hcap|hcp)\b/.test(v)))return 'nonhandicap';
 if(fields.some(v=>/\b(?:handicap|hcap|hcp|nursery)\b/.test(v)))return 'handicap';
 return fields.length?'nonhandicap':'unknown';
}
if(typeof module!=='undefined'&&module.exports){module.exports={assess,prob,handicapGroup};return}
const host=document.getElementById('powerview');if(!host||document.getElementById('rhp-all-runners'))return;
const style=document.createElement('style');style.textContent=
'#rhp-ar-tabs{display:grid;grid-template-columns:1fr 1fr;gap:7px;margin:0 0 12px}#rhp-ar-tabs button,#rhp-all-runners button,#rhp-all-runners input,#rhp-all-runners select{font:inherit;color:var(--rhp-ink,inherit)}#rhp-ar-tabs button,.ar-chip{border:1px solid var(--rhp-edge,#52646c);border-radius:8px;background:var(--rhp-card,#182b37);padding:10px 8px;cursor:pointer}#rhp-ar-tabs button[aria-selected=true],#rhp-all-runners .ar-chip[aria-pressed=true]{background:var(--theme-accent,#087d58);color:white;border-color:transparent}#rhp-all-runners[hidden],#rhp-ar-original[hidden]{display:none!important}#rhp-all-runners{font-size:14px}#rhp-all-runners .ar-sticky{position:sticky;top:0;z-index:49;background:var(--theme-bg,var(--rhp-card,#182b37));padding:5px 0 8px}#rhp-all-runners .ar-times{display:flex;gap:6px;overflow-x:auto;scrollbar-width:thin;padding:4px 0}#rhp-all-runners .ar-time{flex:0 0 77px;padding:5px 3px;text-align:center;min-height:44px}#rhp-all-runners .ar-time small{display:block;font-size:10px;overflow-wrap:anywhere;line-height:1.15}#rhp-all-runners .ar-toolbar{display:flex;align-items:center;gap:8px;justify-content:space-between;margin:6px 0}#rhp-all-runners .ar-toolbar button{flex:1}#rhp-all-runners .ar-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}#rhp-all-runners .ar-filters label{display:block;font-size:12px}#rhp-all-runners .ar-filters select,#rhp-all-runners .ar-filters input[type=number]{width:100%;min-width:0;background:var(--rhp-card,#182b37);color:var(--rhp-ink,inherit);padding:8px;border:1px solid var(--rhp-edge,#52646c);border-radius:7px}#rhp-all-runners .ar-checks{max-height:150px;overflow:auto;display:grid;gap:4px;padding:5px}#rhp-all-runners .ar-checks label{display:flex;align-items:center;gap:6px}#rhp-all-runners .ar-race{scroll-margin-top:83px;margin:10px 0;padding:13px;border:1px solid var(--rhp-edge,#52646c);border-radius:12px;background:var(--rhp-card,#182b37)}#rhp-all-runners .ar-heading,#rhp-all-runners .ar-horsehead{display:flex;align-items:center;justify-content:space-between;gap:8px}#rhp-all-runners .ar-heading h2{margin:0;font-size:19px}#rhp-all-runners .ar-stats{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px;padding:10px 0}#rhp-all-runners .ar-stats small,#rhp-all-runners .ar-gap small,#rhp-all-runners .ar-horsehead small{display:block;font-size:11px;opacity:.8}#rhp-all-runners .ar-stats strong{font-size:18px;font-variant-numeric:tabular-nums}#rhp-all-runners .ar-gap{display:grid;grid-template-columns:1fr 1fr;gap:10px;background:var(--rhp-soft,var(--theme-panel,#203642));padding:10px;border-radius:8px}#rhp-all-runners .ar-gap strong{font-size:23px;font-variant-numeric:tabular-nums}#rhp-all-runners .ar-horse{border-bottom:3px solid var(--rhp-edge,#52646c);padding:10px 0;margin:0}#rhp-all-runners .ar-horse:last-child{border-bottom:0}#rhp-all-runners .ar-horse summary{list-style:none;color:inherit;cursor:pointer}#rhp-all-runners .ar-horse summary::-webkit-details-marker{display:none}#rhp-all-runners .ar-horsehead b{display:block;font-size:16px;overflow-wrap:anywhere}#rhp-all-runners .ar-horsehead .ar-price{text-align:right;white-space:nowrap}#rhp-all-runners .ar-price strong{font-size:22px;font-variant-numeric:tabular-nums}#rhp-all-runners .ar-leading{color:var(--rhp-positive,#3abf83)}#rhp-all-runners .ar-negative{color:var(--rhp-negative,#ed8585)}#rhp-all-runners .ar-bar{height:6px;background:var(--rhp-edge,#52646c);border-radius:8px;overflow:hidden;margin-top:7px}#rhp-all-runners .ar-bar i{display:block;height:100%;background:#98a5b5;border-radius:8px}#rhp-all-runners .ar-chevron{font-size:17px;opacity:.7}#rhp-all-runners details[open] .ar-chevron{transform:rotate(180deg)}#rhp-all-runners .ar-details{padding:10px 0}#rhp-all-runners .ar-details .rhp-runner-card{margin:0;padding:8px;box-shadow:none}#rhp-all-runners .ar-basis{font-size:11px;opacity:.8;margin:5px 0}#rhp-all-runners .ar-facts{display:grid;grid-template-columns:1fr 1fr;gap:7px;margin:8px 0}#rhp-all-runners .ar-facts small{display:block;opacity:.8}';
style.textContent+=`
#rhp-ar-tabs{grid-template-columns:repeat(3,minmax(0,1fr));gap:5px}
#rhp-ar-tabs button{font-size:13px;padding:10px 3px;white-space:nowrap;min-width:0}
#rhp-all-runners .ar-race{padding:12px;background:var(--theme-panel,var(--rhp-card,#182b37));color:var(--theme-text,var(--rhp-ink,inherit));border-color:var(--theme-border,var(--rhp-edge,#52646c))}
#rhp-all-runners .ar-heading{gap:6px;flex-wrap:wrap}
#rhp-all-runners .ar-heading h2{font-size:17px}
#rhp-all-runners .ar-subtitle{margin:4px 0 7px;font-size:12px;color:var(--theme-muted,inherit)}
#rhp-all-runners .ar-metrics{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));column-gap:8px;row-gap:8px;padding:9px 0 10px;border-top:1px solid var(--theme-border,var(--rhp-edge,#52646c));border-bottom:1px solid var(--theme-border,var(--rhp-edge,#52646c))}
#rhp-all-runners .ar-metrics small{display:block;color:var(--theme-muted,inherit);font-size:11px;line-height:1.2}
#rhp-all-runners .ar-metrics strong{display:block;font-size:16px;line-height:1.35;font-variant-numeric:tabular-nums;white-space:nowrap}
#rhp-all-runners .ar-relative{grid-column:2 / 4}
#rhp-all-runners .ar-columns{display:grid;grid-template-columns:18px minmax(0,1fr) 64px 46px 14px;gap:6px;align-items:center}
#rhp-all-runners .ar-columns .ar-number{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
#rhp-all-runners .ar-columnhead{padding:8px 0 4px;font-size:11px;color:var(--theme-muted,inherit)}
#rhp-all-runners .ar-horse{padding:8px 0;border-color:var(--theme-border,var(--rhp-edge,#52646c))}
#rhp-all-runners .ar-horse summary{color:inherit!important}
#rhp-all-runners .ar-horse-name{font-size:13px;line-height:1.3;overflow-wrap:anywhere;min-width:0}
#rhp-all-runners .ar-rank{font-size:12px;color:var(--theme-muted,inherit)}
#rhp-all-runners .ar-win{display:inline-block;min-width:64px;box-sizing:border-box;text-align:center;border-radius:5px;padding:0 3px;font-size:14px;line-height:21px;font-weight:750;white-space:nowrap;font-variant-numeric:tabular-nums}
#rhp-all-runners .ar-odds{font-size:13px}
#rhp-all-runners .ar-chevron{text-align:center;font-size:14px}
#rhp-all-runners .ar-bar{height:8px;margin-top:5px;background:color-mix(in srgb,var(--theme-text,#edf7f8) 18%,transparent)}
#rhp-all-runners .ar-bar i{background:var(--theme-muted,#a9bad0)}

#rhp-all-runners .ar-negative{color:var(--theme-negative,var(--rhp-negative,#c84c4c))}
#rhp-all-runners .ar-leading{color:var(--theme-positive,var(--rhp-positive,#15965b))}
#rhp-all-runners .ar-nav{display:flex;justify-content:space-between;align-items:center;gap:8px;margin-top:10px}
#rhp-all-runners .ar-nav button{font-size:12px}
#rhp-all-runners .ar-nav button:disabled{opacity:.45;cursor:default}
#rhp-all-runners .ar-gap-link{font:inherit!important;background:none;border:0;padding:0;text-align:left;color:inherit;cursor:pointer}
#rhp-all-runners .ar-leader-title{display:grid;grid-template-columns:minmax(0,1fr) 68px 48px;gap:7px;align-items:center;margin-top:9px}
#rhp-all-runners .ar-leader-title b{font-size:16px;overflow-wrap:anywhere}
#rhp-all-runners .ar-leader-title .ar-number{text-align:right;font-variant-numeric:tabular-nums}
#rhp-all-runners .ar-leader-title small{display:block;font-size:10px;color:var(--theme-muted,inherit)}
#rhp-all-runners .ar-gap-detail summary{font-size:12px}
#rhp-all-runners .ar-sticky[hidden],#rhp-all-runners .ar-filters label[hidden]{display:none!important}
#rhp-all-runners .ar-sticky{top:env(safe-area-inset-top,0px)}
#rhp-all-runners .ar-basis{font-size:10px;margin:6px 0 0}
@media(max-width:350px){#rhp-all-runners .ar-columns{grid-template-columns:14px minmax(0,1fr) 56px 41px 12px;gap:4px}#rhp-all-runners .ar-win{font-size:12px;min-width:56px;padding:0 2px}#rhp-all-runners .ar-metrics strong{font-size:14px}}
`;
style.textContent+=`
#rhp-all-runners .ar-filters{margin:8px 0 10px;padding:0;border:1px solid var(--theme-border,var(--rhp-edge,#52646c));border-radius:10px;background:var(--theme-panel,var(--rhp-card,#182b37));color:var(--theme-text,var(--rhp-ink,inherit))}
#rhp-all-runners .ar-filters>summary{padding:12px;min-height:44px;color:var(--theme-text,var(--rhp-ink,#edf7f8))!important;font-weight:700;font-size:14px}
#rhp-all-runners .ar-filters .ar-grid{padding:0 12px 12px!important;gap:12px 9px;align-items:start}
#rhp-all-runners .ar-filters label,#rhp-all-runners .ar-filter-label{display:block;color:var(--theme-text,var(--rhp-ink,#edf7f8))!important;font-size:12px;font-weight:600;line-height:1.35;min-width:0}
#rhp-all-runners .ar-filters select,#rhp-all-runners .ar-filters input[type=number],#rhp-all-runners .ar-picker>summary{display:block;width:100%;margin-top:5px;min-height:43px;padding:9px 10px;font-size:14px;font-weight:400;background:var(--theme-inner,var(--rhp-card,#182b37))!important;color:var(--theme-text,var(--rhp-ink,#edf7f8))!important;border:1px solid var(--theme-border,var(--rhp-edge,#52646c));border-radius:7px;box-sizing:border-box}
#rhp-all-runners .ar-filters input::placeholder{color:var(--theme-muted,#9bb1bb)!important;opacity:1}
#rhp-all-runners .ar-picker{position:relative;margin:0;min-width:0}
#rhp-all-runners .ar-picker>summary{display:flex;align-items:center;justify-content:space-between;gap:4px;list-style:none;cursor:pointer}
#rhp-all-runners .ar-picker>summary::-webkit-details-marker{display:none}
#rhp-all-runners .ar-picker>summary::after{content:'⌄';flex:none}
#rhp-all-runners .ar-picker>summary span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;min-width:0}
#rhp-all-runners .ar-picker[open]>summary::after{content:'⌃'}
#rhp-all-runners .ar-checks{max-height:210px;overflow:auto;display:grid;gap:0;padding:4px;border:1px solid var(--theme-border,var(--rhp-edge,#52646c));border-radius:7px;background:var(--theme-panel,var(--rhp-card,#182b37));margin-top:4px}
#rhp-all-runners .ar-checks label{display:flex!important;align-items:center;gap:8px;padding:8px 3px;min-height:36px;font-size:13px;font-weight:400;color:var(--theme-text,var(--rhp-ink,#edf7f8))!important;overflow-wrap:anywhere}
#rhp-all-runners .ar-checks input[type=checkbox]{appearance:auto!important;-webkit-appearance:checkbox!important;accent-color:var(--theme-accent,#087d58);width:18px!important;height:18px!important;min-width:18px!important;min-height:18px!important;margin:0!important;padding:0!important;flex:0 0 18px}
#rhp-all-runners .ar-checks button{font-size:12px;font-weight:600;padding:7px 4px;min-height:34px;background:transparent;color:var(--theme-text,var(--rhp-ink,#edf7f8))!important;border:0;text-align:left;cursor:pointer}
#rhp-all-runners .ar-filter-note{margin:0;padding:0 12px 12px;color:var(--theme-muted,#9bb1bb)!important;font-size:11px}
#rhp-all-runners #ar-reset{grid-column:1/-1;min-height:40px;color:var(--theme-text,var(--rhp-ink,#edf7f8))!important;background:var(--theme-inner,var(--rhp-card,#182b37));font-weight:600}
#rhp-all-runners .ar-filters [hidden]{display:none!important}
`;
style.textContent+=`
#rhp-all-runners .ar-change{display:grid;align-items:center;grid-template-columns: minmax(0,1fr) max-content;gap:4px;padding:6px 72px 0 24px;font-variant-numeric:tabular-nums;font-size:11.5px;line-height:18px;color:var(--theme-muted)}
#rhp-all-runners .ar-change.lead{padding:6px 55px 0 0}
#rhp-all-runners .ar-change strong{font-size:11.5px;line-height:19px;border-radius:5px;text-align:center;min-width:64px;white-space:nowrap;padding:0 6px;font-weight:700}
#rhp-all-runners .ar-change .na{background:#d7dfe7;color:#495c70}
@media(max-width:350px){#rhp-all-runners .ar-change{padding-right:61px;padding-left:18px;font-size:10.5px}#rhp-all-runners .ar-change strong{font-size:10.5px;min-width:56px;padding:0 3px}}


#rhp-all-runners .ar-bar{height:7px;margin-top:4px}
#rhp-all-runners .ar-horse{padding:10px 0 12px;border-bottom-color:color-mix(in srgb,var(--theme-muted,#abbccc) 64%,var(--theme-panel,#182b37))}
#rhp-all-runners .odds-track{height:7px;position:relative;background:color-mix(in srgb,var(--theme-text,#edf7f8) 15%,transparent);border-radius:4px;margin:5px 0 1px}
#rhp-all-runners .odds-track.lead{margin-bottom:13px}
#rhp-all-runners .odds-track::after{content:'';position:absolute;left:50%;width:2px;transform:translateX(-50%);top:-3px;bottom:-3px;border-radius:1px;background:var(--theme-muted,#abbccc)}
#rhp-all-runners .odds-track i{filter:brightness(var(--ar-fill-brightness,1));height:100%;position:absolute;top:0}
#rhp-all-runners .odds-track .ar-drift-fill{right:50%;border-radius:8px 0 0 8px}
#rhp-all-runners .odds-track .ar-shorten-fill{left:50%;border-radius:0 8px 8px 0}
#rhp-all-runners .ar-move-key summary{display:grid;grid-template-columns:1fr auto 1fr;position:relative;margin:0 13px;gap:8px}
#rhp-all-runners .ar-move-key summary::after{display:none}
#rhp-all-runners .ar-move-key summary b{display:flex;align-items:center;gap:7px;color:var(--ar-drift,#ac2136)}
#rhp-all-runners .ar-move-key summary b:last-child{color:var(--ar-shorten,#006e45)}
#rhp-all-runners .ar-move-key summary b:first-child::after,#rhp-all-runners .ar-move-key summary b:last-child::before{content:'';flex:1;background:linear-gradient(to right,#b3162f,#f39794);height:5px;border-radius:4px}
#rhp-all-runners .ar-move-key summary b:last-child::before{background:linear-gradient(to right,#76cfaa,#006942)}
#rhp-all-runners .ar-move-key summary span{font-weight:600}
#rhp-all-runners .ar-move-key summary::-webkit-details-marker{display:none}

#rhp-all-runners .ar-move-key{margin:7px 0 12px;color:var(--theme-muted,inherit);font-size:11px}
#rhp-all-runners .ar-move-key summary{cursor:pointer;list-style:none;padding:2px 0;font-size:11px;color:inherit}
#rhp-all-runners .ar-move-key p{line-height:1.55;margin:6px 13px}
:root:is([data-rhp-theme="emerald"],[data-rhp-theme="navy"],[data-rhp-theme="carbon"],[data-rhp-theme="plum"]) #rhp-all-runners{--ar-drift:#ffa2a2;--ar-shorten:#84e1af;--ar-fill-brightness:1.28}
`;
document.head.append(style);
// Use the full assessed field in both views, including when only the leader is shown.
function winRange(runners){
 const probabilities=runners.map(h=>h.p);
 return {low:Math.min(...probabilities),high:Math.max(...probabilities)};
}
const winTints=[[180,30,54],[255,168,139],[255,215,112],[126,214,161],[4,114,70]];
const winFills=[[179,22,47],[234,87,51],[218,149,8],[42,165,94],[0,105,66]];
function winDisplay(p,{low,high}){
 // Equal leaders share green, even when every runner is tied. Only colour is scaled.
 const relative=high===low?1:(p-low)/(high-low);
 const t=relative*4,i=Math.min(Math.floor(t),3);
 const interpolate=stops=>stops[i].map((v,k)=>Math.round(v+(stops[i+1][k]-v)*(t-i)));
 const tint=interpolate(winTints),fill=interpolate(winFills);
 const luminance=tint.map(v=>v/255).map(c=>c<=0.04045?c/12.92:((c+.055)/1.055)**2.4).reduce((sum,c,k)=>sum+c*[.2126,.7152,.0722][k],0);
 const ink=luminance<=.18?'#fff':luminance<.23?'#000':'#101b25';
 return {
  badge:'<strong class="ar-win" style="color:'+ink+';background:rgb('+tint.join(',')+')">'+pct(100*p)+'</strong>',
  bar:'<div class="ar-bar" aria-hidden="true"><i style="width:'+(100*p).toFixed(4)+'%;background:rgb('+fill.join(',')+')"></i></div>'
 };
}
function movement(q,lead=false){
 const wrap='<div class="ar-change'+(lead?' lead':'')+'">';
 if(!q||q.baselineLabel!=='First recorded'||!Number.isFinite(q.move)||!Number.isFinite(q.earlier)||q.earlier<=1)return wrap+'<span>No comparison</span><strong class="na">—</strong></div>';
 // Markets already computes the change on odds excluding stake for this bookmaker.
 const m=q.move,a=Math.abs(m),plus=m>0,dir=plus?'Shortened':m<0?'Drifted':'Unchanged';
 const palette=plus?[[223,241,233],[129,213,167],[4,114,70]]:[[249,229,230],[249,155,148],[180,30,54]];
 const t=Math.min(a/50,1)*2,i=Math.min(Math.floor(t),1),bg=palette[i].map((n,k)=>Math.round(n+(palette[i+1][k]-n)*(t-i)));
 const dark=plus?'#053c2a':'#5a101e';
 const bright=(bg[0]*299+bg[1]*587+bg[2]*114)/1000;
 const luminance=bg.map(c=>c/255).map(c=>c<=0.04045?c/12.92:((c+.055)/1.055)**2.4).reduce((sum,c,k)=>sum+c*[.2126,.7152,.0722][k],0);
 const color=luminance<=.18?'white':luminance<.23?'#000':(bright<178?'#101b25':dark);
 const label=(plus?'+':m<0?'−':'')+a.toFixed(1)+'%';
 const shade=plus?[[101,196,156],[24,161,101],[0,105,66]]:[[243,149,145],[229,86,86],[179,22,47]];
 const fill=shade[i].map((n,k)=>Math.round(n+(shade[i+1][k]-n)*(t-i)));
 // Each half spans 100%. Keep the full percentage even when a drift exceeds the scale.
 const bar='<div class="odds-track'+(lead?' lead':'')+'" aria-hidden="true"><i class="'+(plus?'ar-shorten-fill':m<0?'ar-drift-fill':'ar-steady')+'" style="width:'+Math.min(50,a/2)+'%;background:rgb('+fill.join(',')+')"></i></div>';
 return wrap+'<span>First price · '+q.earlier.toFixed(2)+'</span><strong aria-label="'+dir+' '+a.toFixed(1)+'%" '+(m===0?'class="na"':'style="color:'+color+';background:rgb('+bg.join(',')+')"')+'>'+label+'</strong></div>'+bar;
}


const original=document.createElement('div');original.id='rhp-ar-original';while(host.firstChild)original.append(host.firstChild);
const tabs=document.createElement('div');tabs.id='rhp-ar-tabs';tabs.setAttribute('role','tablist');tabs.innerHTML='<button type="button" role="tab" id="rhp-ar-tab-picks" aria-controls="rhp-ar-original" aria-selected="true">Selections</button><button type="button" role="tab" id="rhp-ar-tab-all" aria-controls="rhp-all-runners" aria-selected="false">All Races</button><button type="button" role="tab" id="rhp-ar-tab-gaps" aria-controls="rhp-all-runners" aria-selected="false">Hot Pots</button>';
const panel=document.createElement('div');panel.id='rhp-all-runners';panel.hidden=true;panel.setAttribute('role','tabpanel');panel.setAttribute('aria-labelledby','rhp-ar-tab-all');original.setAttribute('role','tabpanel');original.setAttribute('aria-labelledby','rhp-ar-tab-picks');host.append(tabs,original,panel);
let mode='picks',day=null,chosen='',dayKey='',opened=new Set(),filters={meeting:new Set(),time:new Set(),raceClass:'all',discipline:new Set(),sort:'gap',minGap:'',minRelative:'',minWin:'',odds:'all',minOdds:'',maxOdds:'',tip:'all',status:'upcoming'};
try{const saved=sessionStorage.getItem('rhp-hot-pots-subtab');mode=['all','gaps'].includes(saved)?saved:'picks'}catch(_){}
panel.innerHTML='<div class="ar-toolbar"><button class="ar-chip" data-ar-day="today">Today</button><button class="ar-chip" data-ar-day="tomorrow">Tomorrow</button><span id="ar-book" class="hint"></span></div><div class="ar-sticky"><div id="ar-times" class="ar-times" aria-label="Race times"></div></div><details class="rhp-disclosure ar-filters" id="ar-filters"><summary>Filters and sorting</summary><div class="ar-grid" style="padding:8px"><div class="ar-filter-field"><span class="ar-filter-label">Meeting</span><details class="ar-picker" data-ar-picker="meeting"><summary aria-label="Meeting"><span id="ar-meeting-summary">All meetings</span></summary><div class="ar-checks" id="ar-meeting"></div></details></div><div class="ar-filter-field"><span class="ar-filter-label">Race time</span><details class="ar-picker" data-ar-picker="time"><summary aria-label="Race time"><span id="ar-time-summary">All times</span></summary><div class="ar-checks" id="ar-time"></div></details></div><div class="ar-filter-field"><span class="ar-filter-label">Discipline</span><details class="ar-picker" data-ar-picker="discipline"><summary aria-label="Discipline"><span id="ar-discipline-summary">All disciplines</span></summary><div class="ar-checks" id="ar-discipline"></div></details></div><label>Race type<select id="ar-raceClass"><option value="all">All</option><option value="handicap">Handicap</option><option value="nonhandicap">Non-handicap</option></select></label><label>Minimum PP gap<input id="ar-minGap" type="number" min="0" max="100" step="0.1" placeholder="All"></label><label>Minimum relative advantage %<input id="ar-minRelative" type="number" min="0" step="1" placeholder="All"></label><label>Minimum Rank 1 win %<input id="ar-minWin" type="number" min="0" max="100" step="1" placeholder="All"></label><label>Rank 1 decimal odds<select id="ar-odds"><option value="all">All odds</option><option value="le2">2/1 or less</option><option value="2to5">Over 2/1–5/1</option><option value="5to10">Over 5/1–10/1</option><option value="gt10">Over 10/1</option><option value="custom">Custom decimal</option></select></label><label>Min decimal odds<input id="ar-minOdds" type="number" min="1.01" step="0.01" placeholder="All"></label><label>Max decimal odds<input id="ar-maxOdds" type="number" min="1.01" step="0.01" placeholder="All"></label><label>Selection type<select id="ar-tip"><option value="all">All</option><option value="NAP">NAP</option><option value="NB">NB</option></select></label><label>Race status<select id="ar-status"><option value="upcoming">Awaiting result</option><option value="all">All races</option></select></label><label style="grid-column:1/-1">Sort races by<select id="ar-sort"><option value="gap">Biggest absolute gap</option><option value="relative">Biggest relative advantage</option><option value="win">Highest Rank 1 win %</option><option value="odds">Shortest Rank 1 odds</option><option value="time">Race time</option></select></label><button class="ar-chip" id="ar-reset">Reset filters</button></div><p class="ar-filter-note">Filters apply to whole races.</p></details><p class="hint" id="ar-count" aria-live="polite"></p><details class="ar-move-key"><summary><b>← Drifting</b><span>0%</span><b>Shortening →</b></summary><p>The upper bar shows the model win probability. Green marks the highest win probability in this race and red the lowest. Amber is halfway between them. Tied leaders share green. The number and bar length show the actual win probability. The lower bar compares the current odds with the first price recorded for the same bookmaker. A move from 5.00 to 4.00 shows +25.0%, using odds excluding the stake, as in Markets.</p><p>The centre marks no change. Colour deepens up to 50% and each side spans 100%. Larger moves show their full percentage. A dash means no reliable comparison is available.</p></details><div id="ar-races"></div>';
const el=id=>document.getElementById(id);
const pct=x=>typeof x==='number'&&Number.isFinite(x)?x.toFixed(2)+'%':'—';
const signed=x=>typeof x==='number'&&Number.isFinite(x)?(x>0?'+':'')+pct(x):'—';
const numText=x=>typeof x==='number'&&Number.isFinite(x)?x:'—';
const raceId=r=>String(r.race_id||[r.date,r.course,r.race_time].join('|'));
const kind=r=>r.race_group==='aw'||r.code==='AW'?'AW':r.race_group==='jumps'||/^(CHASE|HURDLE|NH_FLAT)/.test(r.category||'')?'Jumps':'Flat';
const type=r=>String(r.category||r.race_type||r.race_name||'Unclassified').replace(/_/g,' ');
const modelName=m=>({'STAGE148_B2_NATIVE_A_FEATURE_REPLAY':'148 B2','LEGACY_A_NATIVE_HISTORICAL':'Legacy A','LEGACY_C_V2_NATIVE_HISTORICAL':'Legacy C V2','STAGE99_E_BALANCED_NH_REPLAY':'Model E','STAGE35:STAGE35_FROZEN_HIERARCHICAL':'Model 35','ABC:STAGE30_C-021-gap14':'Model C-021','D2:D2_ENHANCED_DISCIPLINE':'D2 Enhanced'})[m]||String(m||'').replaceAll('_',' ');
function quote(c){if(!c)return null;const day=c.date||dateKey(c.race_time),book=rhpGlobalBook||'Paddy Power';const q=rows.filter(x=>x.day===day&&x.time===clock(c.race_time)&&courseMatchKey(x.course)===courseMatchKey(c.course)&&horseMatchKey(x.horse)===horseMatchKey(c.horse)&&Number.isFinite(x.current)&&x.current>1&&(book==='all'||x.bookmaker===book));return q.sort((a,b)=>b.current-a.current)[0]||null;}
function filterName(id,v){
 if(id!=='type')return v;
 return v.toLowerCase().replace(/\baw\b/g,'AW').replace(/\bnh\b/g,'NH').replace(/^./,x=>x.toUpperCase());
}
function opts(id,values){
 const e=el('ar-'+id),keys=[...new Set(values)].sort(),set=filters[id];
 for(const v of [...set])if(!keys.includes(v))set.delete(v);
 const sig=JSON.stringify(keys);
 if(e.dataset.sig!==sig){e.dataset.sig=sig;e.innerHTML='<button type="button" data-ar-clear="'+id+'">Clear selection</button>'+keys.map(v=>'<label><input type="checkbox" data-ar-filter="'+id+'" value="'+safe(v)+'"><span>'+safe(filterName(id,v))+'</span></label>').join('');}
 for(const b of e.querySelectorAll('input'))b.checked=set.has(b.value);
 const all={meeting:'All meetings',time:'All times',discipline:'All disciplines',type:'All race types'}[id];
 const label=set.size===0?all:set.size===1?filterName(id,[...set][0]):set.size+' selected';
 el('ar-'+id+'-summary').textContent=label;
 e.closest('details').querySelector('summary').setAttribute('aria-label',id+': '+label);
}
function cardDetail(h,r,finished){const c=h.card,q=h.quote;const fact=(name,value)=>'<div><small>'+safe(name)+'</small><b>'+safe(value??'—')+'</b></div>';const body=rhp249People(c,q,r.date,false)+'<div class="ar-facts">'+fact('Form',rcForm(c)||'—')+fact('Official rating',rcField(c,'ofr','or','official_rating'))+fact('Weight',rcField(c,'weight','lbs'))+fact('Age',rcField(c,'age'))+fact('Draw',rcField(c,'draw'))+fact('Days since last run',rcField(c,'last_run'))+fact('Headgear',rcGearText(c))+fact('Course / distance wins',[rcField(c,'course_wins'),rcField(c,'distance_wins')].map(v=>v??'—').join(' / '))+'</div>'+rcHorseExtra(c)+(q?'<p class="hint">'+safe(q.bookmaker)+' · '+safe(fmt(q.earlier))+' → '+safe(fmt(q.current))+'</p>'+hotSpark(q):'<p class="hint">No current bookmaker quote.</p>')+(finished?'':'<p class="rhp-horse-comment">'+rhpSelectedHorseComment(c,q,r.date)+'</p>')+'<details><summary>Full Racecards information</summary>'+rhpRaceRunnerCard(c,r.date,finished)+'</details>';return body;}
function render(){
 if(mode==='picks')return;
 if(!day||dayKey!==strategyDate('today')){dayKey=strategyDate('today');rhp250DefaultDay();day=strategyDay==='tomorrow'?'tomorrow':'today';chosen='';}
 const target=strategyDate(day);el('ar-book').textContent=rhpGlobalBook||'Paddy Power';panel.querySelectorAll('[data-ar-day]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.arDay===day)));
 const allCards=(rhpLiveCards?.runners||racecardRunners||[]).filter(c=>(c.date||dateKey(c.race_time))===target);
 const byRace=new Map();for(const c of allCards){const k=raceId(c);if(!byRace.has(k))byRace.set(k,[]);byRace.get(k).push(c)}
 const available=(stage38D?.races||[]).filter(r=>r.date===target&&!rhpIsAbandoned(r.course,r.date,r.time||clock(r.race_time))).map(r=>{
  const cards=byRace.get(raceId(r))||allCards.filter(c=>courseMatchKey(c.course)===courseMatchKey(r.course)&&clock(c.race_time)===(r.time||clock(r.race_time)));
  const finished=!!resultForRace(r);const a=assess(r,cards,finished);for(const h of a.runners)h.quote=quote(h.card);return {...r,...a,id:raceId(r),finished,discipline:kind(r),type:type(r),time:r.time||clock(r.race_time)};
 });
 // Include only actual unscored racecard fields with a clear pending label.
 const known=new Set(available.map(r=>r.id));
 for(const [id,cs] of byRace){const c=cs[0];if(known.has(id)||rhpIsAbandoned(c.course,target,clock(c.race_time)))continue;available.push({id,date:target,course:c.course,race_time:c.race_time,time:clock(c.race_time),race_name:c.race_name,category:c.category,race_type:c.race_type,discipline:rcKind(c)==='aw'?'AW':rcKind(c)==='jumps'?'Jumps':'Flat',type:String(c.type||'Unclassified'),runners:[],reason:'Awaiting published model rankings',finished:!!resultForRace(c)})}
 opts('meeting',available.map(r=>r.course));opts('time',available.map(r=>r.time));opts('discipline',available.map(r=>r.discipline));
 const matches=(k,v)=>!filters[k].size||filters[k].has(v);const min=(v,k)=>filters[k]===''||(v!=null&&v>=Number(filters[k]));
 function oddsMatch(r){const o=r.runners[0]?.quote?.current;if(filters.odds==='all')return true;if(!Number.isFinite(o))return false;return filters.odds==='le2'?o<=3:filters.odds==='2to5'?o>3&&o<=6:filters.odds==='5to10'?o>6&&o<=11:filters.odds==='gt10'?o>11:(filters.minOdds===''||o>=Number(filters.minOdds))&&(filters.maxOdds===''||o<=Number(filters.maxOdds))}
 const selected=available.filter(r=>(filters.status==='all'||!r.finished)&&matches('meeting',r.course)&&matches('time',r.time)&&matches('discipline',r.discipline)&&(filters.raceClass==='all'||filters.raceClass===handicapGroup(r))&&min(r.gap,'minGap')&&min(r.relative,'minRelative')&&min(r.runners[0]?100*r.runners[0].p:null,'minWin')&&oddsMatch(r)&&(filters.tip==='all'||(r.nap_nb===filters.tip&&!r.conditional)));
 const chrono=(a,b)=>Date.parse(a.race_time)-Date.parse(b.race_time)||a.course.localeCompare(b.course);
 const n=(x,missing)=>Number.isFinite(x)?x:missing;
 selected.sort((a,b)=>{let d=filters.sort==='time'?0:filters.sort==='odds'?n(a.runners[0]?.quote?.current,Infinity)-n(b.runners[0]?.quote?.current,Infinity):filters.sort==='relative'?n(b.relative,-Infinity)-n(a.relative,-Infinity):filters.sort==='win'?n(b.runners[0]?.p,-Infinity)-n(a.runners[0]?.p,-Infinity):n(b.gap,-Infinity)-n(a.gap,-Infinity);return d||chrono(a,b)});
 const chronological=[...selected].sort(chrono);if(!selected.some(r=>r.id===chosen))chosen=chronological.find(r=>Date.parse(r.race_time)>Date.now())?.id||chronological[0]?.id||'';
 panel.querySelector('.ar-sticky').hidden=mode==='gaps';
 el('ar-sort').closest('label').hidden=mode!=='gaps';
 for(const k of ['minOdds','maxOdds'])el('ar-'+k).closest('label').hidden=filters.odds!=='custom';
 const strip=el('ar-times'),left=strip.scrollLeft;strip.innerHTML=chronological.map(r=>'<button type="button" class="ar-chip ar-time" data-ar-race="'+safe(r.id)+'" aria-pressed="'+(r.id===chosen)+'"><b>'+safe(r.time)+'</b><small>'+safe(r.course.replace(' (AW)',''))+'</small></button>').join('');strip.scrollLeft=left;
 const displayed=mode==='gaps'?selected.filter(r=>r.runners.length>=2):chronological.filter(r=>r.id===chosen);
 const index=chronological.findIndex(r=>r.id===chosen);
 el('ar-count').textContent=mode==='gaps'?displayed.length+' Rank 1 horses · '+target+' · Decimal odds':(index>=0?'Race '+(index+1)+' of '+chronological.length: '0 races')+' · '+target+' · Decimal odds';
 const metric=(label,value,extra='',color='')=>'<div class="'+extra+'"><small>'+label+'</small><strong class="'+color+'">'+value+'</strong></div>';
 function metrics(r){
  const b=r.december_backtest||r.backtest||{},sr=b.sr_pct??r.historical_strike_rate_pct,roi=b.roi_pct??r.historical_roi_pct,nr=b.n??r.historical_races;
  return '<div class="ar-metrics">'+metric('Model SR',pct(sr))+metric('Model ROI',signed(roi),'',roi<0?'ar-negative':roi>0?'ar-leading':'')+metric('Races',numText(nr))+metric('Absolute gap',Number.isFinite(r.gap)?r.gap.toFixed(2)+' pp':'—')+metric('Relative advantage',pct(r.relative),'ar-relative')+'</div>';
 }
 function horseRow(h,r,range){const key=r.id+'|'+h.horse_id,q=h.quote,win=winDisplay(h.p,range),tip=!r.conditional&&h.rank===1?r.nap_nb:null;return '<details class="ar-horse" data-ar-horse="'+safe(key)+'" '+(opened.has(key)?'open':'')+'><summary><div class="ar-columns"><span class="ar-rank">'+h.rank+'</span><b class="ar-horse-name">'+safe(h.horse)+(tip?' · '+safe(tip):'')+'</b><span class="ar-number">'+win.badge+'</span><span class="ar-number ar-odds">'+(q?q.current.toFixed(2):'—')+'</span><span class="ar-chevron" aria-hidden="true">⌄</span></div>'+win.bar+movement(q)+'</summary><div class="ar-details" data-ar-detail="'+safe(key)+'"></div></details>';}
 function basis(r){return r.conditional?'Conditional on confirmed withdrawals; promoted, not rescored.':r.probability_method==='ORIGINAL_NATIVE_FULL_FIELD'?'Native model probabilities.':'Estimated probabilities; lower ranks may use rank-based allocation.';}
 el('ar-races').innerHTML=displayed.map(r=>{
  const range=r.runners.length?winRange(r.runners):null;
  const heading='<div class="ar-heading"><h2>'+(mode==='gaps'?'<button type="button" class="ar-gap-link" data-ar-open-race="'+safe(r.id)+'">'+safe(r.time)+' '+safe(r.course)+' ›</button>':safe(r.time)+' '+safe(r.course))+'</h2><small title="'+safe(r.source_model||'')+'">'+safe(modelName(r.source_model))+'</small></div>';
  if(mode==='gaps'){
   const h=r.runners[0],q=h.quote,win=winDisplay(h.p,range),key=r.id+'|'+h.horse_id;
   const tip=!r.conditional?r.nap_nb:null;
   return '<section class="ar-race" data-ar-card="'+safe(r.id)+'">'+heading+'<p class="ar-subtitle">'+safe(r.type)+'</p><div class="ar-leader-title"><b>'+safe(h.horse)+(tip?' · '+safe(tip):'')+'</b><div class="ar-number"><small>Win %</small>'+win.badge+'</div><div class="ar-number"><small>Odds</small><span class="ar-odds">'+(q?q.current.toFixed(2):'—')+'</span></div></div>'+win.bar+movement(q,true)+metrics(r)+'<p class="ar-basis">'+safe(basis(r))+'</p><details class="ar-gap-detail" data-ar-horse="'+safe(key)+'" '+(opened.has(key)?'open':'')+'><summary>Horse details</summary><div class="ar-details" data-ar-detail="'+safe(key)+'"></div></details></section>';
  }
  const header=heading+'<p class="ar-subtitle">'+safe(r.type)+' · '+r.runners.length+' ranked runners</p>'+metrics(r);
  const nav='<div class="ar-nav"><button type="button" class="ar-chip" data-ar-prev '+(index<=0?'disabled':'')+'>‹ Previous race</button><button type="button" class="ar-chip" data-ar-next '+(index>=chronological.length-1?'disabled':'')+'>Next race ›</button></div>';
  if(!r.runners.length)return '<section class="ar-race" data-ar-card="'+safe(r.id)+'">'+header+'<p class="hint">'+safe(r.reason||'Awaiting assessment')+'</p>'+nav+'</section>';
  return '<section class="ar-race" data-ar-card="'+safe(r.id)+'">'+header+'<div class="ar-columns ar-columnhead"><span>#</span><span>Horse</span><span class="ar-number">Win %</span><span class="ar-number">Odds</span><span></span></div>'+r.runners.map(h=>horseRow(h,r,range)).join('')+'<p class="ar-basis">'+safe(basis(r))+'</p>'+nav+'</section>';
 }).join('')||'<div class="empty">No races match these filters, or no racecards have been published for this date.</div>';
 const detailMap=new Map();for(const r of displayed)for(const h of (mode==='gaps'?r.runners.slice(0,1):r.runners))detailMap.set(r.id+'|'+h.horse_id,[h,r]);
 panel.querySelectorAll('[data-ar-horse]').forEach(d=>{const key=d.dataset.arHorse,body=d.querySelector('[data-ar-detail]');const fill=()=>{if(!body.childNodes.length){const pair=detailMap.get(key);if(pair)body.innerHTML=cardDetail(pair[0],pair[1],pair[1].finished)}};if(d.open)fill();d.addEventListener('toggle',()=>{if(d.open){opened.add(key);fill()}else opened.delete(key)})});
}
function switchMode(next){if(!['picks','all','gaps'].includes(next))return;mode=next;original.hidden=next!=='picks';panel.hidden=next==='picks';panel.setAttribute('aria-labelledby','rhp-ar-tab-'+next);for(const k of ['picks','all','gaps'])el('rhp-ar-tab-'+k).setAttribute('aria-selected',String(next===k));try{sessionStorage.setItem('rhp-hot-pots-subtab',next)}catch(_){}if(next!=='picks')render();else previousRender();}
const previousRender=renderStrategySelections;
renderStrategySelections=function(){if(mode!=='picks'){render();return}return previousRender.apply(this,arguments)};
renderPower=renderStrategySelections;
tabs.addEventListener('click',e=>{const b=e.target.closest('button');if(b)switchMode(b.id.replace('rhp-ar-tab-',''))});
panel.addEventListener('click',e=>{const clear=e.target.closest('[data-ar-clear]');if(clear){filters[clear.dataset.arClear].clear();render();return}const picker=e.target.closest('.ar-picker>summary');if(picker){for(const p of panel.querySelectorAll('.ar-picker'))if(p!==picker.parentElement)p.open=false;}const d=e.target.closest('[data-ar-day]');if(d){day=d.dataset.arDay;chosen='';opened.clear();for(const k of ['meeting','time'])filters[k].clear();panel.querySelectorAll('.ar-checks').forEach(x=>{delete x.dataset.sig});render();return}const b=e.target.closest('[data-ar-race]');if(b){chosen=b.dataset.arRace;render();return}const link=e.target.closest('[data-ar-open-race]');if(link){chosen=link.dataset.arOpenRace;switchMode('all');panel.scrollIntoView({block:'start',behavior:'auto'});return}const step=e.target.closest('[data-ar-prev],[data-ar-next]');if(step){const times=[...panel.querySelectorAll('[data-ar-race]')];const i=times.findIndex(x=>x.dataset.arRace===chosen)+(step.hasAttribute('data-ar-prev')?-1:1);if(times[i]){chosen=times[i].dataset.arRace;render();const activeTime=[...panel.querySelectorAll('[data-ar-race]')].find(x=>x.dataset.arRace===chosen);activeTime?.scrollIntoView({block:'nearest',inline:'nearest'});panel.querySelector('[data-ar-card]')?.scrollIntoView({block:'start',behavior:'auto'})}return}if(e.target.closest('#ar-reset')){for(const k of ['meeting','time','discipline'])filters[k].clear();Object.assign(filters,{raceClass:'all',sort:'gap',minGap:'',minRelative:'',minWin:'',odds:'all',minOdds:'',maxOdds:'',tip:'all',status:'upcoming'});panel.querySelectorAll('.ar-checks').forEach(x=>{delete x.dataset.sig});panel.querySelectorAll('.ar-picker').forEach(x=>{x.open=false});for(const k of ['raceClass','sort','minGap','minRelative','minWin','odds','minOdds','maxOdds','tip','status'])el('ar-'+k).value=filters[k];render()}});
panel.addEventListener('change',e=>{const t=e.target,k=t.dataset.arFilter;if(k){if(t.checked)filters[k].add(t.value);else filters[k].delete(t.value)}else if(t.id.startsWith('ar-')&&Object.hasOwn(filters,t.id.slice(3)))filters[t.id.slice(3)]=t.value;else return;render()});
original.hidden=mode!=='picks';panel.hidden=mode==='picks';panel.setAttribute('aria-labelledby','rhp-ar-tab-'+mode);for(const k of ['picks','all','gaps'])el('rhp-ar-tab-'+k).setAttribute('aria-selected',String(mode===k));if(mode!=='picks'&&activeTab==='power')render();
})();