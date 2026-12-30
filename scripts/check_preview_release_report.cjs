// Headless smoke test for the local report. No HTTP requests are needed.
const {chromium} = require("playwright");
const fs = require("node:fs"), path = require("node:path"), assert = require("node:assert/strict");
const {pathToFileURL,fileURLToPath} = require("node:url");
const dir = path.resolve(__dirname,"../outputs/preview-repair-06");
(async()=>{
 const browser=await chromium.launch({headless:true,channel:"chrome",args:["--disable-background-networking"]});
 try {
  const page=await browser.newPage({viewport:{width:1440,height:960}});
  const errors=[];
  page.on("pageerror",err=>errors.push(String(err)));
  await page.route(/^https?:/,route=>route.abort());
  await page.goto(pathToFileURL(path.join(dir,"report.html")).href);
  await page.waitForFunction(()=>document.querySelectorAll("#values tbody tr").length===3,null,{timeout:10000});
  const links=new Set();
  async function check(){
   for(const url of await page.locator("a[href],img").evaluateAll(xs=>xs.map(x=>x.href||x.src))) links.add(url);
  }
  await check();
  const rows=()=>page.locator("#details tbody tr").count();
  assert.equal(await rows(),292);
  await page.selectOption("#set","dev");
  assert.equal(await rows(),1424);
  await check();
  await page.selectOption("#filter",{label:"退步"});
  assert.equal(await rows(),148);
  await page.fill("#query","281102");
  assert.ok(await rows()>0);
  await page.selectOption("#filter",{label:"全部"});
  await page.fill("#query","#280");
  assert.equal(await rows(),2);
  const options=await page.locator("#pick option").allTextContents();
  assert.ok(options.length>=7);
  for(const name of options){
    await page.selectOption("#pick",name);
    const before=await page.locator("#sample").inputValue();
    await page.click("#next");
    assert.equal(+await page.locator("#sample").inputValue(),+before+1);
    await page.click("#prev");
    assert.equal(await page.locator("#sample").inputValue(),before);
    assert.equal(await page.locator("#chart polyline").count(),3);
    assert.equal(await page.locator("#chart").innerHTML().then(html=>html.includes('NaN')),false);
    await check();
  }
  for(const url of links){
    assert.ok(url.startsWith("file:"));
    assert.ok(fs.existsSync(fileURLToPath(url)),url);
  }
  await page.evaluate(()=>{document.querySelectorAll("details").forEach(el=>el.open=true)});
  assert.ok(await page.evaluate(()=>Array.from(document.images).every(i=>i.complete&&i.naturalWidth>100)));
  for (const width of [1440,400]){
    await page.setViewportSize({width,height:900});
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
  }
  assert.deepEqual(errors,[]);
  const info={passed:true,replays:options.length,links:links.size,browser:browser.version(),widths:[1440,400]};
  fs.writeFileSync(path.join(dir,'browser-check.json'),JSON.stringify(info,null,2));
  console.log(info);
 } finally { await browser.close() }
})().catch(e=>{console.error(e);process.exitCode=1});
