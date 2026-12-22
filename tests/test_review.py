# 用本機假頁面（結構照 87ms 實際評價視窗）驗證：測試模式只填寫、不送出；開啟送出時才會送出；沒登入時回報登入錯誤
import sys, pathlib, threading
from http.server import BaseHTTPRequestHandler, HTTPServer
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))
import core
from playwright.sync_api import sync_playwright

def page_html(mode):
    logged_in = mode == 'in'
    body = ('<form data-review-form="15" novalidate onsubmit="event.preventDefault();window.__submitted=true;document.getElementById(\'detailDialog\').close()">'
            '<div class="server-review-stars">' + "".join(f'<label title="{i} 星"><input type="radio" name="score" value="{i}" aria-label="{i} 星"><span>★</span></label>' for i in range(1, 6)) + '</div>'
            '<textarea name="text"></textarea><p data-review-error role="alert"></p>'
            '<button type="button" data-review-cancel onclick="this.closest(\'dialog\').close()">取消</button><button type="submit">送出評價</button></form>'
            ) if logged_in else '<p class="server-review-login-notice">登入並綁定 Discord 後即可評價</p>'
    if mode == 'done':
        # 網站實際畫面：按鈕還在，點開後只有一句提示、沒有表單
        return ('<html><body><button onclick="document.getElementById(\'detailDialog\').showModal()">✍️ 我要評價</button>'
                '<dialog id="detailDialog"><p>你今天已在網站評價過此版面，明天可以再評</p></dialog></body></html>').encode()
    return ('<html><body><button onclick="document.getElementById(\'detailDialog\').showModal()">✍️ 我要評價</button>'
            f'<dialog id="detailDialog"><div data-review-slot>{body}</div></dialog></body></html>').encode()

class H(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.end_headers()
        self.wfile.write(page_html("in" if "/in" in self.path else "done" if "/done" in self.path else "out"))
    def log_message(self, *a): pass

srv = HTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{srv.server_port}"
TEXT = core.REVIEW_DEFAULT["text"]
assert 10 <= len(TEXT) <= 500  # 網站限制 10～500 字

with sync_playwright() as pw:
    b = core.launch_browser(pw, headless=True)
    def run(path, submit):
        p = b.new_page(); logs = []
        rv = {**core.REVIEW_DEFAULT, "url": base + path, "submit": submit}
        try:
            core.review_step(p, rv, logs.append)
            return p, logs, None
        except core.LoginExpired as e:
            return p, logs, e
    p, logs, err = run("/in", submit=False)
    assert err is None and p.evaluate("window.__submitted") is None, "測試模式不可送出"
    p, logs, err = run("/in", submit=True)
    assert err is None and p.evaluate("window.__submitted") is True, "開啟送出時應該送出"
    p, logs, err = run("/out", submit=False)
    assert isinstance(err, core.LoginExpired), "沒登入應回報登入錯誤"
    p, logs, err = run("/done", submit=True)  # 已評價過：跳過、不報錯、不送出
    assert err is None and any("今天已評價過" in l for l in logs), logs
    # 填寫內容：測試模式也要真的填進去（取消前）
    p = b.new_page(); p.goto(base + "/in"); p.get_by_role("button", name="✍️ 我要評價").click()
    form = p.locator("#detailDialog form"); form.locator('label[title="5 星"]').click(); form.locator("textarea[name=text]").fill(TEXT)
    assert form.locator('input[value="5"]').is_checked() and form.locator("textarea").input_value() == TEXT
    b.close()
print("ok")
