// Offline integration test. Compare the rendered report with the original scores.
'use strict';
const fs = require('node:fs');
const path = require('node:path');
const {pathToFileURL} = require('node:url');
const {createHash} = require('node:crypto');
const assert = require('node:assert/strict');
const {chromium} = require('playwright');

const root = path.resolve(__dirname, '..');
const out = path.join(root, 'outputs', 'log-diagnosis-04');
const html = path.join(root, 'examples', 'log-diagnosis.html');
const summaryFile = path.join(out, 'summary.json');
const summary = JSON.parse(fs.readFileSync(summaryFile, 'utf8').replace(/^\uFEFF/,''));
const digest = file => createHash('sha256').update(fs.readFileSync(file)).digest('hex');
const pairsHash = digest(path.join(out,'pairs.csv'));
const htmlHash = digest(html);
const num = n => n.toLocaleString('zh-CN');
const widths = [1440,1024,768,390];
const methodKeys = ['gated','profile','nominal'];
const errorKeys = {correct:'correct',fp:'false_alarm',fn:'miss',wrong:'wrong_cause'};

function parseCSV(text){
  const [head,...lines] = text.replace(/^\uFEFF/,'').trim().split(/\r?\n/);
  const names = head.split(',');
  return lines.map(line=>{
    const values=line.split(',');
    assert.equal(values.length,names.length);
    return Object.fromEntries(names.map((key,i)=>[key,values[i]]));
  });
}
function dataFile(name){
  const file=path.join(out,name);
  assert.equal(digest(file),summary.files['outputs/log-diagnosis-04/'+name]);
  return parseCSV(fs.readFileSync(file,'utf8'));
}

