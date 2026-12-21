"""核心流程：FB 留言 → 截圖 → 貼到鹿鳴谷「宣傳審核」（不按提交）。
供 app.py（圖形視窗）與 lu_ming_push.py（命令列）共用。"""
import os, pathlib, re, subprocess, sys, time
from datetime import date
from playwright.sync_api import sync_playwright, Error as PWError, TimeoutError as PWTimeout


def find_browser():
    """找電腦上已安裝的瀏覽器（Chrome 優先，其次 Edge），不下載任何東西。回傳 (channel, 可執行檔路徑)。
    shortcut: Playwright 無法驅動 Safari；Mac 若沒有 Chrome/Edge 就請使用者安裝 Chrome。"""
    if sys.platform == "darwin":
        c = [("chrome", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
             ("msedge", "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge")]
    elif sys.platform == "win32":
        roots = [os.environ.get(k, "") for k in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")]
        c = [("chrome", r + r"\Google\Chrome\Application\chrome.exe") for r in roots] + \
            [("msedge", r + r"\Microsoft\Edge\Application\msedge.exe") for r in roots]
    else:
        c = []
    for channel, path in c:
        if os.path.exists(path):
            return channel, path
    raise RuntimeError("找不到 Google Chrome 或 Microsoft Edge。請先安裝 Google Chrome（免費）再重新執行。")


def launch_browser(pw, headless=False):
    return pw.chromium.launch(channel=find_browser()[0], headless=headless)


# Mac 上 Playwright 預設用假鑰匙圈加密 cookie；人工登入的視窗也用同一組，兩邊才讀得到彼此存的登入狀態
MOCK_KEYCHAIN = ["--use-mock-keychain", "--password-store=basic"]


def manual_login(profile, url, wait):
    """開一個正常的（沒有被程式控制的）瀏覽器視窗，讓使用者本人登入並通過 FB 的真人驗證。
    FB 的驗證會偵測被自動化控制的瀏覽器而卡住，所以這一步一定要由人在正常視窗做；
    登入狀態存在專用資料夾 profile，之後自動化流程沿用同一份。"""
    _, exe = find_browser()
    proc = subprocess.Popen([exe, f"--user-data-dir={profile}", "--no-first-run", "--no-default-browser-check",
                             *MOCK_KEYCHAIN, url], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL)
    try:
        wait("已開啟一個專用的 Chrome 視窗（不是被程式控制的）。請在裡面『手動登入 Facebook』，含手機驗證、真人驗證。\n"
             "登入完成、看到動態首頁後，等 5 秒，再按 app 視窗裡的「繼續」（命令列版按 Enter）。該視窗會自動關閉。")
    finally:
        proc.terminate()  # 正常結束才會把 cookie 寫進資料夾
        try:
            proc.wait(20)
        except subprocess.TimeoutExpired:
            proc.kill()


def goto(page, url):
    for attempt in range(3):  # 剛登入完 FB 還在轉址，導頁會被打斷（ERR_ABORTED），等一下重試
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=60000)
            return
        except PWError as e:
            if "ERR_ABORTED" not in str(e) or attempt == 2:
                raise
            time.sleep(3)


REAUTH = re.compile(r"^(使用其他個人檔案|Use another profile)$")


def logged_out(page):
    # 只認看得見的登入表單，避免頁面裡隱藏的表單造成誤判
    return (page.locator("input[name=email]").filter(visible=True).count() > 0
            or page.get_by_text(REAUTH).filter(visible=True).count() > 0)


class LoginExpired(RuntimeError):
    pass


def validate(cfg):
    for k in ("username", "password"):
        if not cfg["deerms"].get(k):
            raise ValueError(f"設定的 deerms.{k} 還沒填")
    if not cfg["posts"]:
        raise ValueError("貼文網址清單是空的")


def run(cfg, data_dir, log=print, wait=input, shot_only=False):
    validate(cfg)
    data_dir = pathlib.Path(data_dir)
    shots_dir = data_dir / "shots"
    shots_dir.mkdir(parents=True, exist_ok=True)
    profile = data_dir / "chrome-profile"  # FB 登入狀態（cookie）存在這個專用資料夾，不影響你平常的 Chrome
    today = date.today()
    DATE = f"{today.year}-{today.month}-{today.day}"  # 範例格式 2026-4-3，不補零
    ID = cfg["account_id"]
    COMMENT = cfg["comment_template"].format(date=DATE, account_id=ID)
    DESKTOP = cfg.get("device", "desktop") == "desktop"

    def comment_and_shot(page, url, idx):
        log(f"處理貼文 {idx}…")
        goto(page, url)
        time.sleep(4)
        if logged_out(page):
            page.screenshot(path=str(shots_dir / "login-expired.png"))  # 留下當時畫面方便診斷
            raise LoginExpired(f"FB 登入狀態已失效，請重新執行並依提示登入。\n（頁面：{page.url[:80]}；畫面存在 shots/login-expired.png）")
        tip = page.get_by_text(re.compile("如果你改變主意"))  # 桌面版的通知提示框
        if tip.count():
            tip.first.locator("xpath=ancestor::div[.//*[@aria-label='關閉']][1]").locator("[aria-label='關閉']").first.click()
        # 只認「已發佈」的留言（含今天日期與 ID）；輸入框草稿不算
        if DESKTOP:
            mine = page.locator("[role=article]").filter(has_text=f"日期 {DATE}").filter(has_text=f"賬號ID {ID}").filter(visible=True).first
        else:
            mine = page.locator(f'[aria-label*="日期 {DATE}"][aria-label*="賬號ID {ID}"]').first
        if mine.count() == 0 and DESKTOP:  # 預設「最相關」可能沒排到自己，改由新到舊
            try:
                page.get_by_text(re.compile(r"^(最相關|最相关)$")).first.click(timeout=5000)
                page.get_by_text(re.compile(r"^(由新到舊|最新)")).first.click(timeout=5000)
                time.sleep(3)
            except PWTimeout:
                pass
        if mine.count() == 0:  # 今天已留過就不重複留
            if shot_only:
                raise RuntimeError(f"只截圖模式：找不到今天的留言（{url}），不會留言。")
            log("留言中…")
            if DESKTOP:
                box = page.get_by_role("textbox", name=re.compile("留言")).last
            else:
                box = page.locator("textarea").last
                box.scroll_into_view_if_needed()
            box.click()
            for i, line in enumerate(COMMENT.split("\n")):
                if i:
                    page.keyboard.press("Shift+Enter")
                page.keyboard.type(line, delay=40)
            if DESKTOP:
                page.keyboard.press("Enter")
            else:
                page.locator('[aria-label="發佈留言"]:visible').first.click()
            mine.wait_for(timeout=30000)
        else:
            log("今天已留過言，略過留言，只截圖。")
        mine.scroll_into_view_if_needed()
        page.evaluate("window.scrollBy(0, -200)")  # 讓留言落在畫面中段，不被輸入列/提示蓋住
        time.sleep(6)  # 等「你的留言已發佈」提示消失再截圖
        path = shots_dir / f"{today.isoformat()}-{idx}.png"
        page.screenshot(path=str(path))
        log(f"已截圖：{path.name}")
        return path

    def deerms_attach(browser, shots):
        log("登入鹿鳴谷官網…")
        ctx = browser.new_context(viewport={"width": 1280, "height": 900})
        page = ctx.new_page()
        page.goto("https://www.deerms.com/#/login")
        page.fill("#username", cfg["deerms"]["username"])
        page.fill("input[type=password]", cfg["deerms"]["password"])
        page.locator("form button").last.click()
        page.wait_for_function("!location.hash.includes('login')", timeout=15000)
        page.goto("https://www.deerms.com/#/promotion")
        time.sleep(2)
        files = page.locator("input[type=file]")
        n = files.count()
        if n == 0:
            (shots_dir / "promotion.html").write_text(page.content(), encoding="utf-8")
            raise RuntimeError("官網找不到上傳欄位（頁面可能改版），已存 shots/promotion.html")
        if n >= len(shots):  # 每張圖一個欄位
            for i, p in enumerate(shots):
                files.nth(i).set_input_files(str(p))
        else:  # 單一欄位（多選）
            files.first.set_input_files([str(p) for p in shots])
        log("已貼上截圖。")
        wait("截圖已貼到官網，請在瀏覽器確認後自己按「提交」。\n提交完成後按 app 視窗裡的「繼續」（命令列版按 Enter）關閉瀏覽器。")
        ctx.close()

    with sync_playwright() as pw:
        channel, _ = find_browser()
        dev = {"viewport": {"width": 720, "height": 900}, "color_scheme": "light"} if DESKTOP else \
            {k: v for k, v in pw.devices["iPhone 13"].items() if k != "default_browser_type"}

        def open_fb():  # 持久化資料夾：cookie 會留著；它是專用資料夾，不是你平常的 Chrome 設定
            ctx = pw.chromium.launch_persistent_context(str(profile), channel=channel, headless=False, **dev)
            return ctx, (ctx.pages[0] if ctx.pages else ctx.new_page())

        def probe(page):  # 用第一則貼文當探針：未登入時一定會跳出登入視窗
            goto(page, cfg["posts"][0])
            time.sleep(4)
            return not logged_out(page)

        fb_ctx, fb = open_fb()
        if not probe(fb):
            fb_ctx.close()
            log("FB 尚未登入，開啟專用視窗請你手動登入…")
            manual_login(profile, "https://www.facebook.com/", wait)
            fb_ctx, fb = open_fb()
            if not probe(fb):
                fb.screenshot(path=str(shots_dir / "login-expired.png"))
                fb_ctx.close()
                raise LoginExpired("登入後仍偵測不到 FB 登入狀態。請確認有登入成功，並在關閉前等幾秒讓它存檔，再重新執行。")
        try:
            shots = [comment_and_shot(fb, u, i + 1) for i, u in enumerate(cfg["posts"])]
        finally:
            fb_ctx.close()
        if shot_only:
            log("只截圖模式：未上傳官網。")
            return shots
        browser = launch_browser(pw)
        try:
            deerms_attach(browser, shots)
        finally:
            browser.close()
        return shots
