// Local, offline smoke test and cross-check of the entire paired source index.
const {chromium}=require('playwright');
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {pathToFileURL,fileURLToPath}=require('node:url');
const dir=path.resolve(__dirname,'../outputs/preview-breadth-09');
const get=name=>JSON.parse(fs.readFileSync(path.join(dir,name),'utf8'));
(async()=>{
 const browser=await chromium.launch({channel:'chrome',headless:true,args:['--disable-background-networking']});
 try {
  const page=await browser.newPage({viewport:{width:1440,height:1000}});
  const errors=[],remote=[];
  page.on('pageerror',e=>errors.push(String(e)));
  await page.route(/^https?:/,r=>{remote.push(r.request().url());return r.abort()});
  await page.goto(pathToFileURL(path.join(dir,'report.html')).href);
  const s=get('results-summary.json'), summary=s.paired;
  const count=()=>page.locator('#case option').count();
  assert.equal(await count(),summary.new+summary.both+summary.fixed);
  assert.ok((await page.innerText('#about')).includes('#588'));
  assert.equal(await page.locator('#scores tr').count(),6);
  await page.screenshot({path:path.join(dir,'report-preview.png')});
  const links=new Set(await page.locator('a[href],img').evaluateAll(a=>a.map(t=>t.href||t.src)));
  const allPaths=await page.evaluate(()=>{
   if(all.length!==670)throw Error('wrong total');
   const output=[];
   for(let i=0;i<all.length;i++){
    const item=all[i];
    if(+item.index!==i||item.series.some(v=>v.length!==2||v.some(row=>row.length!==600||!row.every(Number.isFinite))))throw Error('bad plot '+i);
    for(const [k,n,a,d,p] of item.results){
     if(!Number.isFinite(n)||!Number.isFinite(a))throw Error('bad scores');
     output.push(p,p.replace('trace.csv','config.json'));
     if(k.startsWith('C'))output.push(p.replace('trace.csv','observer.csv'));
    }
    if(item.status!=='pass')output.push('failure-details/'+item.index.padStart(3,'0')+'.csv');
   }
   return output;
  });
  const pageUrl=page.url();
  for(const v of allPaths)links.add(new URL(v,pageUrl).href);
  for(const u of links){
   assert.ok(u.startsWith('file:'),u);
   const file=fileURLToPath(u);assert.ok(fs.statSync(file).size>0,file)
  }
  for(const [val,n] of [['new',summary.new],['fixed',summary.fixed],['both',summary.both],['worse',summary.worse],['better',summary.improved],['',670]]){
   await page.selectOption('#filter',val);assert.equal(await count(),n)
  }
  for(const [val,n] of [['grid',294],['edges',100],['dose',180],['noise',96]]){
   await page.selectOption('#family',val);assert.equal(await count(),n)
  }
  await page.selectOption('#family','dose');await page.selectOption('#force','1');assert.equal(await count(),0);
  assert.ok(await page.locator('#panel').isHidden());
  await page.locator('button[data-pick="402"]').click();assert.equal(await count(),670);
  await page.selectOption('#zoom','full');
  await page.locator('#time').focus();await page.keyboard.press('Home');
  await page.click('#forward');assert.ok((await page.innerText('#readout')).includes('0.02 s'));
  await page.click('#back');assert.ok((await page.innerText('#readout')).includes('0.00 s'));
  await page.click('#next');assert.equal(await page.inputValue('#case'),'403');
  await page.click('#prev');assert.equal(await page.inputValue('#case'),'402');
  await page.fill('#find','669');await page.click('#go');assert.equal(await page.inputValue('#case'),'669');
  await page.click('#next');assert.equal(await page.inputValue('#case'),'0');
  await page.selectOption('#zoom','event');
  await page.click('button[data-pick="644"]');
  assert.ok((await page.innerText('#about')).includes('#644'));
  await page.locator('#inspect').screenshot({path:path.join(dir,'replay-preview.png')});
  const pictures=await page.locator('figure img').evaluateAll(async images=>{
    for(const x of images){x.loading='eager';await x.decode()}
    return images.map(x=>x.naturalWidth)
  });
  assert.equal(pictures.length,11);assert.ok(pictures.every(x=>x>800));
  for(const width of [1440,768,390]){
   await page.setViewportSize({width,height:850});
   await page.evaluate(()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r))));
   const dims=await page.evaluate(()=>[document.documentElement.scrollWidth,innerWidth,document.querySelectorAll('#chart polyline').length]);
   assert.ok(dims[0]<=dims[1]+1,JSON.stringify(dims));assert.equal(dims[2],4);
  }
  await page.click('button[data-pick="456"]');await page.selectOption('#zoom','end');
  await page.locator('#inspect').screenshot({path:path.join(dir,'mobile-preview.png')});
  assert.deepEqual(errors,[]);assert.deepEqual(remote,[]);
  const receipt={passed:true,widths:[1440,768,390],files_or_anchors:links.size,images:pictures.length,cases:670,errors,remote};
  fs.writeFileSync(path.join(dir,'offline-ui-check.json'),JSON.stringify(receipt,null,2));console.log(receipt);
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1})
