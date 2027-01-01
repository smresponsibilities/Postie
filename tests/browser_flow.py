"""Real browsers against a local fixture. No external APIs, user profiles or credentials."""
import json
import os
import tempfile
import threading
import time
import unittest
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.firefox.service import Service
from selenium.webdriver.chrome.service import Service as ChromeService
from selenium.webdriver.support.ui import Select, WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

ROOT = Path(__file__).resolve().parents[1]


class Fixture(SimpleHTTPRequestHandler):
    hits = []
    sample_hits = []
    def log_message(self, *args):
        pass

    def respond(self, body, status=200):
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_POST(self):
        payload = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        if self.path == '/multipart-check':
            Fixture.hits.append((self.path, self.headers.get('Content-Type'), payload))
            return self.respond(b'{"received":true}', 422 if len(Fixture.hits) == 1 else 201)
        Fixture.hits.append((self.path, self.headers.get("Authorization"), payload.decode()))
        if self.path == '/validate-paste':
            if Fixture.hits[-1][2] == '{"valid":true}':
                return self.respond(b'{ "id":9007199254740993, "ok":true }',201)
            return self.respond(b'{ "problem":"quantity", "line":9007199254740993 }',422)
        self.respond(b'{"id":7,"result":"created"}', 201)

    def do_HEAD(self):
        if urlsplit(self.path).path == '/head-check':
            Fixture.hits.append((self.path, '', self.headers.get('Content-Length')))
            self.send_response(204)
            self.end_headers()
        else:
            super().do_HEAD()

    def do_GET(self):
        path = urlsplit(self.path).path
        if path in ("/examples/tea.json", "/examples/missing-tea.json"):
            Fixture.sample_hits.append(path)
            if path == "/examples/tea.json":
                return self.respond((ROOT/"examples"/"tea.json").read_bytes())
            return self.respond(b'{"missing":true}',404)
        if path in ("/slow", "/retry", "/large"):
            Fixture.hits.append((path, "", ""))
            if path == "/slow":
                time.sleep(1.1)
            self.respond(b'x' * (2 * 1024 * 1024 + 1) if path == "/large" else b'{"ok":true}')
        else:
            super().do_GET()


