# HW5 設計審查 Review：建議 #2、3、4、6、7、8、10 的實作

| 欄位 | 內容 |
| --- | --- |
| 階段 | 5. Implement 的修改（HW5 Part B：AI 設計審查），接在 `06-hw5-design-review.md` 之後 |
| 審查對象 | `apps/accounts/`（`models.py`、`decorators.py`）、`apps/catalog/`（`models.py`、`services.py`、`validators.py`、migration `0001`）、`apps/orders/`（`models.py`、`transitions.py`、`services.py`、migration `0001`）、`apps/backoffice/`（`models.py`、`services.py`、`operations.py`、migration `0002`）、各 app 的 `tests/`，以及 `tasks.md` |
| 審查者 | HLinBu |
| 審查日期 | 2026-12-09 |
| 結果（核准 / 修改後核准 / 否決） | 核准 |
| PR 連結 | https://github.com/HLinBu/secondhand-books-sdd/pull/11 |

## 背景

`06-hw5-design-review.md` 核准了 12 項建議的決定，其中 8 項 Accept，當時只實作 #1。
這次實作其餘 7 項：#2、#3、#4、#6、#7、#8、#10。建議原文見 `docs/hw5/agent-design-review.md`。

這 7 項多數針對 `tasks.md` 預定的設計，對應的程式碼原本還不存在，所以這次一併建立了
catalog 與 orders 的 model 和 service 層。頁面、表單、網址、後台註冊、期限處理指令都不在這次範圍。

## 送審的內容

| # | 建議 | 實作位置 | 回歸測試 |
| --- | --- | --- | --- |
| 2 | `AdminLog.actor` 改 `SET_NULL` 並加快照；`target` 結構化；刪除帳號集中在一個入口 | `backoffice/models.py`、`backoffice/services.py`、migration `0002_adminlog_snapshots`；`backoffice/operations.py` 的 `delete_account` | `test_deleting_admin_keeps_log_with_actor_snapshot`、`test_logs_can_be_queried_by_target_object`、`test_delete_account_keeps_records_and_withdraws_active_listings` |
| 3 | Listing 狀態只由 catalog services 改寫；狀態用英文代碼 | `catalog/models.py` 的 `Listing.Status`；`catalog/services.py` | `test_reserve_listing_only_succeeds_once`、`test_release_rejects_listing_that_is_not_reserved`、`test_other_apps_do_not_touch_listing_status` |
| 4 | 平均評價放在 orders，accounts 不依賴 orders | `orders/services.py` 的 `average_rating_for`、`with_average_rating` | `test_average_rating_counts_reviews_as_buyer_and_seller`、`test_accounts_does_not_import_orders` |
| 6 | `Order.recipient_info_for(viewer)` 集中收件資訊的顯示規則 | `orders/models.py` | `test_seller_cannot_see_recipient_after_completion`、`test_everyone_else_gets_nothing` |
| 7 | 轉換表資料化、事件拆細，service 擁有交易邊界 | `orders/transitions.py`、`orders/services.py` | `test_every_transition_in_data_model`、`test_cancel_reason_is_determined_by_event`、`test_ship_rolls_back_status_when_shipment_cannot_be_created`、`test_ship_rolls_back_status_when_database_rejects_shipment` |
| 8 | 管理操作寫成帶 `actor` 的函式 | `backoffice/operations.py`：`rule_dispute`、`withdraw_listing`、`suspend_user`、`delete_account` | `test_rule_dispute_without_admin_ui_transitions_and_logs`、`test_delete_account_refused_with_active_order` |
| 10 | `User.can_trade`，decorator 與 service 共用 | `accounts/models.py`、`accounts/decorators.py`；`orders/services.py` 的 `place_order` | `test_can_trade_requires_verified_active_account`、`test_decorator_follows_can_trade_not_its_own_rule`、`test_place_order_uses_can_trade` |

- 測試：全專案 88 個通過（修改前 19 個）。`manage.py check`、`makemigrations --check` 沒有問題。
- 修改前的紀錄：把新的測試檔放到未修改的 main（`dcd03ac`）上執行，36 個測試中 13 個錯誤。
  其中 6 個是整個測試檔無法載入（`Listing`、`Order` 等還不存在），7 個是既有程式碼的行為不符，
  例如刪除有操作紀錄的管理員會丟出 `ProtectedError`、`User` 沒有 `can_trade`。
