// Direct calculation of the independently sampled stationary endpoints.
// The dynamic fit and four-column CSV reader are the unchanged fifth-round implementation.
const Zero = (() => {
  "use strict";
  const threshold=3.30, confirm=1.645;

  function parse(text) {
    const [header,...lines]=text.trim().split(/\r?\n/);
    if (header.trim()!=="time_s,before_m,after_m" || lines.length!==600)
      throw Error("零点 CSV 需要表头 time_s,before_m,after_m 和 600 行数据");
    const pre=[],post=[];
    lines.forEach((line,k)=>{
      const fields=line.split(","), v=fields.map(Number);
      if (fields.length!==3 || fields.some(s=>!s.trim()) || !v.every(Number.isFinite) || Math.abs(v[0]-k/50)>1e-10)
        throw Error("请检查零点 CSV 第 "+(k+2)+" 行的数值或时标");
      pre.push(v[1]);post.push(v[2]);
    });
    return {pre,post};
  }

  function stationary({pre,post},n=600){
    if(![150,600].includes(n)||pre.length<n||post.length<n)throw Error("零点记录长度不符");
    let p=0,q=0,delta=0;
    for(let k=0;k<n;k++){
      p+=pre[k];q+=post[k];
      if(k) delta+=(pre[k]-pre[k-1])**2+(post[k]-post[k-1])**2;
    }
    p/=n;q/=n;
    const rho=Math.min(.95,Math.max(0,1-delta/((n-1)*.0001)));
    let s=0,power=1;
    for(let k=1;k<n;k++){power*=rho;s+=(n-k)*power;}
    const se=.005*Math.sqrt(n+2*s)/n;
    const constant=(p+q)/(Math.SQRT2*se),ramp=q/se;
    const score=Math.max(Math.abs(constant),Math.abs(ramp));
    const cause=Math.abs(constant)>=Math.abs(ramp)?"bias":"drift";
    if(![p,q,score,rho,se].every(Number.isFinite))throw Error("读数超出可计算范围");
    return {before_mm:p*1000,after_mm:q*1000,se_mm:se*1000,rho,constant,ramp,cause,score,
            estimate_mm:cause==="bias"?(p+q)*500:q*1000};
  }

  function project(fit,n){
    const sigma=.005*Math.sqrt(2*(1+fit.rho)/(n*(1-fit.rho)));
    let sum=0,ramp=0,energy=0;
    fit.residual.forEach((r,i)=>{sum+=r;ramp+=r*(i+5);energy+=(i+5)**2;});
    return {bias:sum/(Math.sqrt(590)*sigma),drift:ramp/(Math.sqrt(energy)*sigma)};
  }

  function dynamic(fit,upper){
    return fit.score>upper?fit.hypothesis:"normal";
  }

  function analyze(first,z,upper,n=600){
    const base=dynamic(first,upper), stat=stationary(z,n), signed=project(first,1)[stat.cause];
    const use=stat.score>threshold;
    const ok=signed*stat.estimate_mm>0 && Math.abs(signed)>confirm;
    const label=use?stat.cause:base;
    return {base,label,checked:ok?label:base,stat,signed,use,ok,
            midpoint:use?stat.estimate_mm/(stat.cause==="bias"?1:2):0};
  }

  function repeated(fit,upper){
    const base=dynamic(fit,upper);
    const p=project(fit,2);
    const main=Math.abs(p.bias)>=Math.abs(p.drift)?"bias":"drift";
    return Math.abs(p[main])>threshold &&
       (["normal","bias"].includes(base) || Math.abs(p[main])>fit.score)?main:base;
  }
  return {parse,stationary,project,analyze,repeated};
})();
if (typeof module!=="undefined") module.exports=Zero;
