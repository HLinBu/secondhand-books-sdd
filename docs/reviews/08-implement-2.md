# 階段 5 Review：Implement-2（User Story 1 至 7）

| 欄位 | 內容 |
| --- | --- |
| 階段 | 5. Implement，Implement-2：US1 至 US7 的頁面、表單、後台與期限處理指令（T020 至 T084，T080 部分完成） |
| 審查對象 | `apps/accounts/`、`apps/catalog/`、`apps/orders/`、`apps/backoffice/` 的 views、forms、urls、admin、templatetags、management command 與 tests；`templates/`（accounts、catalog、orders、includes、403、404）；`config/urls.py`、`config/settings.py`；migration `catalog.0002`、`orders.0002`；`tasks.md` |
| 審查者 | HLinBu |
| 審查日期 | 2026-12-09 |
| 結果（核准 / 修改後核准 / 否決） | 核准 |
| PR 連結 | https://github.com/HLinBu/secondhand-books-sdd/pull/12 |

## 送審的內容

| User Story | 內容 | 主要檔案 |
| --- | --- | --- |
| US1 帳號 | 註冊、Email 驗證連結、登入登出、個人檔案、申請刪除帳號、重新寄送驗證信 | `accounts/tokens.py`、`forms.py`、`views.py`、`urls.py`、`templates/accounts/` |
| US2 上架 | ISBN 帶入書目、建立刊登（1 到 5 張照片）、我的刊登、修改、下架 | `catalog/services.py` 的 `create_listing`、`update_listing`；`catalog/forms.py`、`views.py`、`signals.py` |
| US3 瀏覽 | 首頁搜尋與篩選（書名、作者、ISBN、分類、價格）、書籍頁、刊登詳情 | `catalog/views.py`、`templates/catalog/` |
| US4 至 US6 交易與售後 | 下單、我的訂單、訂單詳情、出貨、取貨、確認收貨、取消、爭議、互評；期限處理指令 | `orders/forms.py`、`views.py`、`management/commands/process_order_deadlines.py`、`templates/orders/` |
| US7 後台 | `LoggedModelAdmin`；使用者、書目、刊登、訂單、物流、評價、爭議、操作紀錄的後台畫面與自訂動作 | `backoffice/admin_base.py`、`backoffice/admin.py` |

- 測試：全專案 401 個通過（Implement-2 之前 88 個），`manage.py check`、`makemigrations --check` 沒有問題。
- `tasks.md`：100 項中完成 83 項。US1 至 US7 只剩 T080 的一部分（`Message`、`Favorite`、`Notification` 還沒建立）。
- 跨模組的端到端測試 `apps/orders/tests/test_end_to_end.py`：只透過頁面完成「註冊 → 驗證 → 上架 → 搜尋 → 下單 → 出貨 → 取貨 → 確認收貨 → 互評」，以及取消後重新上架、提出爭議、未驗證者不能買賣。

## 程式審查找到並已修正的問題

送審前由另外兩個 agent 做唯讀的程式審查，下列問題已修正並補上回歸測試（`catalog/tests/test_review_fixes.py`、`orders/tests/test_review_fixes.py`、`accounts/tests/test_resend_verification.py`）。

| 嚴重度 | 問題 | 修正 |
| --- | --- | --- |
| 高 | 上傳的刊登照片與爭議證據保留使用者給的檔名：內容是圖片、檔名是 `evil.html` 的檔案會被當成網頁送出（stored XSS） | 檔名改由伺服器產生（`catalog/uploads.py`，migration `catalog.0002`、`orders.0002`）；`validate_image` 也拒絕非圖片副檔名 |
| 中 | 全形數字的 ISBN 會建立第二筆相同的書目 | `normalize_isbn` 先做 NFKC 正規化，格式只接受半形數字 |
| 中 | 上架或提出爭議失敗時，交易 rollback 但已存檔的圖片留在 `media/` | 失敗時刪除已存檔的檔案 |
| 中 | 買家開啟下單頁後，賣家改價，買家會以沒看過的價格成交 | 下單頁送出買家看到的價格，`place_order` 發現不同時拒絕 |
| 中 | 期限處理遇到一筆資料不一致的訂單就中斷，之後每次執行都卡在同一筆 | 逐筆處理，失敗的記 log 並計數，指令以非零代碼結束 |
| 中 | 期限處理指令沒執行時，逾期的訂單仍可出貨、仍可提出爭議 | `ship`、`open_dispute` 檢查期限，訂單詳情也不顯示這兩個按鈕 |
| 中 | 驗證連結過期或信件遺失後，帳號永遠不能交易，也不能用同一個 Email 重新註冊 | 新增「重新寄送驗證信」（`accounts/resend-verification/`，只接受 POST） |
| 低 | 解壓縮炸彈圖片、勾選清除但沒有封面、超長搜尋字串、沒有物流紀錄的取貨、重複送出評價、`--now ""` 會造成 500 或錯誤行為 | 各自轉成 `ValidationError` 或表單錯誤 |
| 低 | `create_listing` 的 `listing_data` 可以指定狀態與賣家 | 只取書況說明與價格兩個欄位 |
| 低 | 已下架的刊登仍公開可看 | 已下架的刊登只有賣家看得到；交易中、已售出仍可看（訂單頁會連過去） |
| 低 | 可以評價已刪除帳號的對方 | 拒絕，並不顯示評價按鈕 |
| 低 | 刪除帳號後，Django 內建的後台紀錄仍存有「暱稱（Email）」 | `delete_account` 一併刪除那位使用者的內建紀錄（NFR-008） |
| 低 | 手機相機的 MPO 格式 JPEG 被拒絕 | 視為 JPEG |

