const test=require('node:test'), assert=require('node:assert/strict'), P=require('../scripts/workspace.js');
const req=(more={})=>({method:'POST',url:'{{baseUrl}}/items',query:[['tag','red'],['tag','blue'],['empty','']],headers:[['Authorization','Bearer {{token}}']],mode:'json',body:'{"name":"{{name}}"}',...more});
const values=new Map([['token','session-only'],['name','A "quote"\nand line']]);
const item=(name='List',extra={})=>P.entry({folder:'Fixtures',name,request:req(extra)});
test('send resolves URL, repeated and empty query rows, auth and safely quoted JSON',()=>{const w=P.wire(req(),'https://example.test/api/',values);
 assert.equal(w.url,'https://example.test/api/items?tag=red&tag=blue&empty=');assert.equal(w.options.headers.get('Authorization'),'Bearer session-only');assert.equal(w.options.headers.get('Content-Type'),'application/json');
 assert.equal(JSON.parse(w.options.body).name,values.get('name'));assert.equal(w.options.redirect,'error');assert.equal(w.options.credentials,'omit');});
test('no missing values, untrusted origins or nonlocal plaintext destinations',()=>{
 for(const [r,base,m,err] of [[req(),'',values,/Select/],[req(),'https://a.test',new Map(),/value/],[req({url:'https://b.test'}),'https://a.test',values,/origin/],
 [req(),'http://a.test',values,/HTTPS/],[req({url:'https://a.test:4000'}),'https://a.test',values,/origin/],
 [req({url:'{{baseUrl}}/x/{{bad name}}'}),'https://a.test',values,/Invalid variable/]])assert.throws(()=>P.wire(r,base,m),err);
 assert.ok(P.wire(req(),'http://127.0.0.1:9000',values));});
test('credentials in URLs are rejected; environment bases allow a path but no fragment/query',()=>{for(const u of ['file:///x','https://name:pass@example.test','https://x.test/p?q=1','https://x.test#one'])assert.throws(()=>P.baseUrl(u));assert.equal(P.baseUrl('https://x.test/api/'),'https://x.test/api');});
test('saving rejects common raw secrets, including decoded keys, nested JSON and headers',()=>{for(const extra of [{url:'https://x.test?a%70i_key=abcd'},{headers:[['Cookie','session=example']]},{body:'{"arr":[{"password":"raw"}]}'},{query:[['access_token','raw']]},{url:'https://a:b@x.test'}])assert.throws(()=>item('x',extra));assert.ok(item('x',{url:'https://x.test?token={{token}}',body:'{"password":"{{token}}"}'}));});
test('raw text/custom content types preserved; empty requests and HEAD have no body',()=>{const w=P.wire(req({headers:[['Content-Type','text/csv']],mode:'text',body:'a,{{name}}'}),'https://x.test',values);assert.equal(w.options.body,'a,'+values.get('name'));assert.equal(w.options.headers.get('Content-Type'),'text/csv');assert.equal(P.wire(req({method:'HEAD'}),'https://x.test',values).options.body,undefined);assert.equal(P.wire(req({body:''}),'https://x.test',values).options.body,undefined);});
test('bad bodies, newline headers, incomplete rows, unsupported methods are not normalized into a send',()=>{for(const extra of [{headers:[['bad key','x']]},{headers:[['key','x\ny']]},{query:[['','v']]},{method:'TRACE'},{body:'{"bad":}'}])assert.throws(()=>P.wire(req(extra),'https://x.test',values));});
test('storage roundtrip projects only template fields, never runtime keys or env values',()=>{const e=item();e.runtimeSecret='session-only';const raw=P.pack([e]);assert.ok(!raw.includes('session-only'));assert.deepEqual(P.unpack(raw),[item()]);assert.deepEqual(P.variables(e.request),['name','token']);});
test('duplicate imports are idempotent; conflicting import is atomic, including case variants',()=>{const base=[item()];assert.deepEqual(P.merge(base,[item()]),base);assert.throws(()=>P.merge(base,[item('Another'),item('list',{body:'{}'})]),/conflict/);assert.deepEqual(base,[item()]);assert.equal(P.merge(base,[item('Another')]).length,2);});
test('reject malformed/oversize/unrecognized imports and duplicate identities',()=>{for(const raw of ['{','{}',P.pack([]).replace('@1','@2'),' '.repeat(P.exportLimit+1),JSON.stringify({format:P.format,requests:[item(),item('list')]}),JSON.stringify({format:P.format,requests:[{name:'partial'}]})])assert.throws(()=>P.unpack(raw));});
test('endpoint variables represent data, not path or query delimiters',()=>{
 const base='https://example.test/api', value='tea/coffee & oat+milk #1? 50%';
 const u=new URL(P.wire(req({url:'{{baseUrl}}/items/{{item}}?search={{item}}&tag=fixed',headers:[],query:[['search','second']],body:''}),base,[['item',value]]).url);
 assert.deepEqual(u.pathname.split('/').map(decodeURIComponent),['','api','items',value]);
 assert.deepEqual([...u.searchParams],[['search',value],['tag','fixed'],['search','second']]);
 assert.equal(u.hash,'');
 for(const item of ['.','..'])assert.throws(()=>P.wire(req({url:'{{baseUrl}}/items/{{item}}',headers:[],query:[],body:''}),base,[['item',item]]),/dot path segment/);
 assert.throws(()=>P.wire(req({url:'https://{{host}}/items',headers:[],query:[],body:''}),base,[['host','example.test']]),/literal host/);
});
test('GET and HEAD do not resolve, validate or save a dormant body; POST still needs its variables',()=>{
 for(const method of ['GET','HEAD']){
    const r=req({method,headers:[],query:[],url:'https://example.test/items',body:'{"name":"{{draft}}"}'});
    assert.deepEqual(P.variables(r),[]);assert.equal(P.wire(r,'',[]).options.body,undefined);
    assert.equal(P.sentFields(r).body,'');assert.notEqual(r.body,'');
    assert.deepEqual(P.variables({...r,method:'POST'}),['draft']);
 }
});

