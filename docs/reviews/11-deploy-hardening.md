# 上線前強化 Review：部署設定與資安修正

| 欄位 | 內容 |
| --- | --- |
| 階段 | 上線準備：部署到 PythonAnywhere 前的正式環境設定與資安審查修正（tasks.md 之外的工作） |
| 審查對象 | `config/settings.py`、`config/middleware.py`；`apps/accounts/throttle.py`、`backends.py`、`forms.py`、`views.py`、`urls.py`；`apps/catalog/images.py`、`services.py`；`apps/orders/views.py`、`urls.py`、`services.py`；`apps/backoffice/admin.py`；`templates/accounts/`、`templates/orders/order_detail.html`；`requirements.txt`、`.env.example`、`.gitignore`、`README.md`；新增的測試 |
| 審查者 | MushroomAdy（合併後補審） |
| 審查日期 | 2026-12-18（PR 於 2026-12-17 合併，審查意見於 2026-12-22 留在 PR） |
| 結果（核准 / 修改後核准 / 否決） | 修改後核准 |
| PR 連結 | https://github.com/HLinBu/secondhand-books-sdd/pull/17 |

## 送審的內容

| 範圍 | 內容 |
| --- | --- |
| 正式環境設定 | 網域、CSRF 信任來源、網站網址從 `.env` 讀取；DEBUG 關閉時預設開啟 HTTPS 轉址、Secure Cookie、HSTS（30 天）；HTTPS 代理標頭只在 `DJANGO_BEHIND_HTTPS_PROXY` 開啟時相信；`STATIC_ROOT`；錯誤寫到標準錯誤（500 才看得到原因） |
| 寄信 | 設定 `EMAIL_HOST` 等變數後改用 SMTP（Gmail 應用程式密碼）；寄信失敗時顯示原因、不建立帳號，不再出現 500；驗證信的連結使用固定的網站網址 |
| 部署文件 | README 的「部署到 PythonAnywhere」；`requirements.txt`（由 uv 匯出） |
| 圖片顯示（部署後修正） | 使用者上架後照片顯示 404：檔案已存在 `media/listings/`，但請求沒有被靜態檔案對應接走，落到 Django 的 404 頁。新增 `catalog.views.public_image`，只送出 `listings/`、`covers/` 裡檔名符合格式的圖片 |

## 資安審查找到的問題與處理

送審前由另一個 agent 對整個專案做唯讀的資安審查（權限、上傳檔案、注入、CSRF、轉址、設定、寄信、相依套件）。

| 嚴重度 | 問題 | 處理 |
| --- | --- | --- |
| 高 | 任何人都能大量註冊或重寄驗證信，用光 Gmail 每天的寄信額度；暱稱原樣放進驗證信，可被拿來寄釣魚內容 | 同一個 IP 每小時最多註冊 5 次；每位使用者每分鐘 1 封、每天 3 封驗證信；全站每天最多 300 封；驗證信不再放暱稱 |
| 中 | 登入沒有次數限制（猜密碼） | 同一個 Email 15 分鐘內失敗 5 次、或同一個 IP 失敗 20 次，暫停登入 15 分鐘；前台與後台登入都適用 |
| 中 | 爭議證據照片（可能拍到收件資訊）知道網址就能開 | 改由檢查權限的網址提供（只有該訂單的買賣雙方與管理員）；部署時 `media/disputes/` 不對應成公開的靜態檔案 |
| 中 | 上傳的照片保留 EXIF，可能含拍攝地點的 GPS 座標 | 存檔前重新編碼：依方向轉正、去掉 EXIF、最長邊縮到 1600 px（刊登照片、封面、爭議證據） |
| 中 | 後台訂單清單可用網址參數（例如 `?recipient_name__startswith=王`）一個字一個字試出收件資訊 | 收件欄位一律不能當篩選條件 |
| 中 | 很大的上傳請求會先完整寫到暫存區，可以塞滿免費主機的空間 | 超過 32 MB 的請求直接拒絕（413）；照片縮小後也減少佔用 |
| 低 | 使用者無法修改密碼 | 新增「修改密碼」（需要目前的密碼） |
| 低 | 沒有設定代理標頭時，驗證連結可能是 http | 驗證連結使用 `DJANGO_SITE_URL` |
| 嚴重 | GitHub Dependabot 回報 Django 5.2.19 有 7 個已知漏洞（含 1 個嚴重的 SQL 注入、1 個高風險） | 升級到 Django 5.2.20（全部已修正），581 個測試通過 |

