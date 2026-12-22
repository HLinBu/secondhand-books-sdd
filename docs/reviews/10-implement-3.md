# 階段 5 Review：Implement-3（User Story 8、9 與 Polish）

| 欄位 | 內容 |
| --- | --- |
| 階段 | 5. Implement，Implement-3：US8 站內訊息（T085 至 T088）、US9 收藏與到貨通知（T089 至 T094）、T080 剩下的部分、Polish（T095 至 T100） |
| 審查對象 | `apps/messaging/`、`apps/favorites/` 的 models、migrations、services、forms、views、urls、templatetags、tests；`apps/backoffice/admin.py`（訊息、收藏、通知的後台與爭議頁的站內訊息）、`apps/backoffice/management/commands/seed_demo_data.py`；`apps/backoffice/tests/` 新增與修改的測試；`templates/messaging/`、`templates/favorites/`、`base.html`、`catalog/listing_detail.html`、`catalog/book_detail.html`；`static/css/site.css`；`config/settings.py`、`config/urls.py`；`README.md`；`tasks.md` |
| 審查者 | HLinBu |
| 審查日期 | 2026-12-09 |
| 結果（核准 / 修改後核准 / 否決） | 核准 |
| PR 連結 | https://github.com/HLinBu/secondhand-books-sdd/pull/15 |

## 送審的內容

| 範圍 | 內容 | 主要檔案 |
| --- | --- | --- |
| US8 站內訊息 | 刊登頁的「傳訊息給賣家」；買家的訊息一律送給賣家，賣家依提問者分組回覆；只有寄件者與收件者看得到 | `messaging/services.py` 的 `send_message`；`messaging/views.py`、`templates/messaging/` |
| US9 收藏與通知 | 刊登頁與書籍頁的「收藏這本書」、我的收藏（切換通知、取消收藏）、站內通知頁；新刊登上架時通知開啟通知的收藏者；導覽列顯示未讀數 | `favorites/services.py`、`receivers.py`、`views.py`、`context_processors.py`、`templates/favorites/` |
| T080 | `Message.sender`、`recipient` 為 `SET_NULL`；`Favorite.user`、`Notification.recipient` 為 `CASCADE`；後台註冊三者為唯讀；爭議頁列出該刊登的所有站內訊息 | `backoffice/admin.py` |
| T095 | `README.md`：功能、技術、本機啟動、展示資料、驗證信、測試、期限處理、專案結構與依賴方向 | `README.md` |
| T096 | `seed_demo_data`：建立測試買家A、測試賣家B、測試買家C 與 4 筆刊登；密碼只從 `--password` 或環境變數 `DEMO_PASSWORD` 取得，不印出；可重複執行 | `backoffice/management/commands/seed_demo_data.py` |
| T097 | 以 375px 寬度在瀏覽器檢查前台頁面；修正通知內容被截成一行、選單收合時看不到未讀通知 | `static/css/site.css`、`templates/base.html` |
| T098 | 檢查密鑰與本機資料：`.env.example` 的範例密鑰照抄時拒絕啟動；`DJANGO_DEBUG` 也接受 `1`、`yes`、`on` | `config/settings.py` |
| T099、T100 | 全部測試通過；quickstart 的 6 個驗收情境寫成自動測試（每個步驟一個測試） | `backoffice/tests/test_quickstart_scenarios.py` |

- 測試：全專案 546 個通過（Implement-3 之前 401 個），`manage.py check`、`makemigrations --check` 沒有問題。
- `tasks.md`：100 項全部完成。

## 驗收情境的結果（T100）

`apps/backoffice/tests/test_quickstart_scenarios.py` 依 quickstart.md 逐步執行，29 個測試全部通過。除了標明的例外，每一步都透過頁面操作，A、B、C、管理員各用一個瀏覽器工作階段（Django 測試 Client）。

| 情境 | 步驟 | 結果 | 說明 |
| --- | --- | --- | --- |
| 1 完整交易流程 | 1 至 7 | 通過 | 驗證連結從測試寄出的信件取得；互評後平均評價更新，再評一次被拒絕 |
| 2 不可重複售出 | 1、2 | 通過 | 步驟 1 不是真的多執行緒同時下單（SQLite 測試資料庫做不到），而是固定事件順序：A 已讀取刊登時 C 先完成下單，A 的下單被條件式更新擋下。賣家對自己的刊登下單得到「沒有權限」 |
| 3 期限自動轉換 | 1 至 3 | 通過 | 直接執行 `process_order_deadlines --now` |
| 4 取消與爭議 | 1 至 6 | 通過 | 爭議頁看得到刊登照片、爭議證據與雙方的站內訊息；裁決後有後台操作紀錄 |
| 5 個資、權限與後台 | 1 至 7 | 通過 | 會員開啟 `/admin/` 被導到後台登入頁；6 MB 圖片與改副檔名的文字檔都顯示原因 |
| 6 搜尋、訊息與通知 | 1 至 4 | 通過 | 另外在瀏覽器以手機寬度實際操作步驟 3、4（見下方） |