test('formatting response JSON preserves duplicate members, large IDs, exponent spelling and string escapes',()=>{
 const raw=String.raw`{"id":9007199254740993,"rank":1e+20,"id":7,"note":"{,} \" \u003c","nested":[{},[]]}`;
 const view=P.formattedJson(raw);
 assert.ok(view.includes('9007199254740993'));assert.ok(view.includes('1e+20'));assert.equal(view.match(/"id"/g).length,2);
 assert.ok(view.includes(String.raw`"{,} \" \u003c"`));assert.ok(view.includes('\n  "nested": [\n    {},\n    []\n  ]'));
});
test('truncated, large, deeply nested and invalid response previews do not offer formatting',()=>{
 for(const s of ['hello','{"broken":','['.repeat(65)+'0'+']'.repeat(65),'{"x":"'+' '.repeat(256*1024)+'"}'])assert.equal(P.formattedJson(s),null);
 assert.equal(P.formattedJson('{"partial":true}',true),null);
});

test('multipart preserves repeated fields, equals signs and exact file bytes', async () => {
    const f = new File([new Uint8Array([0, 255, 13, 10])], 'pixels.bin');
    const data = P.multipartBody('tag=first\ntag=second=part\nblank=', 'upload[]', [f]);
    assert.deepEqual(data.getAll('tag'), ['first', 'second=part']);
    assert.equal(data.get('blank'), '');
    assert.equal(data.get('upload[]').name, 'pixels.bin');
    assert.deepEqual([...new Uint8Array(await data.get('upload[]').arrayBuffer())], [0, 255, 13, 10]);
});

test('multipart rejects empty, ambiguous and oversized drafts before fetch', () => {
    assert.throws(() => P.multipartBody('', 'file', []), /Add a multipart/);
    assert.throws(() => P.multipartBody('missing equals', 'file', []), /name=value/);
    assert.throws(() => P.multipartBody('field=' + 'é'.repeat(8192), 'file', []), /16 KiB/);
    assert.throws(() => P.multipartBody('x=y\n'.repeat(33), 'file', []), /32 multipart/);
    assert.throws(() => P.multipartBody('', 'bad name', [new File(['x'], 'x')]), /file field/);
    assert.throws(() => P.multipartBody('', 'file', Array(5).fill({size:0})), /four files/);
    assert.throws(() => P.multipartBody('', 'file', [{size:8388609}]), /8 MiB/);
});
