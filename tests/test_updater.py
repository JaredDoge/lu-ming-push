import sys, pathlib; sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))
import updater

assert updater.parse("v1.10.0") > updater.parse("1.9.9")  # 不能用字串比較
assert updater.parse("v1.0.0") == updater.parse("1.0.0")
assert updater.check.__name__ == "check"
print("ok")

# 沒網路 / 倉庫不存在時，check() 必須安靜地回 None，不能讓 app 啟動失敗（用假的連線失敗，不依賴實際網路與 Release 內容）
import urllib.request, urllib.error
_real = urllib.request.urlopen
def boom(*a, **k): raise urllib.error.URLError("offline")
urllib.request.urlopen = boom
assert updater.check() is None
urllib.request.urlopen = _real

# 下載驗證：網址不是本專案 Release → 拒絕；雜湊不符 → 拒絕；符合 → 放行
import hashlib, tempfile, urllib.request
import io
urllib.request.urlopen = lambda url, **k: io.BytesIO(b"abc")  # 下載改用 urlopen（才能帶 SSL 憑證）
good = f"https://github.com/{updater.REPO}/releases/download/v9/x"
d = pathlib.Path(tempfile.mkdtemp()) / "f"
for url, sha, ok in [("https://evil.example/x", None, False), (good, "0" * 64, False),
                     (good, hashlib.sha256(b"abc").hexdigest(), True), (good, None, True)]:
    try: updater.download(url, sha, d); got = True
    except RuntimeError: got = False
    assert got == ok, (url, sha)
print("ok2")

# 打包版 Mac 要用系統憑證檔做 HTTPS 驗證（舊版靜默失敗、檢查不到更新就是這個原因）
import sys, os
if sys.platform == "darwin" and os.path.exists("/etc/ssl/cert.pem"):
    assert updater.CTX.cert_store_stats()["x509_ca"] > 50, "CTX 沒載入系統憑證"
print("ok3")
