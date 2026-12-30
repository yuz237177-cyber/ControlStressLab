"use strict";
const el=id=>document.getElementById(id), put=(id,text)=>el(id).innerHTML=text;
const f=(n,k=6)=>Number(n).toFixed(k), pct=n=>f(n*100)+'%', link=(file,label)=>'<a href="'+file+'">'+label+'</a>';
const table=(id,heads,rows)=>put(id,'<div class="scroll"><table><thead><tr>'+heads.map(h=>'<th>'+h+'</th>').join('')+
  '</tr></thead><tbody>'+rows.map(row=>'<tr>'+row.map(v=>'<td>'+v+'</td>').join('')+'</tr>').join('')+'</tbody></table></div>');
const {receipt:r,groups:g,labels:ls}=db, win=ls[2], score=r.groups.all[win];
const badges=(s,fn)=>ls.map(key=>fn(s.stats[key])).join(' / ');
const metric=(p,l)=>'<span class="'+(p[l+'_pass']?'':'bad')+'">'+link(p[l+'_trace'],f(p[l+'_pct'])+(p.reused_C22&&l===win?'*':''))+'</span>';
const panels=(id,groups)=>table(id,['组别','条数','通过数 · '+ls.join(' / '),'平均 NRMSE (%)','最坏 NRMSE (%)','改善 / 持平 / 退步'],
 Object.entries(groups).map(([name,s])=>[name,s.cases,badges(s,v=>v.passed),badges(s,v=>f(v.mean,4)),badges(s,v=>f(v.worst,4)),[s.better,s.same,s.worse].join(' / ')]));
put('title',win+' 冻结验收通过 '+score.passes+' / '+score.cases+' 条短时输入');
put('intro','<strong>'+(r.finite_study_passed?'本批有限工况全部达标':'仍有工况未达标')+'</strong>　最坏 NRMSE '+pct(score.worst_nrmse)+'　长时恢复 '+r.long_recovery_passes+' / 12');
panels('cohorts',g.cohorts);
table('gates',['控制器','通过数','最坏编号','最坏 NRMSE','最大动作 /s','截断','触界','最大求解残差'],ls.map(l=>{
  const s=r.groups.all[l];return [l,s.passes+'/292','#'+g.fresh['全部'].stats[l].index,pct(s.worst_nrmse),f(s.worst_variation),pct(s.max_clip),pct(s.max_occupancy),s.max_residual.toExponential(3)];
}));
put('newsummary',win+' 与 C22 对比，'+r.improved+' 条下降，'+(292-r.regressed-r.improved)+' 条持平，'+r.regressed+' 条上升。'+
  win+' 单独运行 '+r.independent_reruns+' 条，另 '+r.identity_reuse+' 条逐条检查分支恒等性后复用 C22 轨迹。');
