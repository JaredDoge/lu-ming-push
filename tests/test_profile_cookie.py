# 驗證：正常（未被控制）的 Chrome 存進專用資料夾的 cookie，Playwright 之後能讀到（登入狀態可跨兩邊沿用）
import sys, pathlib, tempfile, threading, time, subprocess
from http.server import BaseHTTPRequestHandler, HTTPServer
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))
import core
from playwright.sync_api import sync_playwright

class H(BaseHTTPRequestHandler):
    def do_GET(self):
        had = "lmp_test=ok123" in (self.headers.get("Cookie") or "")
        self.send_response(200)
        if not had:  # 只有請求沒帶 cookie 時才發，所以「第二次有帶」才代表真的從資料夾讀到了
            self.send_header("Set-Cookie", "lmp_test=ok123; Max-Age=3600; Path=/")
        self.send_header("Content-Type", "text/html"); self.end_headers()
        self.wfile.write(b"had-cookie" if had else b"no-cookie")
    def log_message(self, *a): pass

srv = HTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
url = f"http://127.0.0.1:{srv.server_port}/"
profile = pathlib.Path(tempfile.mkdtemp()) / "p"
_, exe = core.find_browser()
proc = subprocess.Popen([exe, f"--user-data-dir={profile}", "--no-first-run", "--no-default-browser-check",
                         *core.MOCK_KEYCHAIN, url], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
time.sleep(6); proc.terminate(); proc.wait(20)          # 和 manual_login 同樣的關閉方式

with sync_playwright() as pw:
    ch, _ = core.find_browser()
    ctx = pw.chromium.launch_persistent_context(str(profile), channel=ch, headless=False)
    p = ctx.new_page(); p.goto(url); time.sleep(1)
    got = p.inner_text("body")
    ctx.close()
assert got == "had-cookie", got  # 若是 no-cookie，代表 Playwright 讀不到正常 Chrome 存的登入狀態
print("ok")
