// Check the portable evaluator on all new tasks and the paired fixture stress cases.
'use strict';
const fs=require('node:fs');
const path=require('node:path');
const assert=require('node:assert/strict');
const Weak=require('./weak_browser.js'), Zero=require('./zero_browser.js');
const root=path.join(__dirname,'..');
const dir=path.join(root,'outputs','log-zero-06');
const read=p=>fs.readFileSync(p,'utf8').replace(/^\uFEFF/,'');
const sha=p=>require('node:crypto').createHash('sha256').update(fs.readFileSync(p)).digest('hex');
const cut=JSON.parse(read(path.join(dir,'frozen.json'))).cuts;
const cache=new Map();
function load(tag){
  if(!cache.has(tag))cache.set(tag,Weak.parse(read(path.join(dir,'signals',tag+'.csv'))));
  return cache.get(tag);
}
const files={};
let tasks=0,max_abs=0;
function check(x,y){
  const delta=Math.abs(x-Number(y));
  assert(delta<1e-7,[x,y,delta].join(' '));
  max_abs=Math.max(max_abs,delta);
}
for(const name of ['pairs.csv','fixture.csv']){
  const file=path.join(dir,name);
  files[name]=sha(file);
  const [head,...lines]=read(file).trim().split(/\r?\n/),keys=head.split(',');
  for(const line of lines){
    const values=line.split(',');
    const r=Object.fromEntries(keys.map((k,i)=>[k,values[i]]));
    const [a,b,c,d]=[r.a,r.b,r.a2,r.b2].map(load);
    const f=Weak.fit(a,b,+r.delay);
    const combined=Weak.fit(Weak.mean(a,c),Weak.mean(b,d),+r.delay,2);
    assert.equal(Zero.repeated(combined,cut.U),r.repeat24);
    assert.equal(Weak.classify(f,combined,cut),r.selective05);
    const z=Zero.parse(read(path.join(dir,'static',r.z+'.csv')));
    const short=Zero.analyze(f,z,cut.U,150),full=Zero.analyze(f,z,cut.U);
    assert.equal(full.base,r.single05);
    assert.equal(short.label,r.zero6);
    assert.equal(full.label,r.zero24);
    assert.equal(full.checked,r.guard24);
    for(const [key,obj] of [['short_',short],['long_',full]]){
      for(const [k,v] of Object.entries(obj.stat)){
        if(k==='cause')assert.equal(v,r[key+k]);else check(v,r[key+k]);
      }
    }
    check(f.score,r.first_score);check(combined.score,r.pooled_score);
    check(short.midpoint,r.zero6_mid_mm);check(full.midpoint,r.zero24_mid_mm);
    check(full.ok?full.midpoint:0,r.guard24_mid_mm);
    tasks++;
  }
  console.log(name,lines.length,'verified');
}
assert.equal(tasks,2400);
assert.throws(()=>Zero.parse('not a data file'));
const receipt={passed:true,tasks,max_abs,files,weak:sha(path.join(__dirname,'weak_browser.js')),
               zero:sha(path.join(__dirname,'zero_browser.js'))};
fs.writeFileSync(path.join(dir,'browser-model.json'),JSON.stringify(receipt,null,2));
console.log(receipt);