- 順帶完成的 task（`tasks.md` 已勾選）：T033 至 T035、T047 至 T049、T052 至 T056、T062 至 T066、T068 至 T071。
  T080 完成一部分，剩下的寫在該項 task 裡。

## 與建議不同的地方

| 項目 | 建議的做法 | 實際做法 | 原因 |
| --- | --- | --- | --- |
| #2、#8 管理操作放在哪裡 | `accounts.services.delete_account`、`suspend_user`；`catalog.services.withdraw_listing(listing, by=actor)`；`orders.services.disputes.rule_dispute` | 四個管理操作都放在 `backoffice/operations.py` | 刪除帳號要查進行中的訂單、下架刊登，放在 accounts 會讓 accounts 依賴 orders 與 catalog，和 #4 衝突。改成 backoffice 依賴其他三個 app，方向只有一個；catalog 與 orders 也不需要認識 `AdminLog` |
| #2 `target_label` 的內容 | 對象的顯示文字快照 | 只存「類型 #編號」，例如「使用者 #5」 | 帳號刪除後，紀錄裡不應該留下那位使用者的 Email 或暱稱（NFR-008） |
| #6 收件欄位改名 | 可以把欄位加底線前綴（建議列為可選） | 沒有改名，只在欄位旁加註解 | 欄位名稱維持 `tasks.md` T052 的寫法；規則已集中在 `recipient_info_for` |
| #7 `ship()` 的檢查順序 | 先 `apply_event` 再建立 Shipment | 先驗證物流資料，再把轉換與建立放進同一個交易 | 驗證失敗時連記憶體中的訂單物件都不會被改到；資料庫層的失敗仍由交易 rollback，有測試涵蓋 |
| #10 `can_trade` 的條件 | 建議包含「沒有申請刪除帳號」 | `is_active and email_verified` | spec 只規定未驗證不能上架或下單（FR-002、AI-01），沒有規定申請刪除後不能交易，所以沒有自己加 |

## AI 推測或錯誤的地方

- 英文狀態代碼（`active`、`awaiting_shipment`、`not_shipped_in_time` 等）由 agent 命名，中文名稱維持 data-model 的寫法。
- 欄位長度（例如 ISBN 20、託運單號 50、收件地址 200）由 agent 決定，spec 沒有規定。
- `Review.content` 允許空白，由 agent 決定；spec 只列出「內容」欄位。
- `recipient_info_for` 對管理員回傳 None。OP-18 只規定賣家與買家；後台是否顯示收件資訊留到 T082 決定。
- `apply_event` 用條件更新（`filter(status=原狀態).update()`），兩個操作同時進行時只有一個成功。這是 agent 加的，建議裡沒有。
- `suspend_user` 拒絕停權管理員（OP-26 的前置條件「對象為一般使用者」），`delete_account` 要求有刪除申請（OP-27）。
- 管理操作檢查 `actor` 是啟用中的管理員，否則丟出 `PermissionDenied`。這是 agent 加的。
- 測試用的 `make_user` 預設不設密碼，全部測試從約 2 分鐘縮短到約 5 秒；需要測登入的測試才設密碼。
- 限制：`AdminLog`「只能新增」的保證只在預設 manager 上。Django 刪除使用者時經由 `_base_manager` 把 `actor` 設為空，這是 `SET_NULL` 能運作的原因，也表示 `_base_manager` 與 raw SQL 可以繞過。
- 限制：`Listing.status` 仍是一般欄位，Django 沒辦法阻止其他程式碼直接寫入。`test_other_apps_do_not_touch_listing_status` 以搜尋原始碼的方式檢查 accounts、orders、backoffice。
- 本機開發用的 `db.sqlite3` 還沒套用新的 migration（`backoffice.0002`、`catalog.0001`、`orders.0001`）。在複製的資料庫上試過正向與反向 migration，都成功。
- 流程：這次修改在分支 `feat/hw5-design-review-2`。使用者在對話中同意後才 commit（`a88605b`）、push、開 PR #11；當時本紀錄的審查者、日期、結果、花費時間還沒填。

## 花費時間

- 人類審查：約 20 分鐘（事後由 agent 估計，非實際紀錄）
- 備註：
