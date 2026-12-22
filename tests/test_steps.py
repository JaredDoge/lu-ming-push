# 三個功能開關的前置檢查（不需要瀏覽器）
import sys, pathlib, tempfile
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))
import core

base = {"deerms": {"username": "u", "password": "p"}, "account_id": "1", "comment_template": "{date} {account_id}",
        "posts": ["https://example.com/a", "https://example.com/b"]}
d = tempfile.mkdtemp()

def err(steps):
    try:
        core.run({**base, "steps": steps}, d, log=lambda m: None)
    except Exception as e:
        return e

assert isinstance(err({"review": False, "fb": False, "deerms": False}), ValueError)       # 全沒勾
e = err({"review": False, "fb": False, "deerms": True})                                    # 只開官網但今天沒有截圖
assert isinstance(e, RuntimeError) and "截圖不完整" in str(e), e
print("ok")