const missed=db.fresh.filter(p=>ls.some(l=>!p[l+'_pass']));
function cases(id,list){
 table(id,['来源','质量 kg','延迟 s','扰动 N','加载 s','脉宽 s','种子',...ls.map(l=>l+' (%)'),'差值','配置'],list.map(p=>[
 p.origin,f(p.mass_kg,3),f(p.delay_s,2),f(p.force,3),p.force?f(p.start_s,2):'—',p.force?f(p.width_s,2):'—',p.seed,
 ...ls.map(l=>metric(p,l)),f(p.delta_pp),link(p.C22_trace.replace('trace.csv','config.json'),'JSON')]));
}
if(missed.length) cases('newfails',missed);
else put('newfails','三个控制器在这批短时输入上均通过。');
panels('groups',g.fresh);
put('plots',db.plots.map((p,i)=>'<details '+(i===0?'open':'')+'><summary>第六组 #'+Number(p.slice(-7,-4))+(i===0?' · 冻结候选最坏值':'')+'</summary>'+link(p.replace('.png','.svg'),'<img alt="工况轨迹" src="'+p+'">')+'</details>').join(''));
const rec=r.long_constraints;
put('recovery','末 10 秒最坏绝对偏差 <strong>'+f(r.worst_tail_error*1000,5)+' mm</strong>，最大动作 '+f(rec.worst_variation)+'/s，截断 '+pct(rec.max_clip)+'，触界 '+pct(rec.max_occupancy)+'，最大求解残差 '+rec.max_residual.toExponential(3)+'。'+link('long/results.json','长时原始指标'));
table('segments',['编号','方案','NRMSE','加载前','加载期间','撤载后','总积分'],db.segments.map(a=>['#'+a.old_index,'C'+a.candidate,pct(a.nrmse),f(+a.startup + +a.before_load,2),f(+a.before_first_signal + +a.remaining_load,2),f(a.after_release,2),f(a.total,2)]));
panels('devtable',g.development);
table('ablation',['方案','诊断通过','最坏 NRMSE','最大动作 /s'],db.diagnostic.map(s=>['C'+s.candidate_id,s.passes+'/12',pct(s.worst_nrmse),f(s.worst_variation)]));
table('fails',['阶段','方案','阶段内编号','NRMSE','动作 /s','原始记录'],db.failures.map(p=>[p.stage,'C'+p.candidate,'#'+p.local_index,pct(p.nrmse),f(p.variation),link(p.trace,'轨迹')+' · '+link(p.trace.replace('trace.csv','observer.csv'),'观测器')]));
table('proof',['阶段','实跑条数','采样步','因果对','后验复算点','优化复算点','抽样最大 KKT 残差','辅助上界 > 1e−7'],Object.entries(db.audits).map(([stage,a])=>[link(stage+'/independent-raw-audit.json',stage),a.records,a.schedule_steps,a.causal_prefix_pairs,a.extra_posterior_checks+a.sampled_posterior_state_checks,a.sampled_epigraph_QPs,a.max_sampled_epigraph_KKT.toExponential(3),a.gaps_above_1e_minus_7]));
put('fingerprint','冻结记录 SHA-256　<code>'+r.frozen_selection_sha256+'</code>');
function filter(){
 const group=el('filter').value,q=el('query').value.trim().replace(/^#/,'');
 const list=db[el('set').value].filter(p=>(!q||p.origin.endsWith('#'+q)||(!el('query').value.trim().startsWith('#')&&String(p.seed).includes(q)))&&
  ({'全部':true,'任一失败':ls.some(l=>!p[l+'_pass']),'退步':p.delta_pp>0,'改善':p.delta_pp<0,'无载':p.force===0,'正向':p.force>0,'负向':p.force<0})[group]);
 put('count',list.length+' 条');cases('details',list.sort((a,b)=>b[win+'_pct']-a[win+'_pct']));
}
for (const key of ['set','filter','query']) el(key).oninput=filter;
filter();
const colors=['#6c7b86','#c25432','#08796b'];
const pick=el('pick'), slider=el('sample');
for(const name of Object.keys(db.replays)) pick.add(new Option(name,name));
function draw(){
 const {row:p,series}=db.replays[pick.value],k=Number(slider.value);
 const start=p.force?Math.max(25,Math.round(p.start_s*50)-60):25;
 const end=p.force?Math.min(599,Math.round((p.start_s+p.width_s)*50)+75):599;
 const left=Math.min(k,start),right=Math.max(k,end);
 const limit=10*Math.ceil(Math.max(15,...series.flatMap(a=>a.error_mm.slice(left,right+1).map(Math.abs)))/10);
 const x=j=>62+(j-left)*873/(right-left),y=v=>140-112*v/limit;
 let svg='<g font-size="14" fill="#526879"><text x="6" y="15">偏差 / mm</text>';
 if(p.force) svg+='<rect x="'+x(p.start_s*50)+'" y="23" width="'+(x(50*p.width_s)-x(0))+'" height="233" fill="#fbf0de"/>';
 for(let v of [-limit,0,limit])svg+='<path d="M62 '+y(v)+'H935" stroke="#cbd5db"/><text text-anchor="end" x="53" y="'+(y(v)+5)+'">'+v+'</text>';
 for(let i=0;i<=6;i++){const j=left+i*(right-left)/6;svg+='<text x="'+x(j)+'" y="280" text-anchor="middle">'+f(j/50,2)+' s</text>'}
 series.forEach((a,i)=>{
  const pts=a.error_mm.slice(left,right+1).map((e,j)=>[x(left+j),y(e)].join(',')).join(' ');
  svg+='<polyline points="'+pts+'" fill="none" stroke="'+colors[i]+'" stroke-width="2.3"/>';
 });
 svg+='<path d="M'+x(k)+' 20V257" stroke="#123645" stroke-width="1.5"/>';
 series.forEach((a,i)=>{svg+='<circle cx="'+x(k)+'" cy="'+y(a.error_mm[k])+'" r="4" fill="'+colors[i]+'"/>'});
 put('chart',svg+'</g>');
 put('clock',f(k/50,2)+' s　实际扰动 '+f(series[0].actual_load_N[k],2)+' N');
 put('condition',f(p.mass_kg,3)+' kg　延迟 '+p.delay_s+' s　噪声种子 '+p.seed+(p.force?'　加载 '+p.start_s+' s　脉宽 '+p.width_s+' s':'　无负载'));
 table('values',['控制器','NRMSE (%)','偏差','测量 mm','估计负载','实控力','内部偏移','记录'],series.map((a,i)=>[
 '<b style="color:'+colors[i]+'">'+ls[i]+'</b>',metric(p,ls[i]),f(a.error_mm[k],3),f(a.measurement_m[k]*1000,3),f(a.estimated_force_N[k],4),f(a.applied_N[k],4),f(a.offset_mm[k],2),link(p[ls[i]+'_trace'].replace('trace.csv','observer.csv'),'观测器')]));
}
pick.onchange=()=>{const p=db.replays[pick.value].row;slider.value=p.force?Math.round(50*p.start_s)+10:360;draw()};
slider.oninput=draw;
el('prev').onclick=()=>{slider.stepDown();draw()};
el('next').onclick=()=>{slider.stepUp();draw()};
pick.onchange();