## 送審時沒有處理的事

- 評價頁只有星等與文字，沒有檢舉或修改評價的功能（規格沒有）。
- 書籍頁的刊登沒有分頁。
- 上傳檔案的大小與張數在 Django 收完整個請求後才檢查；已設定一次最多 10 個檔案，請求大小的上限要在正式的網頁伺服器設定。
- 爭議證據照片放在 `media/`，知道網址就能開啟（只有開發模式會提供 `media/`）。若要限制只有當事人與管理員能看，要改成經過權限檢查的 view。
- 被停權的使用者沒有在後台解除停權的方式（規格沒有這個操作）。
- 後台的裁決與刪除帳號從清單的動作選單直接執行，沒有確認頁。
- 註冊頁會透露某個 Email 是否已註冊；登入與註冊沒有次數限制。

## AI 推測或錯誤的地方

- US1、US2 與 US3、US4 至 US6、US7 由四個 agent 同時撰寫，各自只改自己模組的檔案；整合、程式審查後的修正與端到端測試由主要的 agent 進行。共用的網址名稱、表單排版（`templates/includes/form_fields.html`）與範本工具（`accounts/templatetags/ui.py`）在分工前先建立。
- 所有後台畫面都放在 `apps/backoffice/admin.py`，不在各 app 的 `admin.py`：accounts 有測試要求不能依賴其他 app，而後台動作要呼叫 `backoffice.operations`。
- 後台權限的設計：訂單、物流、評價、爭議、操作紀錄只能看，不能新增或修改（資料只由 service 寫入）；使用者不能新增或刪除，刪除只能透過「執行刪除帳號申請」；刊登只能看、下架、刪除；書目可修改但 ISBN 唯讀。收件資訊在後台完全不顯示。
- Django 內建的「群組」後台畫面已取消註冊：專案的權限只由 role 決定，在群組畫面的操作也不會寫入操作紀錄。
- 註冊後不會自動登入；未驗證的使用者可以登入，但不能上架或下單。Email 不分大小寫。
- 驗證連結的有效期限沿用 Django 的 `PASSWORD_RESET_TIMEOUT`（3 天），只能使用一次。
- ISBN 會去掉連字號與空白、`x` 轉大寫；新書目的 ISBN 必須是 10 或 13 碼，不驗算檢查碼。
- 刊登建立後只能修改書況說明與價格，照片不能更換。書況說明最多 2000 字、價格最高 1,000,000 元，是 agent 訂的上限，規格沒有。
- 訂單列表分買家、賣家兩個分頁，沒有分頁功能；管理員開啟訂單詳情會得到「沒有權限」，要從後台查看。
- 期限的邊界：剛好滿 3 天就算逾期。`--now` 沒有時區時視為台北時間。
- 新增了「重新寄送驗證信」，規格的系統操作沒有這一項。
- 錯誤：分工時給 US1 的 agent 的規格寫「網址是 `verify/<uidb64>/<token>/`」，`contracts/pages.md` 寫的是 `/accounts/verify/<token>/`，兩份文件不一致；實作依 `tasks.md`。
- 限制：子 agent 沒有在瀏覽器檢查畫面；主要的 agent 只在瀏覽器確認了後台首頁、爭議清單與爭議詳情。畫面的樣式另由 UI/UX 的修改處理。

## 花費時間

- 人類審查：約 30 分鐘（事後由 agent 估計，非實際紀錄）
- 備註：
