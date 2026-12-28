'use strict';
const {test}=require('node:test'),assert=require('node:assert/strict');
const C=require('../scripts/curl-import.js'),P=require('../scripts/workspace.js');
const ep='https://service.example/items',parse=s=>C.parse('curl '+s);
test('one inert request, editable repeated and blank rows; preserves encoded plus',()=>{
    const {request:r}=parse("'"+ep+"?tag=lime&tag=blue&empty=&s=C%2B%2B'");
    assert.deepEqual(r.query,[['tag','lime'],['tag','blue'],['empty',''],['s','C++']]);assert.equal(r.method,'GET');
    assert.equal(P.wire(r).url,ep+'?tag=lime&tag=blue&empty=&s=C%2B%2B');
});
test('raw query escaping or valueless flags remain exact instead of normalizing signed bytes',()=>{
    for(const suffix of ['?flag','?q=hello%20world','?x=%2f','?a=~','?=x','?']){
        const {request:r}=parse("'"+ep+suffix+"'");assert.equal(P.wire(r).url,ep+suffix);assert.deepEqual(r.query,[]);
    }
    assert.throws(()=>parse("'"+ep+"?q=%20&access_token=fixture'"),/credentials/);
});
test('literal data, header options and explicit method retain exact wire bytes',()=>{
    const b='{ "id": 9007199254740993, "item": "tea" }';
    const {request:r}=C.parse("curl \\\r\n  --url='"+ep+"' -XPATCH -H'X-Fixture: tea' --json '"+b+"'");
    const w=P.wire(r);assert.equal(w.options.method,'PATCH');assert.equal(w.options.body,b);assert.equal(w.options.headers.get('accept'),'application/json');
    assert.equal(w.options.headers.get('content-type'),'application/json');assert.equal(w.options.headers.get('x-fixture'),'tea');
    assert.equal(P.wire(parse("-H 'Accept: text/plain' --json '{}' "+ep).request).options.headers.get('accept'),'text/plain');
});
test('form default and data-raw literal @ are not file references',()=>{
    for(const f of ['-d','--data','--data-binary','--data-raw']){
        const w=P.wire(parse(f+" 'label=one+two&tag=leaf' "+ep).request);assert.equal(w.options.method,'POST');assert.equal(w.options.body,'label=one+two&tag=leaf');
        assert.equal(w.options.headers.get('content-type'),'application/x-www-form-urlencoded');
    }
    assert.equal(P.wire(parse("--data-raw '@literal' "+ep).request).options.body,'@literal');
});
test('single and double quotes obey literal and continuation rules; no dollar evaluation',()=>{
    assert.equal(parse(`-H "X-Note: escaped\\q" ${ep}`).request.headers[0][1],'escaped\\q');
    assert.equal(parse(`-H 'X-Note: tea'\\''s $price' ${ep}`).request.headers[0][1],"tea's $price");
    for(const q of ['-H "X-A: $NAME"','-H "X-A: `value`"','| other','; other','> output','# command','\nother','-d \$value','-H "unfinished','--url '+ep])assert.throws(()=>parse(ep+' '+q));
});
test('redacted credentials never enter returned draft, notices, saved template or missing-variable errors',()=>{
    const cmd="curl '"+ep+"?api_key=firstfixture' -H 'Authorization: Bearer secondfixture' -H 'X-Api-Key: thirdfixture'";
    const result=C.parse(cmd,['curlSecret1']);assert.doesNotMatch(JSON.stringify(result),/firstfixture|secondfixture|thirdfixture/);
    assert.deepEqual(P.variables(result.request),['curlSecret2','curlSecret3','curlSecret4']);
    assert.doesNotMatch(P.pack([{folder:'Lab',name:'Replay',request:result.request}]),/firstfixture|secondfixture|thirdfixture/);
    assert.throws(()=>P.wire(result.request),/trusted base/);assert.throws(()=>P.wire(result.request,ep),/value/);
    const w=P.wire(result.request,ep,new Map([['curlSecret2','newA'],['curlSecret3','newB'],['curlSecret4','newC']]));
    assert.equal(w.options.headers.get('authorization'),'Bearer newA');assert.equal(w.options.headers.get('x-api-key'),'newB');assert.equal(w.url,ep+'?api_key=newC');
});
test('reject unsupported operations rather than replay a different or partial request',()=>{
    const cases=['--location','--compressed','--insecure','--cookie abc','-u test:fixture','--next '+ep,'--form x=y','--retry 2','--config settings','-d @body','--data-binary @-','--json @doc','-d ""','-d a -d b','-X GET -d a','-X TRACE','-X PATCH -X POST','-H @headers','-H "X-A:"','-H "Cookie: demo"','-H "Host : ignored"','-H "Sec-Fetch-Mode: cors"','-H "X-a: 1" -H "x-A: 2"'];
    for(const c of cases)assert.throws(()=>parse(ep+' '+c),undefined,c);
    for(const u of ['ftp://a.test/x','https://u:p@a.test','https://a.test/#frag','https://a.test/{one,two}','https://a.test/a[1-4]','https://a.test/{{host}}','https://a.test/?a=%7B%7Bfoo%7D%7D'])assert.throws(()=>parse("'"+u+"'"),undefined,u);
    assert.equal(parse("'http://[::1]:3000/ok'").request.url,'http://[::1]:3000/ok');
});
test('reject implicit script, malformed commands, and bodies with declared credential fields',()=>{
    for(const cmd of ['', 'wget '+ep,'curl','curl --header','curl '+ 'x'.repeat(C.limit)])assert.throws(()=>C.parse(cmd));
    for(const c of ["--json '{bad'","--json '{\"arr\":[{\"api_key\":\"demo\"}]}'","--json '{\"row\":{\"password\":\"demo\"},\"row\":{}}'","-d '{\"pass\\u0077ord\":\"demo\"}'","-d 'access%5ftoken=demo'","-H 'Content-Type: application/octet-stream' -d abc"])assert.throws(()=>parse(ep+' '+c),undefined,c);
});

test('adjacent quoted fragments cannot smuggle a workspace reference into the draft',()=>{
    assert.throws(()=>parse(ep+" -H 'X-Label: {''{existing}}'"),/workspace variables/);
});
