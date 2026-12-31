// Offline smoke test, with the same zero file paired to two different dynamic records.
'use strict';
const fs=require('node:fs'), path=require('node:path'),assert=require('node:assert/strict');
const {pathToFileURL}=require('node:url');
const {chromium}=require('playwright');
const sha=b=>require('node:crypto').createHash('sha256').update(b).digest('hex');
const root=path.join(__dirname,'..'), pageFile=path.join(root,'examples','log-zero.html');
const base=path.join(root,'reports','log-zero-06'), out=path.join(root,'outputs','log-zero-06');
const evidence=JSON.parse(fs.readFileSync(path.join(base,'checks.json'),'utf8'));
const assumed=sha(fs.readFileSync(pageFile));
assert.equal(assumed,evidence.page_sha256);
const names={normal:'未报警',bias:'恒定零偏',drift:'线性漂移',load:'负载变化',friction:'额外摩擦',delay:'时延变化'};
function records(name){
  const source=fs.readFileSync(path.join(base,name+'.csv'));
  assert.equal(evidence.csv_sha256[name+'.csv'],sha(source));
  const [header,...lines]=source.toString('utf8').trim().split(/\r?\n/),keys=header.split(',');
  return lines.map(line=>{
    const values=line.split(',');
    return Object.fromEntries(keys.map((k,i)=>[k,values[i]]));
  });
}
async function run(){
  fs.mkdirSync(out,{recursive:true});
  const data=[records('pairs'),records('fixture')], errors=[],network=[],checked=[];
  const browser=await chromium.launch({channel:'chrome',headless:true,args:['--disable-background-networking']});
  try{
    const ctx=await browser.newContext({offline:true});
    const p=await ctx.newPage();p.setDefaultTimeout(7000);
    p.on('pageerror',e=>errors.push(e.message));
    p.on('request',req=>{if(/^https?:/.test(req.url()))network.push(req.url());});
    await p.goto(pathToFileURL(pageFile).href);
    const widths=[1440,1024,768,390,360];
    for(const width of widths){
      await p.setViewportSize({width,height:960});await p.evaluate(()=>document.fonts.ready);
      const extra=await p.evaluate(()=>document.documentElement.scrollWidth-innerWidth);
      assert(extra<=1,'overflow '+width);
      if([1440,390].includes(width))await p.screenshot({path:path.join(out,'screen-'+width+'.png'),fullPage:true});
    }
    await p.setViewportSize({width:1300,height:910});
    for(const [i,demo] of evidence.examples.entries()){
      await p.click('#ex'+i);
      const r=data[demo.stress].find(r=>demo.keys[1]==='signals/'+r.b+'.csv');
      assert.equal(demo.keys[2],'static/'+r.z+'.csv');
      assert.equal(await p.textContent('#verdict'),names[r.zero24]);
      assert.equal(await p.textContent('#guard'),names[r.guard24]);
      assert.equal(await p.textContent('#again'),names[r.repeat24]);
      assert.equal(await p.textContent('#biasScore'),Math.abs(+r.long_constant).toFixed(3));
      await p.click('#short');
      assert.equal(await p.textContent('#verdict'),names[r.zero6]);
      assert.equal(await p.textContent('#driftScore'),Math.abs(+r.short_ramp).toFixed(3));
      await p.click('#long');
      checked.push([r.b,r.z,r.zero24,r.guard24]);
    }
    assert.equal(checked[0][1],checked[1][1]);
    await p.click('#ex0');
    const inputs={};
    for(const [i,key] of ['a','b','z'].entries()){
      const wait=p.waitForEvent('download');
      await p.locator('#links button').nth(i).click();
      const save=await wait;
      inputs[key]={name:save.suggestedFilename(),buffer:fs.readFileSync(await save.path()),mimeType:'text/csv'};
    }
    await p.click('#custom');await p.click('#run');await p.waitForSelector('#error');
    await p.selectOption('#lag','5');
    for(const key of ['a','b']) await p.setInputFiles('#'+key,inputs[key]);
    await p.setInputFiles('#z',inputs.a);await p.click('#run');await p.waitForSelector('#error');
    assert.match(await p.textContent('#error'),/零点/);
    await p.setInputFiles('#z',inputs.z);await p.click('#run');
    await p.waitForSelector('#output');
    assert.equal(await p.textContent('#verdict'),names.bias);
    assert.equal(await p.textContent('#guard'),names.bias);
    assert(await p.isHidden('#againRow'));
    await p.selectOption('#lag','4');assert(await p.isHidden('#output'));
    await p.click('#demo');await p.click('#white');
    assert.equal(await p.locator('#stats tr.mark td').nth(5).textContent(),'240');
    await p.click('#ar80');
    assert.equal(await p.locator('#stats tr.mark td').nth(1).textContent(),'210');
    assert.deepEqual(errors,[]);assert.deepEqual(network,[]);
    const result={passed:true,page_sha256:assumed,offline:true,widths,examples:checked,network,errors,
                  downloads:3,local_roundtrip:true,invalid_rejected:true,shared_reference:true};
    fs.writeFileSync(path.join(out,'page-check.json'),JSON.stringify(result,null,2));
    console.log(result);
  }finally{await browser.close();}
}
run().catch(e=>{console.error(e);process.exitCode=1;});