async function run(){
  const pairs=dataFile('pairs.csv'),groups=dataFile('groups.csv');
  assert.equal(pairs.length,2160);
  assert.equal(groups.length,27);
  assert.deepEqual(summary.methods.map(s=>s.method),methodKeys);
  const abnormal=pairs.filter(r=>r.truth!=='normal').length;
  const browser=await chromium.launch({channel:'chrome',headless:true,args:['--disable-background-networking']});
  const network=[],errors=[],exports=[],layout=[],checks=[];
  const screenshot=path.join(out,'page.png');
  try{
    const context=await browser.newContext({
      viewport:{width:widths[0],height:1000},offline:true,acceptDownloads:true,serviceWorkers:'block'
    });
    const page=await context.newPage();
    page.setDefaultTimeout(5000);
    page.on('pageerror',e=>errors.push(e.message));
    page.on('request',r=>{if(/^https?:/i.test(r.url()))network.push(r.url())});
    await context.route(/^https?:/i,r=>r.abort());
    await page.goto(pathToFileURL(html).href);
    const text=q=>page.locator(q).innerText();
    const click=q=>page.locator(q).click();
    const count=async n=>{
      assert.ok((await text('#rowsLabel')).endsWith('· '+num(n)+' 对'),'Filtered rows != '+n);
      assert.equal(await page.locator('#cases tr').count(),Math.min(8,n));
      assert.equal(await page.locator('#download').isDisabled(),n===0);
      assert.equal(await page.locator('#empty').isVisible(),n===0);
    };
    async function csv(method,expected){
      const [download]=await Promise.all([page.waitForEvent('download'),click('#download')]);
      const rows=parseCSV(fs.readFileSync(await download.path(),'utf8'));
      assert.equal(rows.length,expected.length);
      const ids=new Set(expected.map(r=>r.target));
      for(const row of rows){
        assert.equal(row.selected_method,method);
        assert.equal(row.verdict,row[method]);
        assert.ok(ids.delete(row.target));
      }
      assert.equal(ids.size,0);
      exports.push({method,rows:rows.length,name:download.suggestedFilename()});
    }
    assert.equal(await text('#digest'),pairsHash);
    await count(pairs.length);
    await page.screenshot({path:screenshot,fullPage:true});
    for(const s of summary.methods){
      const m=s.method,button='[data-method="'+m+'"]';
      await click(button);
      assert.equal(await page.getAttribute(button,'aria-pressed'),'true');
      await click('#reset');
      await count(pairs.length);
      assert.equal(await text('#macro'),(s.balanced_accuracy*100).toFixed(2)+'%');
      assert.equal(await text('#detected'),num(abnormal-s.miss)+' / '+num(abnormal));
      assert.equal(await page.locator('#matrix button').count(),25);
      const byStage=groups.filter(r=>r.method===m);
      const shown=await page.locator('#groups button').evaluateAll(elements=>elements.map(b=>({
        stage:b.dataset.stage,pct:b.querySelector('b').textContent,
        counts:[...b.children].slice(2).map(el=>Number(el.textContent))
      })));
      assert.deepEqual(shown,byStage.map(r=>({stage:r.stage,pct:(100*(r.correct/r.n)).toFixed(1)+'%',
                               counts:[+r.false_alarm,+r.miss,+r.wrong_cause]})));
      for(const mode of ['percent','counts']){
        await click('#'+mode);
        const values=await page.locator('#matrix button').evaluateAll(elements=>elements.map(b=>({
          t:b.dataset.truth,p:b.dataset.pred,value:b.firstChild.textContent,disabled:b.disabled
        })));
        for(const v of values){
          const n=s.confusion[v.t][v.p],total=Object.values(s.confusion[v.t]).reduce((x,y)=>x+y,0);
          assert.equal(v.value,mode==='percent'?((n/total)*100).toFixed(1)+'%':String(n));
          assert.equal(v.disabled,n===0);
        }
      }
      const e=pairs.find(r=>r.truth!==r[m]);
      const predicted=e[m],truth=e.truth;
      await click('[data-truth="'+truth+'"][data-pred="'+predicted+'"]');
      await count(s.confusion[truth][predicted]);
      const expected=pairs.filter(r=>r.truth===truth&&r[m]===predicted);
      await csv(m,expected);
      await click('#activeCell');
      await count(pairs.length);
      for(const [kind,key] of Object.entries(errorKeys)){
        await click('[data-kind="'+kind+'"]');
        await count(s[key]);
      }
      await click('#reset');
      for(const group of byStage){
        await click('[data-stage="'+group.stage+'"]');
        await count(+group.n);
      }
      await page.selectOption('#stage','normal');
      await page.fill('#caseIndex','#000');
      await count(1);
      const normal=pairs.find(r=>r.index==='0'&&r.stage==='normal');
      assert.ok((await text('#recordInfo')).includes(normal.source+' → '+normal.target));
      const fits=await page.locator('#fits b').allTextContents();
      assert.deepEqual(fits,['normal','bias','delay','load','friction'].map(k=>Number(normal[k+'_mm']).toFixed(4)));
      await click('#reset');
      await count(pairs.length);
      assert.equal(await page.inputValue('#stage'),'all');
      assert.equal(await page.inputValue('#kind'),'all');
      assert.equal(await page.inputValue('#caseIndex'),'');
      checks.push({method:m,balanced_accuracy:s.balanced_accuracy,correct:s.correct,miss:s.miss,
                   false_alarm:s.false_alarm,wrong_cause:s.wrong_cause});
    }
    await click('[data-method=gated]');
    await csv('gated',pairs);
    await click('#nextPage');
    await click('#nextCase');
    assert.match(await text('#chosenLabel'),/^#001/);
    await click('#prevCase');
    await click('#prevPage');
    assert.match(await text('#chosenLabel'),/^#000/);
    for(const width of widths){
      await page.setViewportSize({width,height:1000});
      const actual=await page.evaluate(()=>({
        width:innerWidth,scrollWidth:document.documentElement.scrollWidth,
        overflow:[...document.querySelectorAll('.matrix,.cell,.group,.segment,.stat,.fit')].filter(
          el=>el.scrollWidth>el.clientWidth+2).map(el=>el.className)
      }));
      assert.equal(actual.width,width);
      assert.ok(actual.scrollWidth<=width+1,JSON.stringify(actual));
      assert.deepEqual(actual.overflow,[],JSON.stringify(actual));
      layout.push(actual);
    }
    assert.deepEqual(network,[]);
    assert.deepEqual(errors,[]);
    assert.equal(htmlHash,digest(html));
    const receipt={passed:true,html_sha256:htmlHash,pairs_sha256:pairsHash,summary_sha256:digest(summaryFile),
                   page_sha256:digest(screenshot),browser:browser.version(),offline:true,width:widths[0],widths,
                   layout,methods:checks,pairs:pairs.length,groups:groups.length,confusion_cells:75,
                   exports,network,errors};
    fs.writeFileSync(path.join(out,'browser-check.json'),JSON.stringify(receipt,null,2)+'\n','utf8');
    console.log('Offline report passed',htmlHash,checks.length,'methods',widths,'widths');
  }finally{
    await browser.close();
  }
}
run().catch(e=>{console.error(e);process.exitCode=1});