瀏覽器檢查（在 repo 外的驗證用資料庫，以測試帳號操作）：

- C 在書籍頁收藏書目並開啟通知；A 在刊登頁傳訊息（內容含 HTML 標籤，顯示為文字）；B 看到「查看買家的提問（1 位）」並回覆；B 上架同一書目後，C 的選單出現未讀數，通知頁列出一則，重新整理後標為已讀。
- 375px 寬度下逐頁檢查首頁、書籍頁、刊登詳情、訊息、下單、我的訂單、訂單詳情、上架、我的刊登、個人檔案、申請刪除帳號、收藏、通知，沒有頁面寬度超出畫面。

## 程式審查找到並已修正的問題

送審前由另一個 agent 做唯讀的程式審查（權限、CSRF、XSS、開放式轉址、資料外洩、異常輸入、N+1 查詢），沒有找到權限或 XSS 問題。下列問題已修正並補上回歸測試（`favorites/tests/test_review_fixes.py`、`messaging/tests/test_review_fixes.py`）。

| 嚴重度 | 問題 | 修正 |
| --- | --- | --- |
| 中 | 通知對應的刊登之後被下架，通知頁仍顯示刊登照片，連結點進去是 404 | 已下架時只顯示通知文字與「這筆刊登已下架」，不顯示照片與連結；訊息頁對非賣家也不顯示已下架刊登的照片 |
| 低 | 賣家回覆時，收件者欄位送出「²」這類非 ASCII 數字會造成 500 | 只接受 ASCII 數字 |
| 低 | 登入逾時後按「收藏這本書」，登入後被帶到只接受 POST 的網址（405） | 未登入時導向登入頁，登入後回到原本的頁面 |
| 低 | 書籍頁接受含連字號的 ISBN，收藏卻找不到書 | 收藏也先正規化 ISBN |
| 低 | 密鑰檢查的測試在 Windows 上讀不到子行程的中文輸出 | 子行程以 UTF-8 輸出 |

## 送審時沒有處理的事

- 收藏與通知頁沒有分頁；打開通知頁會把顯示的通知全部標為已讀。
- 賣家看到的訊息中，帳號已刪除的提問者都歸成同一組，分不出是不同的人。
- 賣家對自己的刊登下單時只看到「沒有權限」，沒有說明原因。
- T098 的檢查發現 repo 根目錄有兩個沒有列在 `.gitignore` 的個人檔案（期中專題 PDF 與 Bonus 報告 docx）與 `.claude/launch.json`；這次沒有提交，也沒有改 `.gitignore`，由人類決定。
- 後台的 unfold 畫面沒有用手機寬度檢查。

## AI 推測或錯誤的地方

- US8、US9、Polish 的 README 與展示資料由三個 agent 同時撰寫，各自只改自己的檔案；共用的網址、導覽列與刊登頁的插入點（`templates/messaging/_listing_link.html`、`templates/favorites/_favorite_button.html`、`_nav_items.html`）在分工前先建立。後台、程式審查後的修正與手機版修正由主要的 agent 進行；quickstart 的驗收測試由第四個 agent 撰寫。
- 傳訊息與收藏只要求登入，不要求 Email 已驗證：OP-28、OP-29 的前置條件只有「已登入」。
- 訊息內容最多 1000 字，是 agent 訂的上限，規格沒有。
- 刊登任何狀態都可以傳訊息（交易中、已售出時買賣雙方仍可能需要聯絡）；已下架的刊登只有賣家與已經有訊息往來的人可以繼續。
- 賣家只能回覆曾在那筆刊登提問的人，不能主動傳訊息。
- 到貨通知不通知刊登的賣家自己（OP-30 寫「每位收藏者」）。通知內容是建立當下的文字（書名與售價），之後改價不會更新。
- 取消收藏不會刪除已經收到的通知。
- 收藏預設開啟到貨通知，可以在收藏時取消勾選。
- 到貨通知仍在建立刊登的同一個交易內產生，通知建立失敗時刊登也不成立（沿用 HW5 design review #9 的決定）。
- 後台的站內訊息、收藏、通知只能看。爭議頁列出該刊登的所有訊息，不只這張訂單的買賣雙方。
- 展示資料的帳號與先前驗證用的帳號 Email 相同時會略過，不改密碼。
- 錯誤：回歸測試是在修正之後才寫，沒有先看到測試失敗。
- 限制：驗收情境 2 的同時下單不是真的多執行緒測試；子 agent 都沒有用瀏覽器，瀏覽器檢查只由主要的 agent 進行。

## 花費時間

- 人類審查：約 25 分鐘（事後由 agent 估計，非實際紀錄）
- 備註：
