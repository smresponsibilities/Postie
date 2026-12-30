'use strict';
const { createServer } = require('node:http');
const { readFile } = require('node:fs/promises');
const { join } = require('node:path');
const assert = require('node:assert/strict');
const { chromium } = require(process.env.PLAYWRIGHT_CORE || 'playwright-core');
const files = {
  '/': 'index.html', '/scripts/script.js': 'scripts/script.js',
  '/scripts/workspace.js': 'scripts/workspace.js', '/scripts/curl-import.js':'scripts/curl-import.js',
  '/styles/workspace.css':'styles/workspace.css',
  '/examples/tea.json':'examples/tea.json',
};
(async () => {
  const hits = [];
  const server = createServer(async (req,res) => {
    const path = new URL(req.url,'http://127.0.0.1').pathname;
    if (path === '/upload') {
      const chunks = [];
      for await (const chunk of req) chunks.push(chunk);
      hits.push({method:req.method,type:req.headers['content-type'],body:Buffer.concat(chunks)});
      res.writeHead(hits.length === 1 ? 422 : 201, {'Content-Type':'application/json'});
      return res.end('{"ok":true}');
    }
    if (!files[path]) return res.writeHead(404).end();
    const type = path === '/' ? 'text/html' : path.endsWith('.js') ? 'text/javascript' : path.endsWith('.json') ? 'application/json' : 'text/css';
    res.writeHead(200,{'Content-Type':type});
    res.end(await readFile(join(__dirname,'..',files[path])));
  });
  await new Promise(resolve => server.listen(0,'127.0.0.1',resolve));
  const base = 'http://127.0.0.1:'+server.address().port;
  let browser;
  try {
    browser = await chromium.launch({executablePath:process.env.CHROMIUM_BIN,chromiumSandbox:true,
      args:['--proxy-server=http://127.0.0.1:1','--proxy-bypass-list=127.0.0.1','--disable-background-networking']});
    const context = await browser.newContext();
    await context.route('**/*', route => route.request().url().startsWith(base+'/') ? route.continue() : route.abort());
    const page = await context.newPage();
    page.on('dialog',d=>d.accept());
    await page.goto(base);
    await page.locator('#method').selectOption('POST');
    await page.locator('#url').fill(base+'/upload');
    await page.locator('#mode').selectOption('multipart');
    assert.equal(await page.locator('#bodyEditor').isVisible(), false);
    await page.locator('#formFields').fill('tag=red\ntag=blue=2\nempty=');
    await page.locator('#fileField').fill('asset');
    const payload = Buffer.from([0,255,13,10,73]);
    await page.locator('#formFiles').setInputFiles({name:'demo.bin',mimeType:'application/octet-stream',buffer:payload});
    await page.locator('#save').click();
    await page.getByText('Multipart drafts cannot be saved.',{exact:false}).waitFor();
    assert.equal(hits.length,0);
    await page.getByLabel('Header key').fill('Content-Type');
    await page.getByLabel('Header value').fill('multipart/form-data');
    await page.locator('#send').click();
    await page.getByText('Remove the Content-Type header for multipart.',{exact:false}).waitFor();
    assert.equal(hits.length,0);
    await page.getByLabel('Header key').fill('');
    await page.getByLabel('Header value').fill('');
    await page.locator('#send').click();
    await page.locator('#status').getByText(/422/).waitFor();
    await page.locator('#send').click();
    await page.locator('#status').getByText(/201/).waitFor();
    assert.equal(hits.length,2);
    for (const hit of hits){
      assert.equal(hit.method,'POST');
      const boundary=hit.type.match(/^multipart\/form-data; boundary=(.+)$/)?.[1];
      assert.ok(boundary);
      const form=await new Response(hit.body,{headers:{'Content-Type':hit.type}}).formData();
      assert.deepEqual(form.getAll('tag'), ['red','blue=2']);
      assert.equal(form.get('empty'),'');
      assert.equal(form.get('asset').name,'demo.bin');
      assert.deepEqual(Buffer.from(await form.get('asset').arrayBuffer()),payload);
    }
    await page.locator('#method').selectOption('GET');
    assert.equal(await page.locator('#multipart').isVisible(),false);
    await page.locator('#send').click();
    await page.locator('#status').getByText(/201/).waitFor();
    assert.equal(hits[2].method,'GET');
    assert.equal(hits[2].body.length,0);
    assert.equal(hits[2].type,undefined);
    await page.locator('#method').selectOption('POST');
    assert.equal(await page.locator('#formFiles').evaluate(el=>el.files.length),1);
    const storage=await page.evaluate(()=>JSON.stringify({session:{...sessionStorage},local:{...localStorage}}));
    for (const fragment of ['blue=2','demo.bin','requestBody','multipart/form-data'])assert.ok(!storage.includes(fragment));
    await page.locator('#new').click();
    assert.equal(await page.locator('#formFields').inputValue(),'');
    assert.equal(await page.locator('#formFiles').evaluate(el=>el.files.length),0);
    console.log('PASS Chromium '+browser.version()+': blocked invalid send/save, exact repeated fields and bytes, 422 retry, no persistence, new-request cleanup');
  } finally {
    await browser?.close();
    await new Promise(resolve=>server.close(resolve));
  }
})().catch(error=>{console.error(error);process.exitCode=1;});
