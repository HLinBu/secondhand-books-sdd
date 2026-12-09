# Implement-3（US8、US9 與 Polish）對話紀錄（節錄）

> 節錄整理版，非逐字紀錄。原始匯出檔由使用者保存。日期為 2026-12-09，使用者訊息的時間沒有記錄。

### 使用者

這樣目前還有剩甚麼嗎

### Agent

- 工具：`Grep` `tasks.md` 未完成的項目、審查紀錄中「待填」的欄位

回覆：剩 17 項：US8（T085 至 T088）、US9（T089 至 T094）、T080 的一部分、Polish（T095 至 T100）；另外三份審查紀錄的人類欄位待填。

### 使用者

幫我把 US8、US9 和 Polish 做一做

### Agent

- 工具：`Read` `tasks.md` 的 Phase 10 至 12、`contracts/system-operations.md` 的 OP-28 至 OP-31、`pages.md`、`templates/base.html`、`catalog/listing_detail.html`、`book_detail.html`、`backoffice/admin.py`
- 工具：`git switch -c feat/implement-3`（從合併 #12、#14 後的 main）
- 工具：建立共用的插入點：`config/urls.py` 引入 messaging、favorites 的 `urls.py`；`settings.py` 加入未讀通知數的 context processor；刊登頁、書籍頁、導覽列各 include 一個由 US8、US9 填寫的範本
- 工具：`manage.py test`（401 個通過）

分成三個子 agent 同時進行，各自只改自己的檔案、不 commit：US8（`apps/messaging/`、`templates/messaging/`）、US9（`apps/favorites/`、`templates/favorites/`）、Polish（README、展示資料指令、T098 的唯讀檢查）。

- 子 agent 回報：US8 47 個測試、US9 41 個測試、展示資料 10 個測試通過；README 完成；T098 找到範例密鑰照抄也能啟動、`DJANGO_DEBUG` 只接受 `True`、根目錄有未忽略的個人檔案
- 工具：`Edit apps/backoffice/admin.py`（註冊站內訊息、收藏、通知為唯讀；爭議頁列出該刊登的訊息），並修改 `test_access.py`、`test_ruling.py`
- 工具：`Edit config/settings.py`（拒絕範例密鑰；`DJANGO_DEBUG` 接受 `1`、`yes`、`on`），新增 `test_settings_security.py`
- 子 agent：唯讀的程式審查（US8、US9 與後台）
- 工具：在 repo 外的驗證用資料庫執行 `migrate`、`seed_demo_data`，啟動開發伺服器
- 工具：用瀏覽器以 375px 寬度、測試帳號操作收藏、傳訊息、回覆、到貨通知；賣家上架同一書目改用 `catalog.services.create_listing`（上傳照片無法在瀏覽器工具中操作）
- 工具：修正手機版的通知內容截斷與選單收合時的未讀提示（`site.css`、`base.html`、`notification_list.html`）
- 工具：逐頁檢查 375px 寬度下沒有內容超出畫面
- 子 agent：把 quickstart 的 6 個驗收情境寫成自動測試（29 個，全部通過，沒有找到產品問題）
- 工具：依程式審查修正已下架刊登的通知、非 ASCII 收件者、登入逾時後收藏、含連字號的 ISBN、Windows 上的測試編碼，補上回歸測試
- 工具：`Edit README.md`（密鑰與 DEBUG 的說明、依賴方向）
- 工具：`manage.py test`（546 個通過）、`check`、`makemigrations --check`
- 工具：更新 `tasks.md`（100 項全部完成）
- 工具：`Write docs/reviews/10-implement-3.md`、本紀錄

repo 根目錄的期中專題 PDF、Bonus 報告 docx、`.claude/launch.json` 與暫時的 `/_design/` 預覽頁不提交。