class Workbench(unittest.TestCase):
    @classmethod
    def setUpClass(c):
        c.tmp = tempfile.TemporaryDirectory()
        c.server = ThreadingHTTPServer(("127.0.0.1", 0), partial(Fixture, directory=ROOT))
        threading.Thread(target=c.server.serve_forever, daemon=True).start()
        c.base = f"http://127.0.0.1:{c.server.server_port}"
        browser = os.getenv("POSTIE_BROWSER", "firefox")
        if browser == "chrome":
            opts = webdriver.ChromeOptions()
            opts.binary_location = os.environ["CHROME_BIN"]
            for arg in ["--headless", "--disable-dev-shm-usage", "--disable-background-networking",
                        "--disable-component-update", "--no-first-run", "--proxy-server=http://127.0.0.1:1",
                        "--proxy-bypass-list=localhost;127.0.0.1"]:
                opts.add_argument(arg)
            if os.getenv("POSTIE_TEST_NO_SANDBOX") == "1":
                opts.add_argument("--no-sandbox")
            opts.set_capability("unhandledPromptBehavior", "accept")
            opts.add_experimental_option("prefs", {"download.default_directory": c.tmp.name,
                                           "download.prompt_for_download": False})
            c.driver = webdriver.Chrome(options=opts, service=ChromeService(os.environ["CHROMEDRIVER"]))
            c.driver.execute_cdp_cmd("Browser.setDownloadBehavior", {"behavior":"allow", "downloadPath":c.tmp.name})
        elif browser == "firefox":
            opts = webdriver.FirefoxOptions()
            opts.add_argument("-headless")
            if os.getenv("FIREFOX_BIN"):
                opts.binary_location = os.environ["FIREFOX_BIN"]
            for k,v in {"browser.download.folderList":2,"browser.download.dir":c.tmp.name,
                        "browser.helperApps.neverAsk.saveToDisk":"application/json",
                        "browser.download.always_ask_before_handling_new_types":False,
                        "network.proxy.type":1,"network.proxy.http":"127.0.0.1","network.proxy.http_port":1,
                        "network.proxy.ssl":"127.0.0.1","network.proxy.ssl_port":1,"network.proxy.no_proxies_on":"localhost,127.0.0.1",
                        "dom.disable_beforeunload":True}.items():
                opts.set_preference(k,v)
            c.driver = webdriver.Firefox(options=opts, service=Service(os.environ["GECKODRIVER"]))
        else:
            raise ValueError("Unknown POSTIE_BROWSER")
        print(browser, c.driver.capabilities["browserVersion"])
        c.driver.set_window_size(1280, 900)

    @classmethod
    def tearDownClass(c):
        c.driver.quit()
        c.server.shutdown()
        c.server.server_close()
        c.tmp.cleanup()

    def setUp(self):
        self.driver.get(self.base)
        self.driver.execute_script("localStorage.clear(); sessionStorage.clear()")
        self.driver.refresh()
        Fixture.hits.clear()
        Fixture.sample_hits.clear()

    def el(self, key):
        return self.driver.find_element(By.ID, key)

    def fill(self, key, val):
        field=self.el(key)
        field.clear()
        if val:
            field.send_keys(val)

    def msg(self, text, key="notice"):
        WebDriverWait(self.driver, 5).until(lambda d: text.lower() in self.el(key).text.lower())

    def choose(self, key, val):
        Select(self.el(key)).select_by_value(val)

    def paste(self, command):
        if not self.el('curlImport').get_property('open'):
            self.el('curlImport').find_element(By.TAG_NAME,'summary').click()
        self.fill('curlSource',command)

    def test_reset_form_discards_only_the_draft_after_confirmation(self):
        old=json.dumps(dict(method="GET",url=self.base+"/retry"))
        self.driver.execute_script("localStorage.setItem('currentState',arguments[0])",old)
        self.driver.refresh()
        self.el('loadSample').click()
        self.fill('name','Tea'); self.el('save').click(); self.msg('Saved')
        self.el('send').click(); self.msg('200','status')
        stored="return [localStorage.getItem('requestHistory'),localStorage.getItem('postie.collections.1')]"
        before=self.driver.execute_script(stored)
        self.assertTrue(all(before))
        self.choose('method','POST'); self.choose('mode','text'); self.fill('body','leaf')
        for group,button in [('query','addQuery'),('headers','addHeader')]:
            self.el(button).click()
            fields=self.el(group).find_elements(By.TAG_NAME,'input')
            self.assertEqual(len(fields),4)
            for field,value in zip(fields,['first','one','second','two']):
                field.send_keys(value)

        self.el('resetFormBtn').click()
        WebDriverWait(self.driver,3).until(EC.alert_is_present()).dismiss()
        self.assertEqual(self.el('url').get_property('value'),self.base+'/examples/tea.json')
        self.assertEqual(self.el('body').get_property('value'),'leaf')
        self.assertEqual(self.driver.execute_script("return localStorage.getItem('currentState')"),old)

        self.el('resetFormBtn').click()
        WebDriverWait(self.driver,3).until(EC.alert_is_present()).accept()
        self.msg('form reset')
        self.assertEqual(self.driver.switch_to.active_element,self.el('url'))
        self.assertEqual(self.el('method').get_property('value'),'GET')
        for field in ['url','body','name']:
            self.assertEqual(self.el(field).get_property('value'),'')
        for group in ['query','headers']:
            self.assertEqual(self.el(group).get_property('childElementCount'),0)
        self.assertFalse(self.el('body').is_enabled())
        self.assertFalse(self.el('remove').is_displayed())
        self.assertNotIn('Recover previous draft',self.driver.find_element(By.TAG_NAME,'body').text)
        self.driver.refresh()
        self.assertIsNone(self.driver.execute_script("return localStorage.getItem('currentState')"))
        self.assertEqual(self.driver.execute_script(stored),before)
        self.assertEqual(Fixture.sample_hits,['/examples/tea.json'])

    def test_sample_get_works_with_keyboard_and_narrow_layout(self):
        from selenium.webdriver.common.keys import Keys
        self.driver.set_window_size(390,800)
        try:
            self.el('loadSample').send_keys(Keys.ENTER)
            self.msg('sample loaded, not sent')
            self.assertEqual(Fixture.sample_hits, [])
            self.assertEqual(self.driver.switch_to.active_element, self.el('url'))
            self.assertEqual(self.el('url').get_property('value'), self.base+'/examples/tea.json')
            self.el('send').click()
            self.msg('200','status'); self.msg('mint-oolong-local-demo','response')
            self.fill('url',self.base+'/examples/missing-tea.json'); self.el('send').click(); self.msg('404','status')
            self.fill('url',self.base+'/examples/tea.json'); self.el('send').click(); self.msg('200','status')
            self.assertEqual(Fixture.sample_hits, ['/examples/tea.json','/examples/missing-tea.json','/examples/tea.json'])
            self.assertLessEqual(self.driver.execute_script('return document.documentElement.scrollWidth'), self.driver.execute_script('return innerWidth'))
        finally:
            self.driver.set_window_size(1280,900)

    def test_multipart_sends_exact_binary_only_on_explicit_retry(self):
        from email.parser import BytesParser
        from email.policy import default
        file = Path(self.tmp.name)/'postie-test.bin'
        expected = bytes([0,255,13,10,73]); file.write_bytes(expected)
        self.choose('method','POST'); self.fill('url',self.base+'/multipart-check')
        self.choose('mode','multipart')
        self.fill('formFields','tag=red\ntag=blue=2\nempty='); self.fill('fileField','asset')
        self.el('formFiles').send_keys(str(file))
        self.el('save').click(); self.msg('Multipart drafts cannot be saved')
        head = self.el('headers').find_elements(By.TAG_NAME,'input')
        head[0].send_keys('Content-Type'); head[1].send_keys('multipart/form-data')
        self.el('send').click(); self.msg('Remove the Content-Type header')
        self.assertEqual(Fixture.hits,[])
        head[0].clear(); head[1].clear()
        self.el('send').click(); self.msg('422','status')
        self.el('send').click(); self.msg('201','status')
        self.assertEqual(len(Fixture.hits),2)
        for _, content_type, payload in Fixture.hits:
            mime = BytesParser(policy=default).parsebytes(('Content-Type: '+content_type+'\r\n\r\n').encode()+payload)
            self.assertTrue(mime.is_multipart())
            parts = list(mime.iter_parts())
            self.assertEqual([p.get_param('name',header='content-disposition') for p in parts],['tag','tag','empty','asset'])
            self.assertEqual([p.get_payload(decode=True) for p in parts],[b'red',b'blue=2',b'',expected])
            self.assertEqual(parts[-1].get_filename(),file.name)
        stored=self.driver.execute_script('return JSON.stringify([localStorage,sessionStorage])')
        for fragment in ('blue=2',file.name,'multipart/form-data'): self.assertNotIn(fragment,stored)
        self.el('new').click()
        WebDriverWait(self.driver,3).until(EC.alert_is_present()).accept()
        self.assertEqual(self.el('formFields').get_property('value'),'')
        self.assertEqual(self.driver.execute_script("return document.getElementById('formFiles').files.length"),0)

    def test_old_hosted_history_is_visible_without_resaving_full_history(self):
        old = {'method':'GET','url':self.base+'/legacy-secret-path','status':200,'requestBody':'old draft','responseBody':'legacy body','time':'2 ms','timestamp':'2026-01-01'}
        self.driver.execute_script("localStorage.setItem('postie:requestHistory', arguments[0])",json.dumps([old]))
        self.el('loadSample').click(); self.el('send').click(); self.msg('200','status')
        modern = json.loads(self.driver.execute_script("return localStorage.getItem('requestHistory')"))
        self.assertEqual(modern[0]['url'],self.base)
        self.assertNotIn('responseBody',modern[0])
        self.driver.get(self.base+'/history.html')
        self.fill('search','legacy-secret-path')
        self.el('list').find_element(By.TAG_NAME,'summary').click()
        self.assertIn('legacy body',self.el('list').text)
        self.el('list').find_element(By.XPATH,".//button[.='Delete']").click()
        self.assertEqual(json.loads(self.driver.execute_script("return localStorage.getItem('postie:requestHistory')")),[])
        self.assertEqual(json.loads(self.driver.execute_script("return localStorage.getItem('requestHistory')")),modern)

    def test_curl_import_edit_send_and_reopen_without_persisting_credentials(self):
        body='{ "id": 9007199254740993, "label": "tea" }'
        cmd=f"curl '{self.base}/items?tag=tea&tag=leaf' -H 'Authorization: Bearer discarded-fixture-value' --json '{body}'"
        self.paste(cmd); self.el('readCurl').click(); self.msg('unsaved draft')
        self.assertEqual(self.el('curlSource').get_property('value'),'')
        self.assertEqual(self.el('body').get_property('value'),body)
        self.assertEqual(self.el('method').get_property('value'),'POST')
        self.assertEqual(self.driver.switch_to.active_element,self.el('url'))
        self.assertEqual(Fixture.hits,[])
        self.assertNotIn('discarded-fixture-value',self.el('notice').text)
        second=self.el('query').find_elements(By.TAG_NAME,'input')[3]
        second.clear(); second.send_keys('mint & lime')
        self.fill('name','Pasted example'); self.el('save').click(); self.msg('Saved')
        self.el('send').click(); self.msg('Not sent','status')
        self.fill('envName','Fixture'); self.fill('base',self.base); self.el('applyEnv').click()
        secret=self.el('vars').find_element(By.TAG_NAME,'input')
        self.assertEqual(secret.get_property('value'),'')
        secret.send_keys('fresh-fixture-value')
        self.assertEqual(Fixture.hits,[])
        self.el('send').click(); self.msg('201','status')
        self.assertEqual(Fixture.hits,[('/items?tag=tea&tag=mint+%26+lime','Bearer fresh-fixture-value',body)])
        storage=self.driver.execute_script("return JSON.stringify([localStorage,sessionStorage])")
        self.assertNotIn('discarded-fixture-value',storage);self.assertNotIn('fresh-fixture-value',storage)
        self.driver.refresh(); self.el('library').find_element(By.TAG_NAME,'button').click()
        self.assertEqual(self.el('body').get_property('value'),body)
        self.el('environment').find_element(By.TAG_NAME,'summary').click()
        self.choose('env','Fixture')
        self.assertEqual(self.el('vars').find_element(By.TAG_NAME,'input').get_property('value'),'')
        self.el('send').click();self.msg('Not sent','status');self.assertEqual(len(Fixture.hits),1)

    def test_curl_invalid_cancel_and_retry_preserve_original_draft(self):
        self.fill('url',self.base+'/original'); self.fill('name','Unsaved work')
        self.paste(f"curl '{self.base}/retry' --location")
        self.el('readCurl').click();self.msg('unsupported','curlError')
        self.assertEqual(self.el('name').get_property('value'),'Unsaved work')
        self.assertEqual(self.el('url').get_property('value'),self.base+'/original')
        self.paste(f"curl '{self.base}/retry'")
        self.el('readCurl').click();WebDriverWait(self.driver,3).until(EC.alert_is_present()).dismiss()
        self.assertEqual(self.el('name').get_property('value'),'Unsaved work')
        self.el('discardCurl').click();self.assertEqual(self.el('curlSource').get_property('value'),'')
        self.paste(f"curl '{self.base}/retry'")
        self.el('readCurl').click();WebDriverWait(self.driver,3).until(EC.alert_is_present()).accept()
        self.msg('unsaved draft')
        self.assertEqual(Fixture.hits,[]); self.assertEqual(self.el('name').get_property('value'),'')
        self.el('send').click();self.msg('200','status');self.assertEqual([h[0] for h in Fixture.hits],['/retry'])

    def test_error_response_original_text_copy_fallback_and_recovery(self):
        self.paste(f"curl '{self.base}/validate-paste' --json '{{}}'")
        self.el('readCurl').click();self.el('send').click();self.msg('422','status')
        self.assertIn('9007199254740993',self.el('response').text)
        self.el('responseView').click()
        raw='{ "problem":"quantity", "line":9007199254740993 }'
        self.assertEqual(self.el('response').get_property('textContent'),raw)
        self.el('responseView').click()
        # Deliberately exercise the denied-clipboard fallback in the real browser.
        self.driver.execute_script("Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText:async()=>{throw Error('denied')}}})")
        self.el('copyResponse').click();self.msg('selected')
        self.assertEqual(self.driver.execute_script("return getSelection().toString()"),raw)
        self.fill('body','{"valid":true}');self.el('send').click();self.msg('201','status')
        self.assertNotIn('quantity',self.el('response').text)
        self.assertIn('9007199254740993',self.el('response').text)
        self.el('responseView').click()
        self.assertEqual(self.el('response').get_property('textContent'),'{ "id":9007199254740993, "ok":true }')
        self.assertEqual(len(Fixture.hits),2)
        self.assertNotIn('9007199254740993',self.driver.execute_script("return JSON.stringify(localStorage)"))

    def test_endpoint_variable_values_remain_single_components(self):
        from urllib.parse import parse_qsl, unquote
        self.el('environment').find_element(By.TAG_NAME, 'summary').click()
        self.fill('envName','Lab'); self.fill('base',self.base); self.el('applyEnv').click()
        self.choose('method','POST')
        self.fill('url','{{baseUrl}}/items/{{item}}?search={{item}}&tag=alpha&tag=beta')
        value='tea/coffee & oat+milk #1? 50%'
        self.el('vars').find_element(By.TAG_NAME, 'input').send_keys(value)
        self.el('send').click(); self.msg('201','status')
        self.assertEqual(len(Fixture.hits),1)
        sent=urlsplit(Fixture.hits[0][0])
        self.assertEqual([unquote(s) for s in sent.path.split('/')],['','items',value])
        self.assertEqual(parse_qsl(sent.query),[('search',value),('tag','alpha'),('tag','beta')])

    def test_method_switch_ignores_inactive_body_and_recovers_it(self):
        self.fill('url',self.base+'/retry'); self.choose('method','POST')
        self.fill('body','{"label":"{{label}}"}')
        self.choose('method','GET'); self.el('send').click()
        self.msg('200','status')
        self.assertEqual(self.el('vars').find_elements(By.TAG_NAME,'input'),[])
        self.assertFalse(self.el('body').is_enabled())
        self.fill('name','Read without payload'); self.el('save').click(); self.msg('Saved')
        saved=self.driver.execute_script("return JSON.parse(localStorage.getItem('postie.collections.1')).requests[0].request")
        self.assertEqual(saved['body'],'')
        self.choose('method','HEAD'); self.assertFalse(self.el('mode').is_enabled())
        self.fill('url',self.base+'/head-check'); self.el('send').click(); self.msg('204','status')
        self.assertEqual(self.el('response').text,'')
        self.assertIn(Fixture.hits[-1][2],(None,'0'))
        self.choose('method','POST'); self.assertTrue(self.el('body').is_enabled())
        self.assertEqual(self.el('body').get_attribute('value'),'{"label":"{{label}}"}')
        self.el('send').click(); self.msg('Not sent','status')
        self.assertEqual([h[0] for h in Fixture.hits],['/retry','/head-check'])

    def test_edit_during_request_marks_the_previous_response_until_resend(self):
        self.fill('url',self.base+'/slow'); self.el('send').click()
        WebDriverWait(self.driver,5).until(lambda _: bool(Fixture.hits))
        self.fill('url',self.base+'/retry')
        self.msg('200','status')
        self.assertIn('previous request',self.el('responseContext').text.lower())
        self.assertIn('GET',self.el('responseContext').text)
        self.assertIn(self.base,self.el('responseContext').text)
        self.assertEqual([h[0] for h in Fixture.hits],['/slow'])
        self.el('send').click(); self.msg('200','status')
        self.assertNotIn('previous request',self.el('responseContext').text.lower())
        self.assertEqual([h[0] for h in Fixture.hits],['/slow','/retry'])
        self.fill('name','Rename only')
        self.assertNotIn('previous request',self.el('responseContext').text.lower())
        self.el('query').find_elements(By.TAG_NAME,'input')[0].send_keys('revision')
        self.assertIn('previous request',self.el('responseContext').text.lower())

    def test_keyboard_library_open_and_row_removal_keep_focus(self):
        from selenium.webdriver.common.keys import Keys
        self.fill('url',self.base+'/retry'); self.fill('name','Keyboard entry')
        self.el('save').click(); self.msg('Saved')
        self.el('new').click()
        library_button=self.el('library').find_element(By.TAG_NAME,'button')
        library_button.send_keys(Keys.ENTER)
        self.assertEqual(self.driver.switch_to.active_element,self.el('url'))
        self.el('addHeader').send_keys(Keys.ENTER)
        rows=self.el('headers').find_elements(By.CLASS_NAME,'row')
        self.assertEqual(self.driver.switch_to.active_element,rows[1].find_element(By.TAG_NAME,'input'))
        rows[0].find_element(By.TAG_NAME,'button').send_keys(Keys.ENTER)
        self.assertEqual(self.driver.switch_to.active_element,rows[1].find_element(By.TAG_NAME,'input'))
        rows[1].find_element(By.TAG_NAME,'button').send_keys(Keys.ENTER)
        self.assertEqual(self.driver.switch_to.active_element,self.el('addHeader'))
        self.assertEqual(Fixture.hits,[])

    def test_template_env_save_send_restore_and_export(self):
        self.el("environment").find_element(By.TAG_NAME,"summary").click()
        self.fill("envName","Local"); self.fill("base",self.base); self.el("applyEnv").click()
        self.choose("method","POST"); self.fill("url","{{baseUrl}}/items"); self.fill("name","Create sample")
        for key,value,section in [("page","1","query"),("Authorization","Bearer {{token}}","headers")]:
            inputs=self.el(section).find_elements(By.TAG_NAME,"input");inputs[0].send_keys(key);inputs[1].send_keys(value)
        self.fill("body",'{"title":"{{title}}"}')
        self.el("save").click(); self.msg("Saved My requests / Create sample")
        self.el("send").click();self.msg("Not sent","status");self.assertEqual(Fixture.hits,[])
        def assign(k,val):
            self.el("vars").find_element(By.XPATH,".//label[starts-with(normalize-space(.),'"+k+" ')]/input").send_keys(val)
        assign("token","fixture-private-value"); assign("title",'An "item"')
        self.el("send").click();self.msg("201","status")
        self.assertEqual(Fixture.hits,[("/items?page=1","Bearer fixture-private-value",'{"title":"An \\"item\\""}')])
        state=self.driver.execute_script("return JSON.stringify(localStorage)")
        self.assertNotIn("fixture-private-value",state);self.assertNotIn("created",state);self.assertNotIn("An ",state)
        self.el("export").click()
        path=Path(self.tmp.name)/"postie-collections.json"
        WebDriverWait(self.driver,5).until(lambda _:path.is_file() and bool(path.read_bytes()))
        raw=path.read_text();self.assertNotIn("fixture-private-value",raw); self.assertIn("{{token}}",raw)
        self.driver.refresh();self.el("library").find_element(By.TAG_NAME,"button").click()
        self.assertEqual(self.el("url").get_attribute("value"),"{{baseUrl}}/items")
        self.el("environment").find_element(By.TAG_NAME,"summary").click()
        self.choose("env","Local");self.assertTrue(all(i.get_attribute("value")=="" for i in self.el("vars").find_elements(By.TAG_NAME,"input")))
        self.el("send").click();self.msg("Not sent","status");self.assertEqual(len(Fixture.hits),1)
        self.el("import").send_keys(str(path));self.msg("Already present")
        self.el("remove").click();self.driver.switch_to.alert.accept();self.msg("Request removed")
        self.el("import").send_keys(str(path));WebDriverWait(self.driver,3).until(EC.alert_is_present()).accept()
        self.msg("Imported 1");self.assertEqual(len(self.el("library").find_elements(By.TAG_NAME,"button")),1)
        self.assertEqual(len(Fixture.hits),1)
        self.driver.get(self.base+"/history.html");self.assertNotIn("fixture-private-value",self.el("list").text)
        self.el("list").find_element(By.TAG_NAME,"button").click();self.assertEqual(self.el("name").get_attribute("value"),"Create sample");self.assertEqual(len(Fixture.hits),1)

    def test_environment_switch_and_wrong_destination_fail_closed(self):
        self.el("environment").find_element(By.TAG_NAME,"summary").click()
        self.fill("envName","Development");self.fill("base",self.base);self.el("applyEnv").click()
        self.fill("url","{{baseUrl}}/retry")
        keys=self.el("headers").find_elements(By.TAG_NAME,"input")
        keys[0].send_keys("Authorization");keys[1].send_keys("Bearer {{token}}")
        self.el("vars").find_element(By.TAG_NAME,"input").send_keys("fixture-dev-only")
        self.fill("envName","Preview");self.el("applyEnv").click()
        self.assertEqual(self.el("vars").find_element(By.TAG_NAME,"input").get_attribute("value"),"")
        self.el("send").click();self.msg("Set a value")
        self.choose("env","Development")
        self.assertEqual(self.el("vars").find_element(By.TAG_NAME,"input").get_attribute("value"),"fixture-dev-only")
        self.fill("url","http://127.0.0.1:1/retry")
        self.el("send").click();self.msg("origin differs");self.assertEqual(Fixture.hits,[])
        self.fill("url","{{baseUrl}}/retry");self.el("send").click();self.msg("200","status")
        self.assertEqual([h[0] for h in Fixture.hits],["/retry"])
        self.assertNotIn("fixture-dev-only",self.driver.execute_script("return JSON.stringify(localStorage)"))

    def test_bad_import_and_stale_update_do_not_overwrite(self):
        self.fill("url",self.base+"/retry");self.fill("name","Original");self.el("save").click();self.msg("Saved")
        before=self.driver.execute_script("return localStorage.getItem('postie.collections.1')")
        bad=Path(self.tmp.name)/"invalid.json";bad.write_text('{"format":"unknown","requests":[]}')
        self.el("import").send_keys(str(bad));self.msg("Not a version 1")
        self.assertEqual(self.driver.execute_script("return localStorage.getItem('postie.collections.1')"),before)
        changed=json.loads(before);changed["requests"][0]["name"]="Other tab"
        self.driver.execute_script("localStorage.setItem('postie.collections.1',arguments[0])",json.dumps(changed))
        self.fill("name","My edit");self.el("save").click();self.msg("Another tab")
        self.assertEqual(self.el("name").get_attribute("value"),"My edit");self.assertEqual(Fixture.hits,[])

    def test_cancel_and_retry_never_replaced_by_old_request(self):
        self.fill("url",self.base+"/slow");self.el("send").click()
        WebDriverWait(self.driver,5).until(lambda _:bool(Fixture.hits))
        self.el("cancel").click();self.msg("Cancelled","status")
        self.fill("url",self.base+"/retry");self.el("send").click();self.msg("200","status");self.msg('true',"response")
        self.assertEqual([h[0] for h in Fixture.hits],["/slow","/retry"])
        self.fill("url",self.base+"/large");self.el("send").click();self.msg("preview truncated","stats")
        self.assertEqual(self.driver.execute_script("return document.querySelector('#response').textContent.length"),2*1024*1024)

    def test_previous_history_filtered_actions_and_mobile_layout(self):
        rows=[dict(method='GET',url=self.base+'/'+path,requestBody='',responseBody='<example>literal markup</example>',status=200,time='2 ms',timestamp='2026-01-01') for path in ("first","wanted")]
        self.driver.execute_script("localStorage.setItem('requestHistory',arguments[0])",json.dumps(rows))
        self.driver.get(self.base+"/history.html");self.fill('search','wanted')
        self.el("list").find_element(By.TAG_NAME,'summary').click()
        self.assertEqual(self.el("list").find_elements(By.TAG_NAME,'example'),[])
        self.el("list").find_element(By.TAG_NAME,"button").click()
        self.assertEqual(self.el("url").get_attribute("value"),self.base+'/wanted')
        self.driver.set_window_size(390,800)
        self.assertLessEqual(self.driver.execute_script("return document.documentElement.scrollWidth"),self.driver.execute_script("return innerWidth"))
        self.driver.set_window_size(1280,900);self.driver.get(self.base+"/history.html");self.fill('search','wanted')
        self.el("list").find_element(By.XPATH,".//button[.='Delete']").click()
        self.assertEqual(json.loads(self.driver.execute_script("return localStorage.getItem('requestHistory')")),[rows[0]])
        self.assertEqual(Fixture.hits,[])


if __name__=="__main__":
    unittest.main(verbosity=2)
