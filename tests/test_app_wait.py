# 驗證：需要人操作時，app 內的「繼續」按鈕會啟用，按下後解除等待（需要有桌面環境）
import sys, pathlib, threading, tkinter as tk
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))
import app

root = tk.Tk(); root.withdraw()
a = app.App(root)
ev = threading.Event()
a.q.put(("wait", "請登入", ev))
a.pump()
assert str(a.cont["state"]) == "normal" and a.prompt["text"] == "請登入"
a.cont.invoke()
assert ev.is_set() and str(a.cont["state"]) == "disabled" and a.prompt["text"] == ""
print("ok")
root.destroy()
