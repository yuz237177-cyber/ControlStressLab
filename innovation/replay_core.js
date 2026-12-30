/* In-browser implementation. No true mass, disturbance, plant output or target trajectory is accepted. */
const ReplayCore = (function () {
  "use strict";
  const N = 600, T = .02, FIRST = 60;
  const time = k => +(k*T).toFixed(2);
  const clamp = u => Math.max(-5,Math.min(5,u));
  function model(m) {
    if (!(m>=.5 && m<=1.8)) throw Error("质量超出范围");
    const a=.3/m,w=Math.sqrt(4/m-a*a),z=Math.exp(-a*T);
    const c=z*Math.cos(w*T),s=z*Math.sin(w*T)/w;
    return [c+a*s,s,-4*s/m,c-a*s,(1-c-a*s)/4,s/m];
  }
  const bank = Array.from({length:1301},(_,i)=>model((i+500)/1000));
  function validate(src,d){
    if(!Number.isInteger(d)||d<0||d>5)throw Error("请选择 0–5 拍固定延迟");
    if(src.length!==N)throw Error("需要 600 行动作记录，可另带一行 12.00 s 的终点");
    src.forEach((r,k)=>{
      if(r.length!==4||!r.every(Number.isFinite))throw Error("第 "+(k+1)+" 条记录有空白或非数值");
      if(Math.abs(r[0]-time(k))>1e-8)throw Error("时间列须从零起、每 20 ms 一行且不能漏拍");
      if(Math.abs(r[3])>5+1e-9)throw Error("第 "+(k+1)+" 条实控力超过 ±5 N");
      if(k<d&&Math.abs(r[2])>1e-10)throw Error("启动占位值应为零，请先选择正确的延迟");
    });
  }
  function fit(src,d){
    validate(src,d);
    const costs=new Float64Array(bank.length);
    let best=0;
    for(let i=0;i<bank.length;i++){
      const [a,b,c,e,g,h]=bank[i];
      let x=0,v=0,j=0;
      for(let k=0;k<FIRST-d;k++){
        const diff=src[k+d][2]-x,u=src[k][3],old=x;
        j+=diff*diff;
        x=a*x+b*v+g*u;v=c*old+e*v+h*u;
      }
      costs[i]=j;
      if(j<costs[best])best=i;
    }
    let lo=0,hi=1300,limit=costs[best]+.000225;
    while(costs[lo]>limit)lo++;
    while(costs[hi]>limit)hi--;
    return {mass:(best+500)/1000,lo:Math.max(500,499+lo)/1000,hi:Math.min(1800,501+hi)/1000,
            startup:1000*Math.sqrt(costs[best]/(FIRST-d))};
  }
  function controller(id,presets,d) {
    const p=presets.parameters[id];
    if(!p)throw Error("未知控制方案");
    const {ad,bd,gain}=presets.observer;
    const evolve=(v,u)=>ad.map((row,i)=>row[0]*v[0]+row[1]*v[1]+row[2]*v[2]+bd[i]*u);
    let previous=0,z=[0,0,0],hist=[],integral=0,lastY=0,lastR=0,dy=0,dr=0;
    const decay=p.derivative_filter_s?Math.exp(-T/p.derivative_filter_s):0;
    return function(r,y,k){
      let command;
      if(id==='LADRC'){
        const [x1,x2,x3]=k?z:[y,0,0],error=y-x1,w=p.observer_bandwidth,q=p.control_bandwidth;
        z=[x1+T*(x2+3*w*error),x2+T*(x3+p.b0*previous+3*w*w*error),x3+T*w**3*error];
        command=(q*q*(r-z[0])-2*q*z[1]-z[2])/p.b0;
      }else{
        let feedback=y,dist=0;
        if(id==='PID_aw'){
          if(!k)z=[y,0,0];
          if(k>=d){
            const diff=y-z[0];
            z=z.map((value,i)=>value+gain[i]*diff);
          }
          let now=z;
          for(const u of hist)now=evolve(now,u);
          feedback=(1-p.prediction_weight)*y+p.prediction_weight*now[0];
          dist=p.dob_gain*now[2];
        }
        const error=r-feedback;
        dy=decay*dy+(1-decay)*(k?(feedback-lastY)/T:0);
        dr=decay*dr+(1-decay)*(k?(r-lastR)/T:0);
        lastY=feedback;lastR=r;
        const pending=integral+p.ki*error*T;
        command=p.kp*error+pending-p.kd*dy+(p.reference_feedforward_gain||0)*r+
                p.kp*((p.beta??1)-1)*r+p.kd*(p.derivative_reference_weight||0)*dr-dist;
        if(!p.anti_windup||error*(command-clamp(command))<=0)integral=pending;
      }
      if(!Number.isFinite(command))throw Error('候选控制指令无效');
      previous=clamp(command);
      if(id==='PID_aw'){
        if(k>=d)z=evolve(z,d?hist[0]:previous);
        hist.push(previous);
        if(hist.length>d)hist.shift();
      }
      return [command,previous];
    };
  }
  function run(src,d,m,id,presets,feedback=true){
    const [a,b,c,e,g,h]=model(m);
    const y=new Float64Array(N),u=new Float64Array(N),req=new Float64Array(N),x=new Float64Array(N+1);
    const step=controller(id,presets,d);
    let v=0;
    for(let k=0;k<N;k++){
      const row=src[k];
      y[k]=row[2]+(k>=d?x[k-d]:0);
      [req[k],u[k]]=step(row[1],feedback?y[k]:row[2],k);
      const delta=u[k]-row[3];
      x[k+1]=a*x[k]+b*v+g*delta;
      v=c*x[k]+e*v+h*delta;
    }
    return {y,u,req};
  }
  function rms(a,b){
    let s=0;
    for(let k=FIRST;k<N;k++)s+=(a[k]-b[k])**2;
    return Math.sqrt(s/(N-FIRST));
  }
  function compute(src,d,id,presets){
    const f=fit(src,d),source={y:src.map(r=>r[2]),u:src.map(r=>r[3])};
    const oneway=run(src,d,f.mass,id,presets,false);
    const modes={tape:{...oneway,y:source.y},oneway};
    for(const [key,m] of Object.entries({nominal:1.15,fit:f.mass,low:f.lo,high:f.hi}))modes[key]=run(src,d,m,id,presets);
    const score=1000*Math.max(rms(modes.low.y,modes.fit.y),rms(modes.high.y,modes.fit.y));
    return {source,f,modes,score};
  }
  const header=['time_s','reference','measurement','applied_input'];
  function csv(src){
    return [header.join(','),...src.map(row=>row.join(','))].join('\r\n')+'\r\n';
  }
  function parse(text,d){
    const lines=text.replace(/^\ufeff/,'').trim().split(/\r?\n/);
    const fields=line=>line.split(',').map(v=>v.trim().replace(/^"|"$/g,''));
    const keys=fields(lines.shift());
    if(!header.every(k=>keys.filter(v=>v===k).length===1))throw Error('缺列或列名重复，请使用示例中的四个英文列名');
    const cols=header.map(v=>keys.indexOf(v));
    const src=lines.map(line=>{
      const values=fields(line);
      if(values.length!==keys.length)throw Error("列数不一致，请使用普通逗号分隔数字文件");
      return cols.map(i=>values[i]===''?NaN:Number(values[i]));
    });
    if(src.length===N+1&&src[N][0]===12&&Number.isNaN(src[N][3]))src.pop();
    validate(src,d);return src;
  }
  function project(src,d,m,actual){
    const [a,b,c,e,g,h]=model(m),x=new Float64Array(N+1);
    let v=0;
    return src.map((r,k)=>{
      const delta=actual[k]-r[3],y=r[2]+(k>=d?x[k-d]:0);
      x[k+1]=a*x[k]+b*v+g*delta;
      v=c*x[k]+e*v+h*delta;
      return y;
    });
  }
  // Given two measured trajectories, test whether one common mass could explain both.
  // No fitted mass, controller, load, injected shift or annotation enters this calculation.
  function compatibility(src,trial,d){
    validate(src,d);validate(trial,d);
    const dy=new Float64Array(N),u=new Float64Array(N);
    let power=0;
    for(let k=0;k<N;k++){
      if(Math.abs(src[k][1]-trial[k][1])>1e-10)throw Error('两份参考不一致');
      dy[k]=trial[k][2]-src[k][2];
      u[k]=trial[k][3]-src[k][3];power+=u[k]*u[k]
    }
    const pad=.0025**2/4*Math.sqrt(.02*power/4.8);
    const floor=[10,30,90].map(n=>4*.005*Math.sqrt(2/n)+1e-9);
    const blocks=new Float64Array(78),prev=new Float64Array(78),sum=new Float64Array(N+1);
    const pos=new Float64Array(N+1);
    let count=0,best=Infinity,oldGain=0;
    for(let j=0;j<=520;j++){
      const m=(200+j)/400,[a,b,c,e,g,h]=model(m);
      let v=0;
      for(let k=0;k<N;k++){
        pos[k+1]=a*pos[k]+b*v+g*u[k];
        v=c*pos[k]+e*v+h*u[k];
        sum[k+1]=sum[k]+dy[k]-(k>=d?pos[k-d]:0);
      }
      const gain=1/Math.sqrt(.09*(m-.0225)),extra=pad*gain*oldGain;
      let lo=0,hi=1,worst=0,i=0;
      for(let q=0;q<3;q++){
        const n=[10,30,90][q],tol=floor[q]+extra;
        for(let k=FIRST;k<N;k+=n,i++){
          const r=(sum[k+n]-sum[k])/n;
          blocks[i]=r;
          worst=Math.max(worst,Math.abs(r)/floor[q]);
          if(!j||lo>hi)continue;
          const slope=r-prev[i];
          if(slope===0){if(Math.abs(r)>tol)lo=2;continue}
          const x=(-tol-prev[i])/slope,y=(tol-prev[i])/slope;
          lo=Math.max(lo,Math.min(x,y));hi=Math.min(hi,Math.max(x,y));
        }
      }
      if(j&&lo<=hi)count++;
      best=Math.min(best,worst);
      oldGain=gain;prev.set(blocks);
    }
    return {count,best,conflict:count===0}
  }
  return {compute,run,project,validate,rms,parse,csv,time,fit,N,FIRST,compatibility};
})();
if(typeof module!=='undefined'&&module.exports)module.exports=ReplayCore;
