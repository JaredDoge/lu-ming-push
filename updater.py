"""啟動時檢查 GitHub Releases 有沒有新版；同意後下載、驗證、替換自己並重開。"""
import hashlib, json, os, pathlib, shutil, ssl, subprocess, sys, tempfile, urllib.request
from version import VERSION, REPO

ASSET = "lu-ming-push-windows.exe" if sys.platform == "win32" else "lu-ming-push-mac.zip"


# 打包後的 Mac 版找不到 Python 內建的 CA 憑證，HTTPS 驗證會失敗（檢查更新被靜默吞掉）；改用系統內建的憑證檔。
# Windows 的 ssl 會自己讀系統憑證庫，不用處理。
CTX = ssl.create_default_context(cafile="/etc/ssl/cert.pem" if sys.platform == "darwin" and os.path.exists("/etc/ssl/cert.pem") else None)


def parse(tag):
    return tuple(int(x) for x in tag.lstrip("v").split("."))


def check():
    """有新版回傳 (tag, 下載網址, sha256 或 None)，否則 None。網路失敗一律當作沒新版。"""
    try:
        req = urllib.request.Request(f"https://api.github.com/repos/{REPO}/releases/latest",
                                     headers={"User-Agent": "lu-ming-push-updater"})
        rel = json.load(urllib.request.urlopen(req, timeout=8, context=CTX))
        if parse(rel["tag_name"]) <= parse(VERSION):
            return None
        a = next(a for a in rel["assets"] if a["name"] == ASSET)
        return rel["tag_name"], a["browser_download_url"], (a.get("digest") or "").removeprefix("sha256:") or None
    except Exception:
        return None


def download(url, sha256, dest):
    # shortcut: 若 Release API 沒附 digest 就只靠 HTTPS，GitHub 對新資產都會附，之後可改成必填
    if not url.startswith(f"https://github.com/{REPO}/releases/download/"):
        raise RuntimeError("下載網址不是本專案的 Release，已中止")
    with urllib.request.urlopen(url, timeout=60, context=CTX) as r, open(dest, "wb") as f:
        shutil.copyfileobj(r, f)
    if sha256 and hashlib.sha256(pathlib.Path(dest).read_bytes()).hexdigest() != sha256:
        raise RuntimeError("下載檔案的雜湊值不符，已中止更新")


def install(url, sha256):
    """下載新版並安排「本程式結束後」替換自己再重開。呼叫後請立刻結束程式。"""
    if not getattr(sys, "frozen", False):
        raise RuntimeError("目前是原始碼執行，請用 git pull 更新")
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="lmp-update-"))
    if sys.platform == "win32":
        exe = pathlib.Path(sys.executable)
        new = exe.with_name(exe.stem + ".new")
        download(url, sha256, new)
        bat = tmp / "update.bat"
        # 舊 exe 還在執行時 move 會失敗，所以每 2 秒重試直到成功
        bat.write_text(f'@echo off\r\n:w\r\nping 127.0.0.1 -n 3 >nul\r\nmove /y "{new}" "{exe}" >nul 2>&1\r\n'
                       f'if errorlevel 1 goto w\r\nstart "" "{exe}"\r\n', encoding="ascii")
        subprocess.Popen(["cmd", "/c", str(bat)], creationflags=0x08000008, stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)  # DETACHED | NO_WINDOW
    else:
        app = pathlib.Path(sys.executable).parents[2]  # X.app/Contents/MacOS/exe → X.app
        if not os.access(app.parent, os.W_OK):
            raise RuntimeError("沒有權限覆蓋 app，請先把它拖到「應用程式」資料夾再開啟")
        z = tmp / "new.zip"
        download(url, sha256, z)
        subprocess.run(["ditto", "-x", "-k", str(z), str(tmp / "x")], check=True)
        new = next((tmp / "x").glob("*.app"))
        # urllib 下載的檔案沒有 quarantine 標記，所以替換後不會再跳「無法驗證開發者」
        sh = (f'while kill -0 {os.getpid()} 2>/dev/null; do sleep 1; done; '
              f'rm -rf "{app}" && mv "{new}" "{app}" && open "{app}"')
        subprocess.Popen(["sh", "-c", sh], start_new_session=True, stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
