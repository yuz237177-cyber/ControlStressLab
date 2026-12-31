// Exercise the offline file, including real downloads and local CSV round trips.
'use strict';
const fs=require('node:fs');
const path=require('node:path');
const {pathToFileURL}=require('node:url');
const {createHash}=require('node:crypto');
const assert=require('node:assert/strict');
const {chromium}=require('playwright');
const root=path.resolve(__dirname,'..'), file=path.join(root,'examples','log-weak.html');
const out=path.join(root,'outputs','log-weak-05');
const dest=path.join(root,'reports','log-weak-05');
const receipt=JSON.parse(fs.readFileSync(path.join(dest,'checks.json'),'utf8'));
const sha=buf=>createHash('sha256').update(buf).digest('hex');
const pageHash=sha(fs.readFileSync(file));
assert.equal(pageHash,receipt.page_sha256);
const [head,...records]=fs.readFileSync(path.join(dest,'pairs.csv'),'utf8').trim().split(/\r?\n/);
const keys=head.split(',');
const rows=records.map(line=>{
  const cols=line.split(',');
  return Object.fromEntries(keys.map((k,i)=>[k,cols[i]]));
});
const cn={normal:'未报警',load:'负载变化',bias:'测量零偏',repeat:'建议复测'};
const widths=[1440,1024,768,390,360];
async function check(){
  fs.mkdirSync(out,{recursive:true});
  const browser=await chromium.launch({channel:'chrome',headless:true,args:['--disable-background-networking']});
  const network=[],errors=[],examples=[];
  try {
    const context=await browser.newContext({offline:true});
    const page=await context.newPage();
    page.setDefaultTimeout(6000);
    page.on('pageerror',e=>errors.push(e.message));
    page.on('request',r=>{if(/^https?:/.test(r.url()))network.push(r.url());});
    await page.goto(pathToFileURL(file).href);
    for(const w of widths){
      await page.setViewportSize({width:w,height:965});
      await page.evaluate(()=>document.fonts.ready);
      const overflow=await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth);
      assert(overflow<=1,'horizontal scroll '+w);
      if([1440,390].includes(w))await page.screenshot({path:path.join(out,'display-'+w+'.png'),fullPage:true});
    }
    await page.setViewportSize({width:1320,height:950});
    assert.equal(await page.locator('#stats tr').count(),6);
    for(const [i,id] of receipt.example_ids.entries()){
      await page.selectOption('#example',String(i));
      const row=rows.find(r=>r.b===id);
      const before=row.repeat==='1'?'repeat':row.single;
      assert.equal(await page.textContent('#state'),cn[before]);
      assert.equal(await page.textContent('#score'),Number(row.score).toFixed(3));
      if(before==='repeat'){
        await page.click('#retest');
        assert.equal(await page.textContent('#combined'),Number(row.score2).toFixed(3));
        assert.equal(await page.textContent('#state'),cn[row.selective]);
        if(i===0)await page.screenshot({path:path.join(out,'retested.png'),fullPage:true});
        await page.click('#retest');
        assert.equal(await page.textContent('#state'),cn.repeat);
      }
      examples.push({id,before,after:row.selective});
    }
    await page.selectOption('#example','0');
    const samples={};
    for(const [i,key] of ['a','b','a2','b2'].entries()){
      const wait=page.waitForEvent('download');
      await page.locator('#links button').nth(i).click();
      const dl=await wait, buffer=fs.readFileSync(await dl.path());
      assert(buffer.length>12000);
      samples[key]={name:dl.suggestedFilename(),mimeType:'text/csv',buffer};
    }
    await page.click('#custom');
    await page.selectOption('#lag','5');
    await page.click('#run');
    await page.waitForSelector('#message');
    await page.setInputFiles('#a',samples.a);
    await page.setInputFiles('#b',{name:'bad.csv',mimeType:'text/csv',buffer:Buffer.from('malformed')});
    await page.click('#run');
    await page.waitForSelector('#message');
    assert.match(await page.textContent('#message'),/600/);
    await page.setInputFiles('#b',samples.b);
    await page.click('#run');
    await page.waitForSelector('#again');
    assert.equal(await page.textContent('#state'),cn.repeat);
    await page.setInputFiles('#a2',samples.a);
    await page.setInputFiles('#b2',samples.b2);
    await page.click('#merge');
    await page.waitForSelector('#message');
    assert.match(await page.textContent('#message'),/独立复测/);
    await page.setInputFiles('#a2',samples.a2);
    await page.click('#merge');
    await page.waitForFunction(()=>document.getElementById('state').textContent==='负载变化');
    await page.selectOption('#lag','0');
    assert(await page.isHidden('#result'));
    await page.click('#demo');
    assert.equal(await page.textContent('#state'),cn.repeat);
    assert.deepEqual(network,[]);
    assert.deepEqual(errors,[]);
    const report={passed:true,page_sha256:pageHash,offline:true,widths,examples,errors,network,
                  downloads:4,csv_roundtrip:true,rejected_invalid:true,rejected_duplicate_repeat:true};
    fs.writeFileSync(path.join(out,'page-check.json'),JSON.stringify(report,null,2));
    console.log(report);
  }finally{await browser.close();}
}
check().catch(e=>{console.error(e);process.exitCode=1;});
