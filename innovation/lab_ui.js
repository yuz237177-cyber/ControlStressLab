/* The experiment interface is self-contained. Only the display and scoring layer sees the paired run. */
"use strict";
const D=JSON.parse(document.getElementById('data').textContent);
const R=ReplayCore,$=id=>document.getElementById(id);
const names={PI:'PI',PID_aw:'预测补偿 PID',TwoDOF_PID:'双自由度 PID',LADRC:'LADRC',C34:'C34'};
const modes={tape:'直接用旧测量驱动新控制器，测量曲线仍为原日志。',oneway:'仅根据动作差修正一次输出，新测量没有送回控制器。',nominal:'固定质量为 1.15 kg，每拍用候选动作更新下一次测量。',fit:'起步日志估计质量，每拍更新反馈。阴影表示质量探针的变化范围。',custom:'拖动质量滑块，检查模型失配是否放大反馈误差。手动结果不参与复验排名。'};
const levels={match:'负载不变',shift02:'幅值改变 0.02 N',shift10:'幅值改变 0.10 N',shift50:'幅值改变 0.50 N'};
const state={group:'fresh',i:221,route:'PID_aw__PI',mode:'fit',truth:true,custom:null,view:'trajectory',page:0};
const fmt=(v,n=3)=>v.toFixed(n),routeName=t=>t.split('__').map(k=>names[k]).join(' → ');
const options=(id,values)=>$(id).replaceChildren(...values.map(([key,s])=>new Option(s,key)));
const rate=(v,s)=>fmt(v)+' <em>'+s+'</em>';
function notifyError(e){
  $('warning').textContent=String(e.message||e);$('warning').hidden=false;
}
function saveCSV(name,text){
  const a=document.createElement('a');a.download=name;
  a.href=URL.createObjectURL(new Blob(['\ufeff',text],{type:'text/csv;charset=utf-8'}));
  a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000)
}
function decoded(str){
  const bin=atob(str),bytes=Uint8Array.from(bin,c=>c.charCodeAt(0)),v=new DataView(bytes.buffer);
  const get=i=>v.getFloat64(8*i,true);
  return Array.from({length:R.N},(_,k)=>[R.time(k),k<25?0:.5,get(k),get(R.N+k)]);
}
function nav(tab){
  for(const pane of ['replay','budget','repeat','method'])$(pane).hidden=tab!==pane;
  if(tab==='repeat')repeatView();
  for(const b of document.querySelectorAll('[data-tab]'))b.classList.toggle('active',b.dataset.tab===tab);
  if(tab==='budget')budget();
  if(tab==='replay')draw();
  window.scrollTo(0,0)
}
function setScene(group,i,route){
  state.group=group;state.i=Number(i);state.route=route;state.mode='fit';state.truth=true;state.view='trajectory';
  $('view').value='trajectory';$('warning').hidden=true;
  const own=group==='upload';
  $('dataset').value=group;
  $('caseLabel').hidden=own;$('routeLabel').hidden=own;$('toLabel').hidden=!own;
  if(!own){
    const keys=Object.keys(D[group]);
    options('case',keys.map(k=>[k,'#'+String(k).padStart(3,'0')]));
    $('case').value=String(i);
    const routes=group==='fresh'?D.routes:D.extra;
    $('routeCaption').textContent=group==='compatibility'?'复验条件 · 实验标签':'源控制器 → 候选控制器';
    options('route',group==='compatibility'?Object.entries(levels):routes.map(v=>[v,routeName(v)]));
    $('route').value=route;
    $('delay').value=D.delay[group][String(i)];
  }
  $('uploadPair').hidden=!own;
  if(own)$('delay').value=state.customDelay;
  $('delay').disabled=false;
  $('sourceNote').textContent=own?'自带日志 · 仅本地处理，未提供复验。':
    (group==='fresh'?'新工况 · ':'开发样本 · ')+Object.keys(D[group]).length+' 条可回放。改变原延迟会进入探索模式。';
  if(group==='compatibility')$('sourceNote').textContent='核查实验 · 8 个示例。源与复验噪声独立，四组复验共用同一份新噪声。';
  compute()
}
function compute(){
  const own=state.group==='upload',d=+$('delay').value,audit=state.group==='compatibility';
  const [src,dst]=own?['CSV',$('to').value]:audit?['PID_aw','PI']:state.route.split('__');
  const source=own?state.custom:decoded(D[state.group][state.i][src]);
  // No matched run enters compute(). The alternate trajectory is read only below.
  const test=R.compute(source,d,dst,D.presets);
  const recorded=own?(state.pairTarget===dst&&d===state.pairDelay?state.pair:null):
    (d===D.delay[state.group][state.i]?decoded(D[state.group][state.i][audit?state.route:dst]):null);
  state.verdict=recorded?R.compatibility(source,recorded,d):null;
  const paired=!!recorded;
  const actual=recorded?{y:recorded.map(v=>v[2]),u:recorded.map(v=>v[3])}:null;
  Object.assign(state,{src,dst,source,test,actual,d,paired});
  $('manual').value=Math.round(test.f.mass*1000);
  $('truthToggle').disabled=!paired;
  $('warning').hidden=true;
  $('mass').innerHTML=rate(test.f.mass,'kg');
  $('range').textContent='探针 '+fmt(test.f.lo)+' – '+fmt(test.f.hi);
  $('sensitivity').innerHTML=rate(test.score,'mm');
  const rank=state.group==='fresh'&&paired?D.table[state.route][state.i][3]:null;
  $('rank').textContent=rank?'复验顺位 '+rank+' / 240':'仅显示模型敏感度';
  $('routeTitle').textContent=own?'导入日志 → '+names[dst]:(audit?'核查 ':'')+'#'+state.i+'　'+routeName(src+'__'+dst);
  if(own){
    state.customDelay=d;
    $('sourceNote').textContent=paired?'本地配对 · 请确认对象和负载一致。噪声差异会进入模型项。':'自带日志 · 本地计算，当前没有配对复验。';
  }
  if(!paired)state.view='trajectory';
  update()
}
function split(pred){
  // Feed the verified action path into the same model. Interpret only after verification.
  const src=state.source,t=state.actual,d=state.d;
  const m=state.mode==='custom'?Number($('manual').value)/1000:state.mode==='nominal'?1.15:state.test.f.mass;
  // The projected measurement uses the verified action sequence, never the true mass.
  const h=R.project(src,d,m,t.u);
  const direct=h.map((v,k)=>v-t.y[k]),feedback=pred.y.map((v,k)=>v-h[k]);
  return {direct,feedback}
}
function update(){
  const show=state.paired&&state.truth;
  if(!show||!['fit','custom','nominal'].includes(state.mode)&&state.view==='split')state.view='trajectory';
  for(const o of $('view').options)o.disabled=(o.value!=='trajectory'&&!show)||(o.value==='split'&&!['fit','custom','nominal'].includes(state.mode));
  $('view').value=state.view;
  $('truthToggle').textContent=state.paired?(show?'隐藏复验':'揭晓复验'):'无配对复验';
  $('truthKey').hidden=!show;
  $('manualRow').hidden=state.mode!=='custom';
  $('manualValue').textContent=fmt(Number($('manual').value)/1000)+' kg';
  document.querySelectorAll('[data-mode]').forEach(b=>b.classList.toggle('active',b.dataset.mode===state.mode));
  $('methodInfo').textContent=modes[state.mode];
  const test=state.test;
  state.pred=state.mode==='custom'?R.run(state.source,state.d,+$('manual').value/1000,state.dst,D.presets):test.modes[state.mode];
  const p=state.pred,t=state.actual;
  $('rms').innerHTML=show?rate(1000*R.rms(p.y,t.y),'mm'):'—';
  $('act').innerHTML=show?rate(R.rms(p.u,t.u),'N'):'—';
  $('clip').textContent='预测截断 '+p.req.slice(R.FIRST).filter((x,j)=>Math.abs(x-p.u[j+R.FIRST])>1e-10).length+' / 540 拍';
  $('breakdown').textContent='';
  $('compatNote').hidden=!show;
  if(show){
    const v=state.verdict;
    $('compatStatus').textContent=v.conflict?'发现矛盾':'未排除同一工况';
    $('compatStatus').className=v.conflict?'bad':'good';
    $('compatDetails').textContent=v.conflict?'没有质量区段能解释两条日志。请复核对象、负载、噪声与延迟。':
      '仍有 '+v.count+' / 520 个质量区段可能吻合。仅凭这两条日志无法证明工况一致。';
    $('compatLabel').textContent=state.group==='compatibility'?'复验标签为“'+levels[state.route]+'”。'+
      (state.route==='match'?(v.conflict?'这是一条误报。':'本条未误报。'):(v.conflict?'本次检测到了变化。':'这是一条漏检。')):
      '基于两份测量与实控力进行 78 个时间块的检查。判断与所选预测模式无关。';
  }
  if(show&&['fit','nominal','custom'].includes(state.mode)){
    state.decomp=split(p);
    const zeros=new Float64Array(R.N);
    const model=1000*R.rms(state.decomp.direct,zeros),fb=1000*R.rms(state.decomp.feedback,zeros),total=1000*R.rms(p.y,t.y);
    $('explain').textContent='本条的模型项 RMS 为 '+fmt(model)+' mm。加入反馈项后，总误差'+(total>model?'增大到 ':'减小到 ')+fmt(total)+' mm。'+
      (state.group==='fresh'&&state.i===221?'试试反向替换，比较同一工况下的变化。':'切换到“误差分解”可查看两个分量的方向。');
    if(state.verdict.conflict||state.group==='compatibility'||state.group==='upload'){
      $('explain').textContent='两条日志的差异包含模型误差，也可能包含不同的噪声、外部负载或同步偏差。无法单独归因于控制器。';
    }
    $('breakdown').textContent='复验后诊断　模型项 '+fmt(model)+' mm　·　反馈项 '+fmt(fb)+' mm　·　两条误差曲线逐拍相加，均方根不能直接相加。';
  }else{
    $('explain').textContent=show?'当前模式没有向控制器传回修正后的测量。点击“估计质量”比较闭环重演。':
      '敏感度仅衡量质量假设变化时预测移动了多少，不能当作实际误差或安全承诺。'+
      (state.group==='upload'?'请先确认初始条件、延迟、采样和实控力列。':state.paired?'可揭晓独立复验，查看实际偏差。':'恢复原始延迟后可查看配对复验。');
  }
  draw()
}
function draw(){
  if($('replay').hidden||!state.pred)return;
  const svg=$('plot'),w=Math.max(300,svg.clientWidth),height=w<600?310:326;
  const l=54,r=w-15,x=k=>l+(r-l)*k/(R.N-1);
  const show=state.paired&&state.truth,p=state.pred,t=state.actual,s=state.test.source;
  const trajectory=state.view==='trajectory';
  const band=trajectory&&state.mode==='fit'&&$('band').checked;
  $('bandLabel').hidden=!(trajectory&&state.mode==='fit');
  $('showSource').parentElement.hidden=!trajectory;
  $('truthKey').textContent=state.view==='split'?'反馈项':'候选复验';
  $('truthKey').hidden=!show||state.view==='error';
  document.querySelector('.pred').textContent=state.view==='split'?'模型项':state.view==='error'?'预测减复验':'候选预测';
  svg.setAttribute('viewBox','0 0 '+w+' '+height);
  let content='';
  const area=(height-78)/2;
  const teal='#00786a',orange='#ce5427',grey='#8da2b2';
  for(let j=0;j<2;j++){
    const key=j?'u':'y',top=23+j*(area+34),series=[];
    const factor=trajectory||j&&state.view!=='split'?1:1000;
    let title=j?'实控力  /  N':'到达测量  /  m';
    if(trajectory){
      if($('showSource').checked)series.push([s[key],grey,'',1.35]);
      series.push([p[key],teal,'',2.15]);
      if(show)series.push([t[key],orange,'5 3',1.6]);
    }else if(state.view==='split'&&!j){
      title='模型与反馈分量  /  mm';
      series.push([state.decomp.direct,teal,'',1.9],[state.decomp.feedback,orange,'5 3',1.6]);
    }else{
      const k=state.view==='split'?'y':key;
      title=k==='u'?'实控力偏差  /  N':'测量预测偏差  /  mm';
      series.push([p[k].map((v,i)=>v-t[k][i]),teal,'',1.7]);
    }
    const start=trajectory?0:R.FIRST;
    const values=series.map(s=>Array.from(s[0]).slice(start)).flat();
    const low=state.test.modes.low[key],high=state.test.modes.high[key];
    if(band)values.push(...low,...high);
    const min=Math.min(0,...values)*factor,max=Math.max(0,...values)*factor;
    const span=Math.max(1e-5,max-min),ystart=min-.04*span,ystop=max+.04*span;
    const y=v=>top+(ystop-v*factor)/(ystop-ystart)*area;
    const decimals=span>20?0:span>2?1:span>.15?2:span>.01?3:5;
    const point=(k,v)=>x(k).toFixed(2)+','+y(v).toFixed(2);
    content+='<text x="0" y="'+(top-7)+'" fill="#3b5366" font-size="12">'+title+'</text>';
    content+='<rect x="'+l+'" y="'+top+'" width="'+(x(60)-l)+'" height="'+area+'" fill="#eff3f6"/>';
    for(let a=0;a<4;a++){
      const v=min+(max-min)*a/3,y0=y(v/factor);
      if(span===1e-5&&a)continue;
      content+='<path d="M'+l+' '+y0+'H'+r+'" stroke="#dfe7eb"/><text fill="#526978" text-anchor="end" x="'+(l-6)+'" y="'+(y0+4)+'" font-size="11">'+fmt(v,decimals)+'</text>';
    }
    if(band){
      const hi=[],lo=[];
      for(let k=0;k<R.N;k++){
        hi.push(point(k,Math.max(low[k],high[k],p[key][k])));
        lo.push(point(k,Math.min(low[k],high[k],p[key][k])));
      }
      content+='<polygon points="'+hi.concat(lo.reverse()).join(' ')+'" fill="#5cb4a5" opacity=".23"/>';
    }
    for(const [arr,color,dash,lw] of series){
      const pts=[];
      for(let k=start;k<R.N;k++){
        if(k>start&&j&&state.view!=='split')pts.push(point(k,arr[k-1]));
        pts.push(point(k,arr[k]));
      }
      content+='<polyline points="'+pts.join(' ')+'" fill="none" stroke="'+color+'" stroke-width="'+lw+'" stroke-dasharray="'+dash+'" stroke-linejoin="round"/>';
    }
    content+='<path d="M'+x(60)+' '+top+'v'+area+'" stroke="#8499ac" stroke-dasharray="2 4"/>';
  }
  for(let a=0;a<=12;a+=w<520?3:2){
    content+='<text x="'+x(Math.min(599,50*a))+'" y="'+(height-4)+'" fill="#556f80" text-anchor="'+(a===12?'end':'middle')+'" font-size="11">'+a+' s</text>';
  }
  svg.innerHTML=content+'<path id="hair" d="M0 21V'+(height-20)+'" stroke="#264655" stroke-width="1"/>';
  state.pixel=x;state.min=trajectory?0:60;$('seek').min=state.min;cursor()
}
function cursor(){
  const k=+$('seek').value,p=state.pred,t=state.actual;
  $('hair').setAttribute('transform','translate('+state.pixel(k)+' 0)');
  $('clock').textContent=fmt(k*.02,2)+' s';
  const val=s=>fmt(s.y[k],4)+' m · '+fmt(s.u[k])+' N';
  $('reading').textContent='预测 '+val(p)+(state.paired&&state.truth?'　复验 '+val(t):'');
}
function budget(){
  const routes=$('broute').value==='all'?D.routes:[$('broute').value];
  const rows=routes.flatMap(route=>D.table[route].map(v=>({route,i:v[0],err:v[1],score:v[2],rank:v[3],width:v[4],change:v[5],trueRank:v[6]})));
  const q=+$('quota').value,n=240*q/100;
  $('quotaValue').textContent=q+'%';$('cost').textContent='每方向 '+n+' / 240 条';
  const choices=[['闭环敏感度','rank'],['质量范围','width'],['动作变化幅度','change'],['随机抽取','random'],['已知答案上限','trueRank']];
  const mean=arr=>arr.reduce((a,v)=>a+v.err,0)/arr.length;
  const values=choices.map(([label,k])=>[label,mean(k==='random'?rows:rows.filter(r=>r[k]>n))]);
  const max=Math.max(...values.map(x=>x[1]));
  $('bars').innerHTML=values.map(([label,v])=>'<div class="barline"><span>'+label+'</span><div><i style="width:'+100*v/max+'%"></i></div><b>'+fmt(v)+'</b></div>').join('');
  const hard=rows.filter(r=>r.trueRank<=24),caught=hard.filter(r=>r.rank<=n),miss=hard.filter(r=>r.rank>n);
  const pct=100*caught.length/hard.length;
  $('coverage').innerHTML='<strong>'+caught.length+' / '+hard.length+'　'+fmt(pct,1)+'%</strong><div class="strip"><i style="width:'+pct+'%"></i></div><span class="small">随机抽取期望覆盖 '+q+'%　·　还漏掉 '+miss.length+' 条</span>';
  const change=100*(1-values[0][1]/values[3][1]);
  $('missText').textContent='未复验部分的平均误差比随机抽取'+(change>0?'低 ':'高 ')+fmt(Math.abs(change),1)+'%。'+
    (miss.length?'漏掉的最大误差为 '+fmt(Math.max(...miss.map(r=>r.err)),2)+' mm。':'这个预算下找到了所有列入最差一成的预测。');
  let list=rows;
  if($('queueFilter').value==='top')list=rows.filter(r=>r.rank<=n);
  if($('queueFilter').value==='miss')list=miss.slice().sort((a,b)=>b.err-a.err);
  else list.sort((a,b)=>a.rank-b.rank||b.score-a.score);
  const pages=Math.max(1,Math.ceil(list.length/10));
  state.page=Math.min(pages-1,Math.max(0,state.page));
  $('qprev').disabled=state.page===0;$('qnext').disabled=state.page===pages-1;
  $('page').textContent='共 '+list.length+' 条　'+(state.page+1)+' / '+pages+' 页';
  $('queueNote').textContent='按各方向的敏感度独立排名，漏检表按实际误差降序。'+
    (D.full?'点击曲线查看对应日志。':'便携演示版保留全部排名和部分示例轨迹。');
  $('queue').innerHTML=list.slice(10*state.page,10*state.page+10).map(v=>
    '<tr><td>'+v.rank+'</td><td>#'+v.i+'</td><td>'+routeName(v.route)+'</td><td>'+fmt(v.score)+'</td><td>'+fmt(v.err)+'</td><td>'+
    (v.rank<=n?'<b class="good">已选</b>':v.trueRank<=24?'<b class="bad">漏检</b>':'未选')+'</td><td>'+
    (D.fresh[v.i]?'<button class="link" data-case="'+v.i+'" data-route="'+v.route+'">查看 ↗</button>':'—')+'</td></tr>').join('');
}
function repeatView(){
  const a=+$('firstRun').value,b=+$('secondRun').value,metric=+$('measure').value;
  const unit=metric?'N²':'mm²',num=v=>fmt(v,metric?5:3);
  for(const el of $('firstRun').options)el.disabled=+el.value===b;
  for(const el of $('secondRun').options)el.disabled=+el.value===a;
  const others=[0,1,2,3,4,5].filter(x=>x!==a&&x!==b);
  $('pairMode').textContent=Math.max(a,b)===1?'预登记组合':'探索组合';
  $('remainingRuns').textContent='参照用第 '+others.map(x=>x+1).join('、')+' 次';
  const get=(g,a,b)=>{
    const i=Math.min(a,b),j=Math.max(a,b);
    return g[i*(13-i)/2+j-i]
  };
  const results={};
  for(const route of D.routes){
    results[route]=D.repeats[route].map((matrices,i)=>{
      const g=matrices[metric],raw=(get(g,a,a)+get(g,b,b))/2,corrected=get(g,a,b);
      let sum=0;
      for(const v of others)for(const w of others)if(v<w)sum+=get(g,v,w);
      return {route,i,raw,noise:raw-corrected,corrected,referenceMean:sum/6}
    })
  }
  const all=D.routes.flatMap(k=>results[k]),keys=['raw','noise','corrected','referenceMean'];
  const avg=(rows,k)=>rows.reduce((s,v)=>s+v[k],0)/rows.length;
  const negative=rows=>rows.filter(v=>v.corrected<0).length;
  for(const k of keys)$(k).innerHTML=num(avg(all,k))+' <em>'+unit+'</em>';
  $('negCount').textContent=negative(all)+' / '+all.length+' 条校正值为负';
  let wins=0;
  $('repRows').innerHTML=D.routes.map(route=>{
    const rows=results[route],vals=keys.map(k=>avg(rows,k));
    const delta=Math.abs(vals[2]-vals[3])-Math.abs(vals[0]-vals[3]);
    if(delta<0)wins++;
    return '<tr><td>'+routeName(route)+'</td>'+vals.map(v=>'<td>'+num(v)+'</td>').join('')+
      '<td>'+negative(rows)+'</td><td class="'+(delta<0?'good':'bad')+'">'+(delta<0?'校正后':delta>0?'原始值':'相同')+'</td></tr>'
  }).join('');
  $('repeatNote').textContent='单位为 '+unit+'。'+wins+' / 6 个方向的校正均值更接近参照。每个方向 240 条，组均值的改善不保证逐条改善。';
  const min=all.reduce((x,y)=>x.corrected<y.corrected?x:y);
  $('smallest').onclick=()=>{$('singleRoute').value=min.route;$('singleIndex').value=min.i;repeatView()};
  const r=results[$('singleRoute').value][+$('singleIndex').value],max=Math.max(1e-12,...keys.map(k=>Math.abs(r[k])));
  const labels=['原始均方','重复波动','校正值','四次参照'];
  $('singleBars').innerHTML=keys.map((k,i)=>{
    const w=Math.abs(r[k])/max*49;
    return '<div class="barline"><span>'+labels[i]+'</span><div><i style="width:'+w+'%;margin-left:'+
     (r[k]<0?50-w:50)+'%;background:'+(r[k]<0?'var(--orange)':i===2?'var(--teal)':'#88a5b5')+'"></i></div><b>'+num(r[k])+'</b></div>'
  }).join('');
  $('singleExplain').textContent='单位为 '+unit+'，中线为零。'+(r.corrected<0?'这条校正值为负，按原值保留。':'校正值与四次参照相差 '+num(Math.abs(r.corrected-r.referenceMean))+' '+unit+'。');
}
function start(){
  const times=Array.from({length:6},(_,i)=>[i,'第 '+(i+1)+' 次']);
  options('firstRun',times);options('secondRun',times);$('secondRun').value='1';
  options('singleRoute',D.routes.map(v=>[v,routeName(v)]));
  options('singleIndex',Array.from({length:240},(_,i)=>[i,'#'+i]));
  $('singleRoute').value='PID_aw__LADRC';$('singleIndex').value='207';
  $('presetPair').onclick=()=>{$('firstRun').value=0;$('secondRun').value=1;$('measure').value=0;repeatView()};
  for(const id of ['measure','firstRun','secondRun','singleRoute','singleIndex'])$(id).onchange=repeatView;
  $('edition').textContent=D.full?'完整版 · 240 条新输入和 8 条历史日志':'便携演示版 · 14 条新输入和 8 条历史日志';
  options('delay',Array.from({length:6},(_,i)=>[i,i*20+' ms · '+i+' 拍']));
  options('to',Object.entries(names).filter(([k])=>k!=='C34'));
  options('broute',[['all','汇总全部六个方向'],...D.routes.map(v=>[v,routeName(v)])]);
  document.querySelectorAll('[data-tab]').forEach(b=>b.onclick=()=>nav(b.dataset.tab));
  $('backLab').onclick=()=>nav('replay');$('spec').onclick=()=>nav('method');
  $('compatMethod').onclick=()=>{nav('method');$('compatHelp').scrollIntoView()};
  $('reset').onclick=()=>{setScene('fresh',221,'PID_aw__PI');$('showSource').checked=true;$('band').checked=true;draw()};
  const examples={forward:['fresh',221,'PID_aw__PI'],reverse:['fresh',221,'PI__PID_aw'],
                  miss:['fresh',146,'PID_aw__PI'],weak:['development',402,'C34__LADRC'],
                  conflict:['compatibility',3,'shift10'],missedShift:['compatibility',1,'shift02'],
                  falseAlarm:['compatibility',203,'match']};
  document.querySelectorAll('[data-example]').forEach(b=>b.onclick=()=>setScene(...examples[b.dataset.example]));
  $('dataset').onchange=()=>{
    if($('dataset').value==='upload')setScene('upload',0,'');
    else setScene(...examples[{fresh:'forward',development:'weak',compatibility:'conflict'}[$('dataset').value]]);
  };
  $('case').onchange=()=>setScene(state.group,+$('case').value,state.route);
  $('prev').onclick=()=>{const el=$('case');el.selectedIndex=(el.selectedIndex+el.length-1)%el.length;el.onchange()};
  $('next').onclick=()=>{const el=$('case');el.selectedIndex=(el.selectedIndex+1)%el.length;el.onchange()};
  $('route').onchange=()=>setScene(state.group,state.i,$('route').value);
  $('to').onchange=compute;
  $('delay').onchange=()=>{
    try{compute()}catch(e){$('delay').value=state.d;notifyError(e)}
  };
  $('manual').oninput=update;
  $('view').onchange=()=>{state.view=$('view').value;update()};
  $('truthToggle').onclick=()=>{state.truth=!state.truth;update()};
  $('showSource').onchange=$('band').onchange=draw;
  document.querySelectorAll('[data-mode]').forEach(b=>b.onclick=()=>{state.mode=b.dataset.mode;update()});
  $('seek').oninput=cursor;
  $('minus').onclick=()=>{$('seek').stepDown();cursor()};
  $('plus').onclick=()=>{$('seek').stepUp();cursor()};
  $('plot').onclick=e=>{
    const box=$('plot').getBoundingClientRect(),x=(e.clientX-box.left)*Math.max(300,box.width)/box.width;
    $('seek').value=Math.round(599*(x-state.pixel(0))/(state.pixel(599)-state.pixel(0)));cursor()
  };
  $('quota').oninput=$('queueFilter').onchange=$('broute').onchange=()=>{state.page=0;budget()};
  $('qprev').onclick=()=>{state.page--;budget()};$('qnext').onclick=()=>{state.page++;budget()};
  $('queue').onclick=e=>{
    const b=e.target.closest('[data-case]');
    if(b){setScene('fresh',+b.dataset.case,b.dataset.route);nav('replay')}
  };
  $('sample').onclick=()=>saveCSV('source-log-'+state.d+'-samples-delay.csv',R.csv(state.source));
  $('download').onclick=()=>{
    const verify=state.paired&&state.truth;
    const data=state.source.map((row,k)=>[row[0],row[1],row[2],row[3],state.pred.y[k],state.pred.req[k],state.pred.u[k],
      ...(verify?[state.actual.y[k],state.actual.u[k]]:[])].join(','));
    data.unshift('time_s,reference,source_measurement,source_applied,predicted_measurement,predicted_request,predicted_applied'+(verify?',verified_measurement,verified_applied':''));
    saveCSV('replay-'+state.group+'-'+state.i+'-'+state.dst+'-'+state.mode+'.csv',data.join('\r\n')+'\r\n');
  };
  $('importDelay').innerHTML=$('delay').innerHTML;
  $('open').onclick=()=>{$('importDelay').value=$('delay').value;$('importBox').showModal()};
  $('cancelImport').onclick=()=>$('importBox').close();
  $('pickFile').onclick=()=>{$('importBox').close();$('file').click()};
  $('openPair').onclick=()=>$('pairFile').click();
  $('pairFile').onchange=async()=>{
    const f=$('pairFile').files[0];
    if(!f)return;
    $('pairFile').value='';
    try{
      if(f.size>4000000)throw Error('请使用单次实验的 CSV');
      const values=R.parse(await f.text(),state.d);
      if(!values.every((v,i)=>Math.abs(v[1]-state.source[i][1])<1e-10))throw Error('两条日志的外部参考不一致');
      state.pair=values;state.pairTarget=state.dst;state.pairDelay=state.d;
      state.truth=true;compute();
    }catch(e){notifyError(e)}
  };
  $('file').onchange=async()=>{
    const file=$('file').files[0];
    if(!file)return;
    $('file').value='';
    try{
      if(file.size>4000000)throw Error('CSV 过大，请使用单次实验数据');
      const values=R.parse(await file.text(),+$('importDelay').value);
      state.pair=null;state.pairTarget=null;state.customDelay=+$('importDelay').value;
      state.custom=values;
      if(!$('dataset').querySelector('[value=upload]'))$('dataset').add(new Option('本地 CSV','upload'));
      $('to').value='PID_aw';setScene('upload',0,'');
    }catch(e){notifyError(e)}
  };
  window.addEventListener('resize',draw);
  setScene('fresh',221,'PID_aw__PI');
}
start();
