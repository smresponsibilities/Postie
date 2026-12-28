"""Real Firefox against a local fixture. No external APIs, user profiles or credentials."""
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
from selenium.webdriver.support.ui import Select, WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

ROOT = Path(__file__).resolve().parents[1]


class Fixture(SimpleHTTPRequestHandler):
    hits = []
    def log_message(self, *args):
        pass

    def respond(self, body, status=200):
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_POST(self):
        Fixture.hits.append((self.path, self.headers.get("Authorization"), self.rfile.read(int(self.headers.get("Content-Length", 0))).decode()))
        self.respond(b'{"id":7,"result":"created"}', 201)

    def do_GET(self):
        path = urlsplit(self.path).path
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
        print("Firefox", c.driver.capabilities["browserVersion"])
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
