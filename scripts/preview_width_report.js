'use strict';
const el=id=>document.getElementById(id),pct=(v,n=4)=>(100*v).toFixed(n)+'%',fix=(v,n=3)=>Number(v).toFixed(n);
const table=(id,head,rows)=>{
 const row=(values,tag)=>'<tr>'+values.map(v=>'<'+tag+'>'+v+'</'+tag+'>').join('')+'</tr>';
 el(id).innerHTML='<thead>'+row(head,'th')+'</thead><tbody>'+rows.map(r=>row(r,'td')).join('')+'</tbody>';
};
const link=(url,text)=>'<a href="'+url+'">'+text+'</a>';
const score=x=>'<span class="'+(x>.05?'bad':'')+'">'+pct(x)+'</span>';
const r=DATA.receipt,g=DATA.groups.fresh,results=g.all;
el('cards').innerHTML=[['冻结后短时通过',r.groups.all.C34.passes+' / 324','逐条 5% 目标未达成','bad'],
 ['最坏 NRMSE',pct(results.C34.worst),'#275 · 7.20 s 加载','bad'],
 ['开发回归通过','1,716 / 1,716','历史输入 · 含旧反例',''],
 ['120 秒恢复通过',r.long_recovery_passes+' / 12','末段最坏 '+fix(r.worst_tail_error*1000,5)+' mm','good']]
 .map(a=>'<div><small>'+a[0]+'</small><b class="'+a[3]+'">'+a[1]+'</b><small>'+a[2]+'</small></div>').join('');
const groupTable=(id,mapping)=>table(id,['工况','C29 通过','C34 通过','C29 均值','C34 均值','C29 最坏','C34 最坏','改善 / 持平 / 退步'],
 Object.entries(mapping).map(([key,label])=>{const q=g[key],a=q.C29,b=q.C34;return [label,a.passes+'/'+q.cases,b.passes+'/'+q.cases,
 pct(a.mean),pct(b.mean),score(a.worst),score(b.worst),[q.improved,q.unchanged,q.regressed].join(' / ')]}));
groupTable('blocks',{ordinary:'常规',retest:'边界换噪声',nearby:'移动加载起点',original:'前 292 条合计',stress:'追加压力检查',all:'全部短时'});
groupTable('parts',{positive:'正向',no_load:'无载',heavy:'1.8 kg',negative_short:'负向短脉冲',negative_longer:'负向较长脉冲',
 early:'6 s 前加载',late:'6 s 起加载',triggered:'窗口生效','stress_width_0.6':'压力组 0.60 s','stress_width_0.62':'压力组 0.62 s',
 'stress_width_0.7':'压力组 0.70 s','stress_width_2.4':'压力组 2.40 s'});
el('diff').textContent='C34 修复 #293 和 #294，没有新增超标。改善 '+r.improved+' 条，持平 '+results.unchanged+' 条，退步 '+r.regressed+
 ' 条。退步最多的是 #'+results.max_rise_index+'，增加 '+fix(results.max_rise_pp,5)+' 个百分点。';
table('deadlines',['编号','质量','脉宽','实际 NRMSE','前一拍下界','下界首次超标时刻','此拍下界','归档'],
 DATA.bounds.filter(v=>v.first_excluded_s).map(v=>['#'+v.index,v.mass+' kg',fix(v.release_s-v.onset_s,2)+' s',score(+v.nrmse),
 pct(v.previous_bound,6),'<b>'+fix(v.first_excluded_s,2)+' s</b>',pct(v.first_excluded_bound,6),link(DATA.fresh[+v.index].C34_trace,'轨迹')]));
el('gallery').innerHTML=DATA.charts.slice(1).map(c=>'<figure><figcaption><b>'+c.title+'</b>'+link(c.png,'PNG')+link(c.svg,'SVG')+
 '</figcaption>'+link(c.png,'<img alt="'+c.title+'" src="'+c.png+'">')+'</figure>').join('');
const a=DATA.audits,b=r.groups.all.C34;
el('checks').textContent='Python 3.9.13 在独立环境复算了 '+a.records+' 次实跑，共 '+a.schedule_steps+
 ' 个决策拍。逐拍核对物理轨迹、决策计数和先验，抽查 '+a.sampled_epigraph_QPs+' 次控制优化和 '+
 (a.sampled_posterior_state_checks+a.extra_posterior_checks)+' 次后验估计。最大物理差异为 '+a.max_physical_error.toExponential(2)+'。';
el('gates').textContent='C34 短时最大动作变化率 '+fix(b.worst_variation,6)+'/s，最大截断率 '+pct(b.max_clip,2)+
 '，最大触界比例 '+pct(b.max_occupancy,2)+'，求解失败 '+b.unsuccessful_steps+' 拍，最大残差 '+b.max_residual.toExponential(3)+'。';
