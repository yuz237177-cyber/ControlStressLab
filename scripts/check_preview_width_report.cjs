// Offline UI smoke test. Disallow HTTP and verify all locally linked artifacts.
const {chromium}=require('playwright');
const path=require('node:path'),fs=require('node:fs'),assert=require('node:assert/strict');
const {pathToFileURL,fileURLToPath}=require('node:url');
const root=path.resolve(__dirname,'../outputs/preview-repair-07');
(async()=>{
 const browser=await chromium.launch({headless:true,channel:'chrome',args:['--disable-background-networking']});
 try{
  const page=await browser.newPage({viewport:{width:1440,height:970}});
  const errors=[],urls=new Set();
  page.on('pageerror',e=>errors.push(String(e)));
  await page.route(/^https?:/,r=>r.abort());
  await page.goto(pathToFileURL(path.join(root,'report.html')).href);
  assert.deepEqual(errors,[]);
  const links=async()=>{for(const u of await page.locator('a[href],img').evaluateAll(a=>a.map(t=>t.href||t.src)))urls.add(u)};
  const rows=()=>page.locator('#details tbody tr').count();
  assert.equal(await rows(),324);await links();
  await page.screenshot({path:path.join(root,'report-preview.png')});
  const gallery=await browser.newPage({viewport:{width:1100,height:900},deviceScaleFactor:.85});
  await gallery.route(/^https?:/,r=>r.abort());
  await gallery.goto(pathToFileURL(path.join(root,'report.html')).href);
  await gallery.locator('#gallery').screenshot({path:path.join(root,'gallery-preview.png')});
  await gallery.close();
  for(const [label,n] of [['退步',31],['修复',2],['C34 未通过',4],['持平',242],['触发切换',82],['全部',324]]){
   await page.selectOption('#filter',{label});assert.equal(await rows(),n);
  }
  await page.fill('#query','#275');assert.equal(await rows(),1);
  await page.fill('#query','311201');assert.equal(await rows(),12);
  await page.fill('#query','');await page.selectOption('#set','dev');assert.equal(await rows(),1716);await links();
  await page.selectOption('#filter',{label:'退步'});assert.equal(await rows(),94);
  const items=await page.locator('#pick option').allTextContents();
  assert.equal(items.length,18);
  for(const v of items){
   await page.selectOption('#pick',v);await links();
   const before=+await page.inputValue('#sample');
   await page.click('#next');assert.equal(+await page.inputValue('#sample'),before+1);
   await page.click('#prev');assert.equal(+await page.inputValue('#sample'),before);
   assert.equal(await page.locator('#plot polyline').count(),v.endsWith('#185')?4:2);
   assert.ok(!(await page.innerHTML('#plot')).includes('NaN'));
  }
  for(const signal of ['alpha','applied_N','signed_residual_mm','estimated_force_N','error_mm']){
   await page.selectOption('#signal',signal);
   assert.ok(!(await page.innerHTML('#plot')).includes('NaN'));
  }
  await page.selectOption('#pick','第七组 #275');
  await page.locator('#plot svg').click({position:{x:154,y:57}});
  assert.notEqual(+await page.inputValue('#sample'),372);
  for(const u of urls){
   assert.ok(u.startsWith('file:'));
   assert.ok(fs.existsSync(fileURLToPath(u)),u);
  }
  assert.ok(await page.evaluate(()=>[...document.images].every(i=>i.complete&&i.naturalWidth>100)));
  await page.evaluate(()=>{for(const el of document.querySelectorAll('details'))el.open=true});
  for(const width of [1440,400]){
   await page.setViewportSize({width,height:900});
   assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
  }
  assert.deepEqual(errors,[]);
  const data={passed:true,browser:browser.version(),widths:[1440,400],links:urls.size,replays:items.length};
  fs.writeFileSync(path.join(root,'browser-check.json'),JSON.stringify(data,null,2));
  console.log(data);
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
