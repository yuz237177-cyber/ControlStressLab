// Compare every in-browser calculation with both sealed experiment batches.
'use strict';
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const hash=b=>require('node:crypto').createHash('sha256').update(b).digest('hex');
const root=path.join(__dirname,'..','outputs','log-weak-05');
const read=f=>fs.readFileSync(f,'utf8').replace(/^\uFEFF/,'');
const model=require('./weak_browser.js');
const cut=JSON.parse(read(path.join(root,'thresholds.json'))).thresholds;
let count=0, eligible=0, largest=0;
const files={};
for(const part of ['calibration','validation']){
  const dir=path.join(root,part), table=path.join(dir,'pairs.csv');
  const [head,...records]=read(table).trim().split(/\r?\n/);
  files[part]=hash(fs.readFileSync(table));
  const keys=head.split(','), cache=new Map();
  function load(tag){
    if(!cache.has(tag)) cache.set(tag,model.parse(read(path.join(dir,'signals',tag+'.csv'))));
    return cache.get(tag);
  }
  for(const row of records){
    const v=row.split(','), data=Object.fromEntries(keys.map((k,i)=>[k,v[i]]));
    const [a,b,c,d]=[data.a,data.b,data.a2,data.b2].map(load);
    const first=model.fit(a,b,+data.delay);
    const second=model.fit(model.mean(a,c),model.mean(b,d),+data.delay,2);
    for(const [r,suffix] of [[first,''],[second,'2']]){
      for(const k of ['mass','rho','score','gain']){
        const e=Math.abs(r[k]-Number(data[k+suffix]));
        assert(e<1e-7,[part,data.index,data.truth,k,e].join(' '));
        largest=Math.max(largest,e);
      }
      assert.equal(r.hypothesis,data['hypothesis'+suffix]);
      count++;
    }
    if(part==='validation'){
      const requested=model.classify(first,null,cut)==='repeat';
      assert.equal(+requested,+data.repeat);
      if(requested) eligible++;
      assert.equal(model.classify(first,second,cut),data.selective);
    }
  }
  console.log(part,records.length,'paired tasks verified');
}
assert.equal(count,3840);
assert.equal(eligible,545);
assert.throws(()=>model.parse(''));
const result={verified:true,estimates:count,requests:eligible,max_abs:largest,files,
              script:hash(fs.readFileSync(path.join(__dirname,'weak_browser.js')))};
fs.writeFileSync(path.join(root,'browser-model.json'),JSON.stringify(result,null,2));
console.log(result);
