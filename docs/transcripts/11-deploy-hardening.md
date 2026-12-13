# 上線前強化 對話紀錄（節錄）

> 節錄整理版，非逐字紀錄。原始匯出檔由使用者保存。日期為 2026-12-13，使用者訊息的時間沒有記錄。

### 使用者

幫我上線上去，並且確認資安沒有問題

### Agent

- 工具：`manage.py check --deploy`（DEBUG 關閉）、`Read config/settings.py`
- 問使用者部署平台與寄信方式：使用者選擇 PythonAnywhere 與 Gmail SMTP
- 工具：`git switch -c feat/deploy-hardening`
- 子 agent：唯讀的整站資安審查
- 工具：修改 `config/settings.py`（網域、HTTPS、Cookie、HSTS、SMTP、`STATIC_ROOT`、錯誤紀錄、測試用 cache）
- 工具：新增 `orders.views.dispute_evidence`（爭議證據經過權限檢查才提供），後台與訂單頁改用這個網址
- 工具：新增 `accounts/throttle.py`（登入、註冊、驗證信的次數限制）、修改登入 backend 與表單、註冊與重寄驗證信的錯誤處理
- 工具：新增 `catalog/images.py`（去掉 EXIF、縮小圖片）、`config/middleware.py`（請求大小上限）；後台訂單禁止以收件欄位篩選；新增修改密碼頁
- 工具：`uv export` 產生 `requirements.txt`；更新 `.env.example`、`README.md`（部署步驟）
- 子 agent 回報資安審查結果，依結果修正（細節見 `docs/reviews/11-deploy-hardening.md`）
- 工具：`manage.py test`（581 個通過）、`check --deploy`
- 工具：`Write docs/reviews/11-deploy-hardening.md`、本紀錄

`pip-audit` 與在 `.gitignore` 加入資料庫備份檔的指令被權限設定擋下，沒有執行。
