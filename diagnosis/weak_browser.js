// Browser counterpart of weak.py. Uses a direct discrete state recurrence, no FFT.
const Weak = (() => {
  "use strict";
  const N = 600, first = 5, stop = 595, span = stop - first;
  const header = "time_s,reference,measurement,applied_input";

  function parse(text) {
    const [names,...lines] = text.trim().split(/\r?\n/);
    if (names.trim() !== header || lines.length !== N) throw Error("需要四列标准表头和 600 行数据");
    const y = new Float64Array(N), u = new Float64Array(N);
    lines.forEach((line,i) => {
      const parts = line.split(",");
      const row = parts.map(Number);
      if (row.length !== 4 || parts.some(x => !x.trim()) || !row.every(Number.isFinite))
        throw Error("第 " + (i+2) + " 行缺少有效数值");
      if (Math.abs(row[0]-i/50)>1e-10 || row[1] !== (i < 25 ? 0 : 0.5) || Math.abs(row[3]) > 5)
        throw Error("第 " + (i+2) + " 行的时间、参考或实控力不符合协议");
      y[i] = row[2]; u[i] = row[3];
    });
    return {y,u};
  }

  function mean(a,b) {
    return {y:a.y.map((x,i)=>(x+b.y[i])/2), u:a.u.map((x,i)=>(x+b.u[i])/2)};
  }

  const models = Array.from({length:521}, (_,j) => {
    const mass = (j + 200) / 400;
    const q = 0.3 / mass, w = Math.sqrt(4/mass - q*q), decay = Math.exp(-0.02*q);
    const a = 2*decay*Math.cos(.02*w), b = -decay*decay;
    const step = new Float64Array(N);
    for (let k=1;k<N;k++) {
      const t = k/50;
      step[k] = (1 - Math.exp(-q*t)*(Math.cos(w*t)+q/w*Math.sin(w*t)))/4;
    }
    return {mass, a, b, c:step[1], d:step[2]-(1+a)*step[1], step};
  });

  function response(u, m, v) {
    v[0] = 0; v[1] = m.c * u[0];
    for (let k=2;k<stop;k++)
      v[k] = m.a*v[k-1]+m.b*v[k-2]+m.c*u[k-1]+m.d*u[k-2];
  }

  function fit(src,tgt,lag,n=1) {
    if (!Number.isInteger(lag) || lag<0 || lag>5 || ![1,2].includes(n)) throw Error("延迟须为 0 到 5 拍的整数");
    const du = tgt.u.map((v,i)=>v-src.u[i]);
    const dy = tgt.y.map((v,i)=>v-src.y[i]);
    const v = new Float64Array(N), r = new Float64Array(N);
    let model, nullCost = Infinity;
    for (const m of models) {
      response(du,m,v);
      let ss=0;
      for (let k=first;k<stop;k++) ss += (dy[k+lag]-v[k])**2;
      if (ss<nullCost) {nullCost = ss; model=m;}
    }
    if (!model) throw Error("无法计算质量，请检查测量值");
    response(du,model,v);
    let sum = 0, diff = 0;
    for (let k=first;k<stop;k++) {
      r[k]=dy[k+lag]-v[k]; sum+=r[k];
      if (k>first) diff+=(r[k]-r[k-1])**2;
    }
    const offset = Math.max(-.03,Math.min(.03,sum/span));
    let best = offset*(2*sum-offset*span), hypothesis = "bias";
    function improve(value,name) {
      if (value>best) {best=value; hypothesis=name;}
    }
    for(let d=0;d<6;d++) {
      if (d===lag) continue;
      let cost=0;
      for (let k=first;k<stop;k++) cost+=(tgt.y[k+d]-src.y[k+lag]-v[k])**2;
      improve(nullCost-cost,"delay");
    }
    const g = model.step;
    for(let t=60;t<=390;t+=5) {
      for(let w=30;w<=120;w+=5) {
        let dot=0, ss=0;
        for(let k=t+1;k<stop;k++) {
          const pulse=g[k-t]-g[Math.max(0,k-t-w)];
          dot+=r[k]*pulse; ss+=pulse*pulse;
        }
        const gain=Math.max(-4,Math.min(4,dot/ss));
        improve(gain*(2*dot-gain*ss),"load");
      }
    }
    const velocity = new Float64Array(N);
    for(let k=0;k<stop-1;k++) velocity[k]=(tgt.y[k+lag+1]-tgt.y[k+lag])*50;
    response(velocity,model,v);
    let dot=0, ss=0;
    for(let k=first;k<stop;k++) {dot-=v[k]*r[k]; ss+=v[k]*v[k];}
    const f=ss ? Math.max(0,Math.min(.6,dot/ss)) : 0;
    improve(f*(2*dot-f*ss),"friction");
    const gain=Math.sqrt(Math.max(0,best)/.00005);
    const rho=Math.max(0,Math.min(.95,1-n*diff/(span-1)/.0001));
    const score=gain*Math.sqrt(n*(1-rho)/(1+rho));
    if (![gain,rho,score].every(Number.isFinite)) throw Error("计算超出范围，请检查数据");
    return {mass:model.mass,rho,gain,score,hypothesis,residual:r.slice(first,stop)};
  }

  function classify(one, two, cut) {
    if (one.score>cut.U) return one.hypothesis;
    if (one.score<=cut.L) return "normal";
    if (!two) return "repeat";
    return two.score>cut.U ? two.hypothesis : "normal";
  }
  return {parse, mean, fit, classify};
})();
if (typeof module !== "undefined") module.exports = Weak;
