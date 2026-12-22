# 截圖前留言要在畫面內：模擬使用者在等待期間把頁面滑走
import sys, pathlib, tempfile, threading
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))
import core
from playwright.sync_api import sync_playwright

HTML = "<body style='margin:0'><div style='height:3000px'></div><div id=c style='height:80px'>留言</div><div style='height:3000px'></div>"
with sync_playwright() as pw:
    ch, path = core.find_browser()
    b = pw.chromium.launch(executable_path=path, headless=True)
    pg = b.new_page(viewport={"width": 700, "height": 600})
    pg.set_content(HTML)
    el = pg.locator("#c")
    pg.evaluate("window.scrollTo(0, 0)")            # 使用者把頁面滑走
    out = pathlib.Path(tempfile.mkdtemp()) / "a.png"
    core.shot_in_view(pg, el, out)
    bb = el.bounding_box()
    assert out.exists() and 0 <= bb["y"] and bb["y"] + bb["height"] <= 600, bb
    b.close()
print("ok")
