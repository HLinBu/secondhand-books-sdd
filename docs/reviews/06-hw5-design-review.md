# HW5 設計審查 Review：建議 #1（後台權限由 role 推導）

| 欄位 | 內容 |
| --- | --- |
| 階段 | 5. Implement 的修改（HW5 Part B：AI 設計審查），在 Implement-1 之後 |
| 審查對象 | `apps/accounts/models.py`、`apps/accounts/backends.py`、`apps/accounts/migrations/0002_remove_stored_admin_flags.py`、`apps/accounts/tests/test_role_permissions.py`、`config/settings.py`，以及 `tasks.md`（T007）、`docs/reviews/05-implement-1.md`、`docs/hw5/agent-design-review.md` |
| 審查者 | 林碩斌 |
| 審查日期 | 2026-12-08 |
| 結果（核准 / 修改後核准 / 否決） | 修改後核准 |
| PR 連結 | https://github.com/HLinBu/secondhand-books-sdd/pull/9 （程式碼，已合併）、https://github.com/HLinBu/secondhand-books-sdd/pull/10 （紀錄文件） |

## 背景

HW5 Part B 要求把設計交給 AI agent 審查，由團隊決定每一項建議，並至少實作一項。
Agent 以 reviewer 身分審查 commit `ac738a8`，提出 12 項建議，原文見 `docs/hw5/agent-design-review.md`。

## 核准的內容

- 12 項建議的決定如下。Accept 8 項，Reject 4 項。

| # | AI 建議 | 原則 | 決定 | 理由 |
| --- | --- | --- | --- | --- |
| 1 | `is_staff` 由 role 推導；管理員不等於 superuser | Information hiding、單一事實來源 | Accept（做法有調整） | 用 `update()` 改角色時 `is_staff` 不會跟著變；superuser 會跳過權限檢查，`AdminLog` 無法保證唯讀 |
| 2 | `AdminLog.actor` 改 `SET_NULL` 並加操作者快照；集中 `delete_account()` | Coupling、information hiding | Accept | 現在有操作紀錄的管理員刪不掉，與 Q-02 衝突 |
| 3 | Listing 狀態只由 catalog services 改寫；狀態用英文代碼 | Information hiding、Law of Demeter | Accept | 三個 app 都直接改 `Listing.status`，沒有人檢查轉換是否合法 |
| 4 | 平均評價移到 orders，消除 accounts ↔ orders 循環依賴 | ADP、DIP | Accept | accounts 是最底層模組，不應依賴 orders |
| 5 | 拆分 orders（services 套件，或 Review 獨立成 app） | SRP、cohesion | Reject | Review、Dispute 都依附訂單，拆開只會增加跨 app 依賴；檔案太大時再拆 |
| 6 | `Order.recipient_info_for(viewer)` 集中收件資訊的顯示規則 | Information hiding、SRP | Accept | 個資規則只寫在一個 view，其他頁面漏擋就是個資外洩 |
| 7 | 轉換表資料化、事件拆細，由 service 擁有交易邊界 | OCP、cohesion | Accept | Shipment 建立失敗時，訂單不應該已經變成「運送中」 |
| 8 | 管理操作寫成帶 `actor` 的 service，admin action 只負責轉接 | SRP、DRY | Accept | 規則寫在 admin 裡無法重用與測試，也容易漏寫操作紀錄 |
| 9 | `listing_published` 改用 `on_commit` 送出 | Temporal coupling | Reject | 留在交易內，刊登與通知一起成功或失敗；receiver 只有一個，不值得增加複雜度（YAGNI） |
| 10 | 新增 `User.can_trade`，decorator 與 service 共用 | Information hiding、DRY | Accept | 「誰可以交易」的規則只寫一次，之後修改不會漏 |
| 11 | 移除 `Order.seller` | Cohesion、資料一致性 | Reject | `Order.seller` 是下單當下的快照，和 `price` 一樣；由 `place_order()` 從 listing 帶入 |
| 12 | `User` 拆出 `Profile` | SRP | Reject | MVP 欄位很少，拆開只多一次 join（YAGNI、KISS） |

- 建議 #1 的實作（commit `c030dfb`）：
  - `is_staff` 改成由 role 推導的 property，移除 `save()` 的同步邏輯。
  - 不使用 superuser，`is_superuser` 固定為 False，兩個欄位由 migration `0002` 刪除。
  - `RolePermissionBackend` 依 role 計算管理員的權限；`AdminLog` 只給檢視權限。
  - 測試：新增 11 個。修改前在 `ac738a8` 上 6 個失敗，修改後全專案 19 個通過；`manage.py check` 沒有問題。
- 其餘 7 項 Accept 的建議尚未實作，留到對應的 task 進行。

## 修改或否決的內容與原因

| 項目 | 處理（修改 / 否決） | 原因 |
| --- | --- | --- |
| 建議 #1 的「改用 `Group("管理員")` 授予權限」 | 修改 | 群組成員也是存在資料庫的副本，`update(role=...)` 同樣不會同步。改成查詢權限時依 role 計算，role 是唯一來源 |
| 建議 #5、#9、#11、#12 | 否決 | 見上表的理由 |
| 12 項決定的理由 | 修改 | 審查者要求理由寫得簡短，每項縮成一兩句 |
| `tasks.md` T007 | 修改 | 原本寫「`is_staff` 在 `save()` 時依 role 設定」，改成現在的做法 |
| `docs/reviews/05-implement-1.md` | 修改 | 在「管理員同時取得 `is_staff` 與 `is_superuser`」後補記已被這次修改取代 |

## AI 推測或錯誤的地方

- 12 項建議的決定與理由由 agent 起草建議版本，審查者確認「都沒問題」後採用。理由的文字由 agent 撰寫。
- 建議 #3 到 #12 是 agent 依 `tasks.md` 的文字提出的，當時對應的程式碼還不存在。
- 不採用 Group、改用 `RolePermissionBackend`，是 agent 實作時提出的做法。
- `is_superuser` 的處理方式由 agent 決定：設成類別常數 `False`，讓 `PermissionsMixin` 的欄位不被繼承，資料庫也沒有這一欄。
- 設定名稱 `ADMIN_ROLE_VIEW_ONLY_MODELS` 與「管理員擁有全部權限，唯讀 model 只給 view」的規則由 agent 決定。之後若新增權限較低的角色，要另外列出它允許的權限。
- 限制：個別授予使用者或群組的權限仍會生效。若有人直接把 `change_adminlog` 授予某位管理員，權限系統會放行；`AdminLog` 模型本身的 `save()`、`delete()` 仍會拒絕。
- 錯誤：實作說明的初稿把「修改前就通過的測試」寫成 6 個，實際是 7 個，提交前已更正。
- 流程：commit、push、開 PR 都是使用者在對話中同意後才執行。PR #9 只有程式碼，合併後才補上本紀錄與 transcript，另開 PR #10 提交，和先前各階段「紀錄與產出一起提交」的順序不同。
- 錯誤：agent 沒有先確認 PR #9 的狀態，就把紀錄文件 push 到同一個分支，push 之後才發現 PR #9 已合併，改開 PR #10。
- 本機開發用的 `db.sqlite3` 已套用 migration `0002`，套用前的備份放在 repo 外。

## 花費時間

- 人類審查：約 15 分鐘（事後由 agent 估計，非實際紀錄）
- 備註：