`manage.py check --deploy`（DEBUG 關閉、代理標頭開啟）只剩 HSTS 的子網域與 preload 兩個提醒；網站在 `*.pythonanywhere.com` 的子網域下，不能也不需要設定。

## 審查者的建議

以下依 MushroomAdy 在 PR #17 的留言整理，都還沒有處理：

- 首次註冊寄驗證信時，也套用每分鐘一封的限制（目前只有重新寄送有）。
- 次數限制改用 Redis 等共用快取，伺服器重新啟動時計數才不會歸零。
- 把資料庫備份檔加入 `.gitignore`，避免誤上傳個資。

## 送審時沒有處理的事

- 註冊頁會說出某個 Email 已經註冊過；未驗證的帳號不會過期，可以先佔用別人的 Email。
- 沒有「忘記密碼」（需要寄信與次數限制，之後再做）。
- Email 驗證在點開連結（GET）時就完成，信箱的連結掃描器可能自動完成驗證。
- 傳訊息與收藏只要求登入，沒有次數限制。
- 任何管理員都能把其他使用者改成管理員或把其他管理員停權。
- 沒有設定 Content-Security-Policy；PythonAnywhere 直接提供的靜態檔案不經過 Django，沒有安全標頭。
- 次數限制的計數存在單一行程的記憶體，網站重新載入時歸零；跑多個行程時要改用共用的 cache。
- 相依套件沒有用 `pip-audit` 掃描（執行被權限設定擋下，留給人類執行）；GitHub Dependabot 回報的 Django 漏洞已升級修正。
- PythonAnywhere 免費帳號沒有排程功能（部署後才發現，README 原本寫錯），期限處理目前要手動執行；替代做法由人類決定。
- repo 根目錄有兩個資料庫備份檔（含密碼雜湊與個資）沒有列在 `.gitignore`；這次沒有提交，也沒有刪除。

## AI 推測或錯誤的地方

- 次數限制的數字（登入 5 次與 20 次、註冊每小時 5 次、驗證信每天 3 封、全站每天 300 封、照片最長邊 1600 px、請求 32 MB）都是 agent 訂的，規格沒有。
- 以 Email 計數的登入限制，別人可以故意輸錯密碼讓某個帳號暫停登入 15 分鐘；agent 判斷比不限制的風險小。
- 執行測試時次數限制的 cache 換成不保存資料的 DummyCache（`settings.py` 以 `sys.argv` 判斷），測試次數限制的測試自己換回 LocMemCache。
- 「修改密碼」不在規格中，是上線後的需要而新增。
- 部署後只測過 `/static/`，沒有用真的照片測 `/media/listings/`，所以照片 404 是使用者發現的。對應沒有生效的原因沒有證實（推測是設定時資料夾還不存在）。 修正（`74faa52`）更新到線上後，使用者於 2026-12-16 確認照片已顯示；封面上傳還沒有在線上測過。
- PythonAnywhere 的代理會轉送 `X-Forwarded-Proto`、`X-Real-IP` 原本是 agent 的假設；部署後實測：HTTPS 沒有重複轉址，偽造 IP 標頭繞不過登入次數限制，不同 IP 分開計數。

## 花費時間

- 人類審查：約 50 分鐘
- 備註：
