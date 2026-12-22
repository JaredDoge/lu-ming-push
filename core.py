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


def manual_login(profile, urls, wait, what="Facebook"):
    """開一個正常的（沒有被程式控制的）瀏覽器視窗，讓使用者本人登入並通過 FB 的真人驗證。
    FB 的驗證會偵測被自動化控制的瀏覽器而卡住，所以這一步一定要由人在正常視窗做；
    登入狀態存在專用資料夾 profile，之後自動化流程沿用同一份。"""
    _, exe = find_browser()
    proc = subprocess.Popen([exe, f"--user-data-dir={profile}", "--no-first-run", "--no-default-browser-check",
                             *MOCK_KEYCHAIN, *([urls] if isinstance(urls, str) else urls)],
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL)
    try:
        wait(f"已開啟一個專用的 Chrome 視窗（不是被程式控制的）。請在各分頁『手動登入 {what}』，含手機驗證、真人驗證。\n"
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


REVIEW_DEFAULT = {
    "submit": True,  # 勾選「五星評價」就會送出（網站一天限一次，今天已評價過會自動跳過）；命令列 --shot-only 會強制不送出
    "url": "https://87ms.net/forum/s/15",
    "stars": 5,
    "text": """✦ 鹿鳴谷｜微改偏爽・休閒社交・內容豐富

以「微改偏爽」為核心方向，保留原有玩法節奏，
適度優化養成過程與遊戲體驗。

✧ BOSS 血量仿正，保留挑戰樂趣
✧ 強化系統微調，養成更加順暢
✧ 資源取得對農夫玩家友善
✧ 職業自訂平衡，讓喜愛的職業也能更加強力

喜歡養成、挑戰 BOSS，或是和朋友輕鬆聊天，
都歡迎加入鹿鳴谷，一起打造玩法輕鬆、
內容豐富的休閒社交遊戲環境！""",
}


def open_review_form(page, url):
    """打開「我要評價」視窗，回傳 (狀態, 表單)：
    form  = 可以評價；login = 沒登入（視窗只有登入提示）；
    done  = 沒有可按的評價鈕或視窗裡沒有表單（網站在今天已評價過時會自動不給評價）。"""
    goto(page, url)
    time.sleep(3)
    btn = page.get_by_role("button", name=re.compile("我要評價")).first
    try:
        btn.wait_for(timeout=8000)
    except PWTimeout:
        return "done", None
    if not btn.is_enabled():
        return "done", None
    btn.click()
    dlg = page.locator("#detailDialog")
    form = dlg.locator("form[data-review-form]")
    for _ in range(16):  # 最多等 8 秒，看到哪種畫面就立刻回傳
        if form.is_visible():
            return "form", form
        if dlg.get_by_text("已在網站評價過").count():  # 實際畫面：「你今天已在網站評價過此版面，明天可以再評」
            return "done", None
        if dlg.locator(".server-review-login-notice").count():
            return "login", None
        time.sleep(0.5)
    return "done", None  # 沒表單也沒登入提示：當成不能評價


def review_step(page, rv, log, shots_dir=None, mark=None):
    """在 87ms 給星等並填寫心得。rv["submit"] 為 False 時只填寫、不送出（會截圖留證）。"""
    today = date.today().isoformat()
    if mark and mark.exists() and mark.read_text().strip() == today:  # 本機記錄：今天已評價過，連網頁都不用開
        log("87ms：本機記錄今天已評價過，略過評價。")
        return
    done = lambda: mark and mark.write_text(today)
    state, form = open_review_form(page, rv["url"])
    if state == "login":
        raise LoginExpired("87ms 尚未登入（評價需要 Discord 登入）。")
    if state == "done":
        log("87ms：今天已評價過（或目前不能評價），略過評價，並記錄起來。")
        done()
        return
    form.locator(f'label[title="{rv["stars"]} 星"]').click()
    form.locator("textarea[name=text]").fill(rv["text"])
    if not rv["submit"]:
        log("評價已填好（測試模式：未送出）。")
        if shots_dir:
            page.locator("#detailDialog").screenshot(path=str(shots_dir / "review-filled.png"))
        page.locator("#detailDialog [data-review-cancel]").click()
        return
    form.get_by_role("button", name="送出評價").click()
    err = page.locator("#detailDialog [data-review-error]")
    for _ in range(16):  # 最多等 8 秒：視窗關閉 = 成功；出現錯誤文字 = 失敗（例如今天已評價過）
        time.sleep(0.5)
        if not form.is_visible():
            log("評價已送出，並記錄起來。")
            done()
            return
        if err.inner_text().strip():
            log(f"87ms 評價未成功：{err.inner_text().strip()}（不影響後續步驟）")
            page.locator("#detailDialog [data-review-cancel]").click()
            return
    log("87ms 評價送出後沒有看到結果，請自行到網站確認。")


def validate(cfg):
    for k in ("username", "password"):
        if not cfg["deerms"].get(k):
            raise ValueError(f"設定的 deerms.{k} 還沒填")
    if not cfg["posts"]:
        raise ValueError("貼文網址清單是空的")


def shot_in_view(page, el, path, tries=6):
    """截圖前保證 el（今天的留言）完整落在畫面內；使用者中途滑動頁面就重新捲回來再驗證。"""
    for _ in range(tries):
        el.scroll_into_view_if_needed()
        page.evaluate("window.scrollBy(0, -200)")  # 讓留言落在畫面中段，不被輸入列/提示蓋住
        time.sleep(0.6)
        b, vh = el.bounding_box(), page.evaluate("window.innerHeight")
        # 留言比畫面高時（例如抓到整篇貼文）只要求頂端在畫面內
        if b and b["y"] >= 0 and (b["y"] + b["height"] <= vh or (b["height"] > vh and b["y"] < vh - 100)):
            page.screenshot(path=str(path))
            return
    raise RuntimeError("截圖前無法讓今天的留言停在畫面內（可能被滑動或遮住），已放棄這張截圖，請重新執行。")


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
    rv = {**REVIEW_DEFAULT, **cfg.get("review", {})}
    steps = {"review": True, "fb": True, "deerms": True, **cfg.get("steps", {})}  # 三個功能，順序固定：評價 → FB → 官網
    if shot_only:  # 命令列的 --shot-only：絕不送出評價、不上傳官網
        rv["submit"] = False
        steps["deerms"] = False
    if not any(steps.values()):
        raise ValueError("三個功能都沒勾選，沒有事情可做")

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
        time.sleep(6)  # 等「你的留言已發佈」提示消失再截圖
        path = shots_dir / f"{today.isoformat()}-{idx}.png"
        shot_in_view(page, mine, path)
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

    def run_fb_part(pw):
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

        FB_URL, RV_LOGIN = "https://www.facebook.com/", "https://87ms.net/login?return_to=%2Fforum%2Fs%2F15"

        def missing(page):  # 有勾選、但還沒登入的網站：[(名稱, 登入網址)]
            m = []
            if steps["review"] and open_review_form(page, rv["url"])[0] == "login":
                m.append(("87ms（Discord）", RV_LOGIN))
            if steps["fb"] and not probe(page):
                m.append(("Facebook", FB_URL))
            return m

        fb_ctx, fb = open_fb()
        need = missing(fb)
        if need:
            fb_ctx.close()
            names = "、".join(n for n, _ in need)
            log(f"尚未登入：{names}。開啟專用視窗請你手動登入…")
            manual_login(profile, [u for _, u in need], wait, what=names)
            fb_ctx, fb = open_fb()
            need = missing(fb)
            if need:
                fb.screenshot(path=str(shots_dir / "login-expired.png"))
                fb_ctx.close()
                raise LoginExpired("登入後仍偵測不到登入狀態：" + "、".join(n for n, _ in need) +
                                   "。請確認有登入成功，並在關閉前等幾秒讓它存檔，再重新執行。")
        try:
            if steps["review"]:
                log("87ms 評價…")
                review_step(fb, rv, log, shots_dir, pathlib.Path(data_dir) / "review-done.txt")
            return [comment_and_shot(fb, u, i + 1) for i, u in enumerate(cfg["posts"])] if steps["fb"] else []
        finally:
            fb_ctx.close()

    with sync_playwright() as pw:
        shots = []
        if steps["review"] or steps["fb"]:
            shots = run_fb_part(pw)
        if steps["deerms"]:
            if not steps["fb"]:  # 沒勾 FB 推文：用今天已經截好的圖
                shots = sorted(shots_dir.glob(f"{today.isoformat()}-*.png"))
                if len(shots) != len(cfg["posts"]):
                    raise RuntimeError(f"今天的截圖不完整（找到 {len(shots)} 張，需要 {len(cfg['posts'])} 張），請先勾選「FB 推文」產生截圖。")
            browser = launch_browser(pw)
            try:
                deerms_attach(browser, shots)
            finally:
                browser.close()
        return shots
