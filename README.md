# 鹿鳴谷每日推廣小工具

每日流程依序為：
1. **五星評價**：到 87ms 給 5 星並填寫固定評價心得（**會直接送出**；網站限制一天一次，今天已評價過會自動跳過。不想評價就取消勾選）
2. **FB 推文**：到指定貼文留言並截圖（今天已留過就不重複留，只重新截圖）
3. **開官網貼上**：把截圖貼到鹿鳴谷官網「宣傳審核」（**不會自動提交**，由你確認後手動送出）

三個功能在視窗裡各有勾選框，勾了才執行，順序固定。

第一次需要你手動登入 87ms（Discord）與 Facebook，之後會記住登入狀態。

## 使用（一般使用者）
到 [Releases](../../releases/latest) 下載：
- **Windows**：`lu-ming-push-windows.exe`，點兩下。
- **Mac（Apple 晶片）**：`lu-ming-push-mac.zip`，解壓後把 app 拖到「應用程式」，**第一次用右鍵 →「打開」**（app 沒有 Apple 簽章，直接點兩下會被擋）。

**需要電腦上已安裝 Google Chrome**（Windows 沒有 Chrome 時會改用內建的 Edge）。不會下載任何額外的瀏覽器。第一次會跳出瀏覽器，請**自己手動登入 FB**（含手機/真人驗證），完成後按「確定」；登入狀態（cookie）存進 `fb_state.json`，之後不用再登入。FB 密碼不會被儲存。
有新版時啟動會詢問，按「是」就會自動下載、替換並重開。

設定與登入狀態存在：Windows `%APPDATA%\lu-ming-push`、Mac `~/Library/Application Support/lu-ming-push`。**密碼是明文、`fb_state.json` 等同登入鑰匙，請勿外傳。**

## 發新版（維護者）
1. 改 `version.py` 的 `VERSION`（例如 `1.0.1`），commit、push。
2. `git tag v1.0.1 && git push origin v1.0.1`
3. GitHub Actions 會打包兩個平台並附加到 Release，使用者下次開啟就會收到更新提示。

## 開發
```
python -m venv .venv && .venv/bin/pip install playwright pyinstaller
cp config.example.json config.json   # 填帳密
.venv/bin/python lu_ming_push.py [--shot-only]   # 命令列版
.venv/bin/python app.py                          # 圖形版
.venv/bin/python tests/test_updater.py && .venv/bin/python tests/test_review.py
```
