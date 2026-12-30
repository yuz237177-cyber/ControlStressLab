// Headless local test, blocked network. Check all JS predictions against frozen Python results.
const {chromium}=require('playwright');
const path=require('node:path'),fs=require('node:fs'),assert=require('node:assert/strict');
const {pathToFileURL}=require('node:url');
const out=path.resolve(__dirname,'../outputs/log-replay-01');
const core=require('./replay_core.js');
const parse=file=>JSON.parse(fs.readFileSync(file,'utf8'));
const html=fs.readFileSync(path.join(out,'lab.html'),'utf8');
const data=JSON.parse(html.split('<script type="application/json" id="data">')[1].split('</script>')[0]);
function decode(txt) {
  const b=Buffer.from(txt,'base64');
  return Array.from({length:600},(_,k)=>[k/50,k<25?0:.5,b.readDoubleLE(8*k),b.readDoubleLE(8*(k+600))]);
}
function checkAll(){
  const errors={mass_kg:0,sensitivity_mm:0,measurement_rms_mm:0,action_rms_N:0};
  for(const stage of ['fresh','development']){
    const folder=path.join(out,stage),lines=fs.readFileSync(path.join(folder,'pairs.csv'),'utf8').trim().split(/\r?\n/);
    const header=lines.shift().replace(/^\ufeff/,'').split(',');
    let count=0;
    for(const line of lines){
      const a=line.split(','),col=k=>a[header.indexOf(k)],i=Number(col('index')),d=Number(col('delay'));
      if(!data[stage][i]||(stage==='development'&&col('source')!=='C34'))continue;
      const x=decode(data[stage][i][col('source')]),verified=decode(data[stage][i][col('target')]);
      const r=core.compute(x,d,col('target'),data.presets);
      const diff=(k,val)=>Math.abs(val-Number(col(k)));
      errors.mass_kg=Math.max(errors.mass_kg,diff('mass',r.f.mass),diff('low',r.f.lo),diff('high',r.f.hi));
      errors.sensitivity_mm=Math.max(errors.sensitivity_mm,diff('sensitivity_mm',r.score));
      for(const [name,values] of Object.entries(r.modes)){
        const y=core.rms(values.y,verified.map(v=>v[2]))*1000,u=core.rms(values.u,verified.map(v=>v[3]));
        errors.measurement_rms_mm=Math.max(errors.measurement_rms_mm,diff(name+'_mm',y));
        errors.action_rms_N=Math.max(errors.action_rms_N,diff(name+'_N',u));
      }
      count++;
    }
    assert.equal(count,stage==='fresh'?1440:32)
  }
  console.log(errors);
  assert.equal(errors.mass_kg,0);
  assert.ok(errors.sensitivity_mm<1e-5&&errors.measurement_rms_mm<1e-5&&errors.action_rms_N<1e-7);
  return errors;
}
(async()=>{
  const parity=checkAll();
  const auditRoot=path.resolve(out,'../log-compatibility-03');
  const results=parse(path.join(auditRoot,'decisions.json')).decisions;
  const signals=new Map();
  let maxRatioDiff=0;
  function signal(name,d){
    if(!signals.has(name))signals.set(name,core.parse(fs.readFileSync(path.join(auditRoot,'signals',name),'utf8'),d));
    return signals.get(name)
  }
  for(const row of results){
    const r=core.compatibility(signal(row.source,row.delay),signal(row.target,row.delay),row.delay);
    assert.equal(+r.conflict,row.conflict);assert.equal(r.count,row.possible_segments);
    maxRatioDiff=Math.max(maxRatioDiff,Math.abs(r.best-row.best_grid_ratio));
  }
  assert.equal(results.length,960);assert.ok(maxRatioDiff<1e-7);
  console.log('Compatibility on 960 pairs',maxRatioDiff);
  const browser=await chromium.launch({channel:'chrome',headless:true,args:['--disable-background-networking']});
  const errors=[],requests=[];
  try{
    for(const file of [path.join(out,'lab.html'),path.resolve(__dirname,'../examples/log-replay.html')]){
      const page=await browser.newPage({viewport:{width:1440,height:1010},acceptDownloads:true});
      page.on('pageerror',e=>errors.push(e.message));
      await page.route(/^https?:/,r=>{requests.push(r.request().url());return r.abort()});
      await page.goto(pathToFileURL(file).href);
      const full=file.startsWith(out);
      const label=key=>page.locator('#'+key).innerText();
      assert.ok((await label('rms')).includes('89.613'));
      assert.equal(await page.locator('#case option').count(),full?240:14);
      if(full)await page.screenshot({path:path.join(out,'lab-preview.png'),fullPage:true});
      await page.click('[data-example=reverse]');
      assert.ok((await label('rms')).includes('12.182'));
      await page.selectOption('#view','split');
      assert.equal(await page.locator('#plot polyline').count(),3);
      await page.click('#truthToggle');
      assert.equal(await label('rms'),'—');
      await page.click('#truthToggle');
      for(const key of ['custom','nominal','tape','oneway','fit']){
        await page.click('[data-mode="'+key+'"]');
        if(key==='custom'){
          await page.locator('#manual').focus();await page.keyboard.press('Home');
          assert.ok((await label('manualValue')).includes('0.500'));
        }
      }
      await page.click('[data-example=weak]');
      assert.equal(await page.locator('#route option').count(),4);
      await page.click('[data-example=conflict]');
      assert.equal(await label('compatStatus'),'发现矛盾');
      await page.selectOption('#route','match');
      assert.equal(await label('compatStatus'),'未排除同一工况');
      await page.click('[data-example=missedShift]');
      assert.ok((await label('compatLabel')).includes('漏检'));
      await page.click('[data-example=falseAlarm]');
      assert.ok((await label('compatLabel')).includes('误报'));
      if(full)await page.screenshot({path:path.join(out,'compat-preview.png'),fullPage:true});
      await page.click('#compatMethod');
      await page.locator('#compatHelp').waitFor({state:'visible'});
      await page.click('#backLab');
      await page.click('#reset');
      await page.locator('#seek').focus();await page.keyboard.press('Home');await page.click('#plus');
      assert.equal(await label('clock'),'0.02 s');
      await page.click('#minus');
      await page.click('[data-tab=budget]');
      assert.ok((await label('coverage')).includes('106 / 144'));
      if(full)await page.screenshot({path:path.join(out,'budget-preview.png'),fullPage:true});
      await page.selectOption('#broute','PID_aw__PI');
      await page.selectOption('#queueFilter','miss');
      assert.equal(await page.locator('#queue tr').count(),8);
      await page.locator('#queue [data-case="146"]').click();
      assert.ok((await label('rms')).includes('56.997'));
      await page.click('#reset');
      const dl=async button=>{
        const [download]=await Promise.all([page.waitForEvent('download'),page.click(button)]);
        return fs.readFileSync(await download.path());
      };
      const csv=await dl('#sample');
      await page.click('#open');
      assert.equal(await page.inputValue('#importDelay'),'5');
      await page.click('#cancelImport');
      await page.setInputFiles('#file',{name:'source.csv',mimeType:'text/csv',buffer:csv});
      await page.waitForFunction(()=>document.querySelector('#dataset').value==='upload');
      assert.equal(await label('rms'),'—');
      assert.ok(await page.isDisabled('#truthToggle'));
      const exportCSV=await dl('#download');
      assert.equal(exportCSV.toString('utf8').trim().split(/\r?\n/).length,601);
      assert.ok(!exportCSV.toString('utf8').includes('verified'));
      await page.selectOption('#to','PI');
      const target=fs.readFileSync(path.join(out,'fresh/signals/PI-221.csv'),'utf8');
      const badReference=target.split('\n');
      badReference[110]=badReference[110].split(',').map((x,i)=>i===1?'0.1':x).join(',');
      await page.setInputFiles('#pairFile',{name:'misaligned.csv',mimeType:'text/csv',buffer:Buffer.from(badReference.join('\n'))});
      await page.locator('#warning').waitFor({state:'visible',timeout:4000});
      assert.equal(await label('rms'),'—');
      await page.setInputFiles('#pairFile',path.join(out,'fresh/signals/PI-221.csv'));
      await page.waitForFunction(()=>document.querySelector('#rms').textContent.includes('89.613'),null,{timeout:4000});
      assert.ok((await dl('#download')).toString('utf8').includes('verified'));
      await page.selectOption('#to','LADRC');
      assert.equal(await label('rms'),'—');
      await page.setInputFiles('#file',{name:'bad.csv',mimeType:'text/csv',buffer:Buffer.from('malformed')});
      await page.locator('#warning').waitFor({state:'visible',timeout:4000});
      await page.click('#reset');
      await page.click('[data-tab=repeat]');
      assert.ok((await label('raw')).includes('147.886'));
      assert.ok((await label('corrected')).includes('113.065'));
      assert.ok((await label('referenceMean')).includes('115.086'));
      assert.ok((await label('negCount')).includes('6 / 1440'));
      await page.click('#smallest');
      assert.equal(await page.inputValue('#singleIndex'),'207');
      assert.ok((await label('singleBars')).includes('-721.082'));
      if(full)await page.screenshot({path:path.join(out,'repeat-preview.png'),fullPage:true});
      await page.selectOption('#measure','1');
      assert.ok((await label('corrected')).includes('0.06731'));
      await page.selectOption('#firstRun','5');
      assert.equal(await label('pairMode'),'探索组合');
      assert.ok(await page.locator('#secondRun option[value="5"]').evaluate(el=>el.disabled));
      await page.click('#presetPair');
      assert.equal(await label('pairMode'),'预登记组合');
      for(const size of [1440,1024,768,390]){
        await page.setViewportSize({width:size,height:950});
        for(const tab of ['method','budget','repeat','replay']){
          await page.click('[data-tab='+tab+']');
          const width=await page.evaluate(()=>document.documentElement.scrollWidth);
          assert.ok(width<=size+1,tab+' width '+width+' vs '+size)
        }
        if(full&&size===390)await page.screenshot({path:path.join(out,'mobile-preview.png'),fullPage:true})
      }
      await page.close();
    }
    assert.deepEqual(errors,[]);assert.deepEqual(requests,[]);
    fs.writeFileSync(path.join(out,'browser-check.json'),JSON.stringify({passed:true,parity,
      test_pairs:1472,compatibility_pairs:results.length,maxRatioDiff,editions:2,widths:[1440,1024,768,390],network:requests,errors},null,2));
    console.log('Offline UI verified');
  }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