const colors=['#5c6b82','#007b71','#bd4e28','#9769ac'];
const sample=el('sample');
let item;
for(const v of DATA.replays)el('pick').add(new Option(v.name,v.name));
function choose(){
 item=DATA.replays[el('pick').selectedIndex];
 sample.min=item.lo;sample.max=item.hi;sample.value=item.initial;
 el('caseMeta').textContent=item.mass+' kg　'+item.force+' N　延迟 '+fix(item.delay,2)+' s　加载 '+fix(item.start,2)+' s　撤载 '+fix(item.start+item.width,2)+' s　噪声 '+item.seed;
 el('same').textContent=(item.reused?'对照与 C34 不发生分支变化，两线重叠。链接指向核验通过的原始记录。':'虚线为 C29，绿色为 C34。')+
 ' 灰色底纹标出实际受载时段。真实负载仅在离线分析中使用。';
 render();
}
function render(){
 const k=+sample.value,j=k-item.lo,signal=el('signal').value;
 const values=item.lines.flatMap(d=>d[signal]);
 const span=Math.max(.1,Math.max(...values)-Math.min(...values));
 const low=Math.min(...values)-span*.12,high=Math.max(...values)+span*.12;
 const x=i=>68+886*(i-item.lo)/(item.hi-item.lo),y=v=>18+218*(high-v)/(high-low);
 let svg='<svg viewBox="0 0 980 278" role="img" aria-label="逐拍曲线"><rect x="'+x(item.start*50)+'" y="18" width="'+(x((item.start+item.width)*50)-x(item.start*50))+'" height="218" fill="#edf1f5"/>';
 for(let i=0;i<5;i++){
  const v=low+i*(high-low)/4;
  svg+='<path d="M68 '+y(v)+' H954" stroke="#d6e2ea"/><text x="60" y="'+(y(v)+5)+'" text-anchor="end" font-size="14" fill="#4c6171">'+fix(v,1)+'</text>';
 }
 for(let i=0;i<=8;i++){const pos=item.lo+i*(item.hi-item.lo)/8;
  svg+='<text text-anchor="middle" x="'+x(pos)+'" y="262" font-size="14" fill="#4c6171">'+fix(pos*.02,2)+'</text>';}
 item.lines.forEach((d,i)=>{
  const pts=d[signal].map((v,t)=>x(t+item.lo)+','+y(v)).join(' ');
  svg+='<polyline fill="none" stroke="'+colors[i]+'" stroke-width="2.8" stroke-dasharray="'+(i?'none':'7 5')+'" points="'+pts+'"/>';
 });
 svg+='<path d="M'+x(k)+' 16 V237" stroke="#142e46" stroke-width="1.5"/>';
 item.lines.forEach((d,i)=>svg+='<circle cx="'+x(k)+'" cy="'+y(d[signal][j])+'" r="4.8" stroke="white" stroke-width="1.5" fill="'+colors[i]+'"/>');
 el('plot').innerHTML=svg+'</svg>';
 el('time').value=fix(k*.02,2)+' s';
 el('prev').disabled=k<=item.lo;el('next').disabled=k>=item.hi;
 table('values',['控制器','整窗 NRMSE','偏差 / mm','测量 / m','残差 / mm','估计扰动 / N','真实扰动 / N','执行力 / N','α','原始数据'],
  item.lines.map((d,i)=>['<b style="color:'+colors[i]+'">'+d.label+'</b>',score(d.nrmse),fix(d.error_mm[j],2),fix(d.measurement_m[j],5),fix(d.signed_residual_mm[j],2),
  fix(d.estimated_force_N[j]),fix(d.actual_load_N[j]),fix(d.applied_N[j]),d.alpha[j],link(d.trace,'轨迹')+' · '+link(d.trace.replace('trace.csv','observer.csv'),'观测器')]));
}
el('plot').onclick=event=>{
 const bounds=el('plot').querySelector('svg').getBoundingClientRect();
 sample.value=Math.round(item.lo+((event.clientX-bounds.left)*980/bounds.width-68)/886*(item.hi-item.lo));render();
};
sample.oninput=render;el('pick').onchange=choose;el('signal').onchange=render;
el('prev').onclick=()=>{sample.stepDown();render()};el('next').onclick=()=>{sample.stepUp();render()};choose();
function list(){
 const q=el('query').value.trim(),idx=el('filter').selectedIndex;
 const rows=DATA[el('set').value].filter(t=>[true,!t.C34_passed,t.C34_passed&&!t.C29_passed,t.delta_pp<0,t.delta_pp>0,t.delta_pp===0,
 t.force===0,t.mass===1.8,t.anchor!==null][idx]&&(!q||(q.startsWith('#')?('#'+t.index===q):String(t.seed).includes(q)||t.input_sha256.includes(q))));
 el('count').textContent=rows.length+' 条';
 table('details',['编号','质量 / kg','延迟 / s','负载 / N','起点 / s','脉宽 / s','种子','C29','C34','差 / 百分点','C34 动作 /s','轨迹与配置'],
 rows.map(t=>['#'+t.index,fix(t.mass),fix(t.delay,2),fix(t.force),fix(t.start,2),fix(t.width,2),t.seed,score(t.C29_nrmse),score(t.C34_nrmse),
 '<span class="'+(t.delta_pp>0?'bad':t.delta_pp<0?'good':'')+'">'+(t.delta_pp>0?'+':'')+fix(t.delta_pp,6)+'</span>',fix(t.C34_variation,4),
 link(t.C29_trace,'C29')+' · '+link(t.C34_trace,t.reused?'C34*':'C34')+' · '+link(t.C34_trace.replace('trace.csv','config.json'),'配置')]));
}
el('set').onchange=list;el('filter').onchange=list;el('query').oninput=list;list();
