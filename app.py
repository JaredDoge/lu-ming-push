"""鹿鳴谷每日推廣 小工具（圖形視窗）。打包：見 .github/workflows/release.yml"""
import json, os, pathlib, queue, sys, threading, tkinter as tk
from tkinter import messagebox, ttk

if sys.platform == "win32":
    DATA = pathlib.Path(os.environ["APPDATA"]) / "lu-ming-push"
elif sys.platform == "darwin":
    DATA = pathlib.Path.home() / "Library/Application Support/lu-ming-push"
else:
    DATA = pathlib.Path.home() / ".lu-ming-push"
DATA.mkdir(parents=True, exist_ok=True)

import core, updater
from version import VERSION  # noqa: E402

CONFIG = DATA / "config.json"
DEFAULT = {
    "deerms": {"username": "", "password": ""},
    "account_id": "",
    "device": "desktop",
    "comment_template": "鹿鳴谷每日推廣 日期 {date}\n賬號ID {account_id}",
    "posts": ["https://www.facebook.com/groups/yutoshield/posts/1503948904755093/",
              "https://www.facebook.com/groups/LAMAMS/posts/26433549656301653/"],
}


class App:
    def __init__(self, root):
        self.root = root
        root.title(f"鹿鳴谷每日推廣 v{VERSION}")
        self.cfg = {**DEFAULT, **(json.loads(CONFIG.read_text(encoding="utf-8")) if CONFIG.exists() else {})}
        # 舊版存檔裡的 review.submit（當時預設不送出）一律丟掉，不再是設定項：勾選五星評價就會送出
        self.cfg["review"] = {**core.REVIEW_DEFAULT, **{k: v for k, v in self.cfg.get("review", {}).items() if k != "submit"}}
        self.cfg.setdefault("steps", {"review": True, "fb": True, "deerms": True})
        self.cfg.pop("fb", None)  # 舊版設定裡的 FB 帳密不再使用，下次存檔時一併移除
        self.q = queue.Queue()
        f = ttk.Frame(root, padding=12)
        f.pack(fill="both", expand=True)
        self.v = {}
        rows = [("鹿鳴谷帳號", "deerms.username", False), ("鹿鳴谷密碼", "deerms.password", True),
                ("賬號ID（留言用）", "account_id", False)]
        for i, (label, key, secret) in enumerate(rows):
            ttk.Label(f, text=label).grid(row=i, column=0, sticky="w", pady=2)
            self.v[key] = tk.StringVar(value=self._get(key))
            ttk.Entry(f, textvariable=self.v[key], width=44, show="*" if secret else "").grid(row=i, column=1, sticky="we")
        ttk.Label(f, text="貼文網址（一行一個）").grid(row=3, column=0, sticky="nw", pady=2)
        self.posts = tk.Text(f, height=3, width=44)
        self.posts.insert("1.0", "\n".join(self.cfg["posts"]))
        self.posts.grid(row=3, column=1, sticky="we")
        ttk.Label(f, text="評價心得（87ms）").grid(row=4, column=0, sticky="nw", pady=2)
        self.review_text = tk.Text(f, height=5, width=44)
        self.review_text.insert("1.0", self.cfg["review"]["text"])
        self.review_text.grid(row=4, column=1, sticky="we")
        # 三個功能，勾了才執行；順序固定：五星評價 → FB 推文 → 開官網貼上
        st = self.cfg["steps"]
        self.step = {k: tk.BooleanVar(value=st.get(k, True)) for k in ("review", "fb", "deerms")}
        for i, (k, label) in enumerate((("review", "五星評價（87ms，會直接送出；今天已評價過會自動跳過）"),
                                        ("fb", "FB 推文（今天已留過言不會重複留，只重新截圖）"),
                                        ("deerms", "開官網貼上（貼上截圖，不會自動提交）"))):
            ttk.Checkbutton(f, text=label, variable=self.step[k]).grid(row=5 + i, column=1, sticky="w")
        self.btn = ttk.Button(f, text="開始執行", command=self.start)
        self.btn.grid(row=8, column=1, sticky="e", pady=6)
        bar = ttk.Frame(f)  # 需要人操作時，提示文字與「繼續」按鈕顯示在這裡
        bar.grid(row=9, column=0, columnspan=2, sticky="we", pady=(0, 6))
        self.prompt = ttk.Label(bar, wraplength=380, foreground="#c0392b", justify="left")
        self.prompt.pack(side="left", fill="x", expand=True)
        self.cont = ttk.Button(bar, text="繼續", state="disabled")
        self.cont.pack(side="right", padx=(8, 0))
        self.log = tk.Text(f, height=12, width=60, state="disabled")
        self.log.grid(row=10, column=0, columnspan=2, sticky="nsew")
        f.columnconfigure(1, weight=1)
        f.rowconfigure(10, weight=1)
        self.say("設定存在：" + str(CONFIG) + "（官網密碼為明文，請勿外傳）\n第一次執行請在跳出的瀏覽器手動登入 FB，之後會自動記住。")
        root.after(100, self.pump)
        threading.Thread(target=lambda: self.q.put(("update", updater.check())), daemon=True).start()

    def _get(self, key):
        d = self.cfg
        for k in key.split("."):
            d = d[k]
        return d

    def say(self, msg):
        self.log.config(state="normal")
        self.log.insert("end", msg + "\n")
        self.log.see("end")
        self.log.config(state="disabled")

    def save(self):
        for key, var in self.v.items():
            d = self.cfg
            *path, last = key.split(".")
            for k in path:
                d = d[k]
            d[last] = var.get().strip()
        self.cfg["review"]["text"] = self.review_text.get("1.0", "end").strip()
        self.cfg["steps"] = {k: v.get() for k, v in self.step.items()}
        self.cfg["posts"] = [u.strip() for u in self.posts.get("1.0", "end").splitlines() if u.strip()]
        out = {**self.cfg, "review": {k: v for k, v in self.cfg["review"].items() if k != "submit"}}
        CONFIG.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
        try:
            CONFIG.chmod(0o600)
        except OSError:
            pass

    def start(self):
        if not any(v.get() for v in self.step.values()):
            messagebox.showinfo("沒有功能", "請至少勾選一個功能。")
            return
        self.save()
        self.btn.config(state="disabled")
        threading.Thread(target=self.work, daemon=True).start()

    def work(self):
        def wait(msg):  # 在工作執行緒等使用者按「確定」
            ev = threading.Event()
            self.q.put(("wait", msg, ev))
            ev.wait()
        try:
            core.validate(self.cfg)
            core.run(self.cfg, DATA, log=lambda m: self.q.put(("log", m)), wait=wait)
            self.q.put(("done", None))
        except Exception as e:
            self.q.put(("done", e))

    def pump(self):  # 只有主執行緒能碰 tkinter，工作執行緒都經由 queue 來
        while not self.q.empty():
            kind, *a = self.q.get()
            if kind == "log":
                self.say(a[0])
            elif kind == "wait":
                self.ask(a[0], a[1])
            elif kind == "done":
                self.btn.config(state="normal")
                self.say("完成。" if a[0] is None else f"失敗：{a[0]}")
                if a[0] is not None:
                    messagebox.showerror("執行失敗", str(a[0]))
            elif kind == "update" and a[0]:
                tag, url, sha = a[0]
                if messagebox.askyesno("有新版本", f"發現新版本 {tag}（目前 v{VERSION}），要現在更新嗎？\n更新後會自動重開。"):
                    self.update(url, sha)
        self.root.after(100, self.pump)

    def ask(self, msg, ev):  # 在視窗內等使用者按「繼續」（不用彈窗，避免被瀏覽器蓋住）
        self.say("⏸ " + msg)
        self.prompt.config(text=msg)
        self.cont.config(state="normal", command=lambda: self.resume(ev))
        self.root.bell()

    def resume(self, ev):
        self.prompt.config(text="")
        self.cont.config(state="disabled")
        ev.set()

    def update(self, url, sha):
        self.say("下載更新中…")
        self.btn.config(state="disabled")
        def go():
            try:
                updater.install(url, sha)
                self.root.after(0, self.root.destroy)  # 之後由外部腳本替換並重開
            except Exception as e:
                self.q.put(("done", e))
        threading.Thread(target=go, daemon=True).start()


if __name__ == "__main__":
    if "--selftest" in sys.argv:  # 打包後驗證：內建驅動能否開到本機的 Chrome/Edge
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            b = core.launch_browser(pw, headless=True)
            print("selftest ok", b.browser_type.name, b.version)
            b.close()
        sys.exit(0)
    root = tk.Tk()
    App(root)
    root.mainloop()
