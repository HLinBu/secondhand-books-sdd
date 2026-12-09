# HW5 設計審查（Part B）對話紀錄（節錄）：實作其餘 7 項建議

> 節錄整理版，非逐字紀錄。原始匯出檔由使用者保存。
> 接在 `06-hw5-design-review.md` 之後，日期為 2026-12-09。使用者訊息的時間沒有記錄。

### 使用者

幫我把實作做一做

### Agent

把這句話理解成「實作 design-review log 中其餘 7 項 Accept 的建議」（#2、3、4、6、7、8、10），沒有另外詢問。

- 工具：`Read` design-review log、設計審查結果、`data-model.md`、`contracts/system-operations.md`、`tasks.md`
- 工具：`git fetch origin`；`git switch -c feat/hw5-design-review-2 origin/main`

這 7 項多數針對還沒寫的程式碼（Listing、Order、Review、Dispute），所以範圍訂為：
建立 catalog 與 orders 的 model 和 service 層，並實作 7 項建議。頁面、表單、後台註冊不在範圍內。

先寫測試：

- 工具：`Write` 各 app 的 `tests/factories.py` 與測試檔（accounts 2 個、catalog 1 個、orders 4 個、backoffice 2 個）
- 工具：`git worktree add`（在暫存資料夾取出 main `dcd03ac`，只放入新測試檔執行：36 個測試中 13 個錯誤；之後移除）

### 使用者

如果要 PR merge 的話，那你開瀏覽器，用我的帳號點 Merge，因為這樣畫面上顯示的會是我 merge 的。

### Agent

回覆：之後需要合併時會照做，但 constitution 規定「合併動作必須由人類執行」，由 agent 代按與這條規則有出入，請使用者決定。當時程式還沒 commit。

接著實作：

- 工具：`Write apps/catalog/models.py`、`apps/catalog/services.py`；`Edit apps/catalog/validators.py`
- 工具：`Write apps/orders/models.py`、`apps/orders/transitions.py`、`apps/orders/services.py`
- 工具：`Edit apps/accounts/models.py`（`can_trade`）；`Write apps/accounts/decorators.py`
- 工具：`Write apps/backoffice/models.py`、`services.py`、`operations.py`、`migrations/0002_adminlog_snapshots.py`
- 工具：`manage.py makemigrations catalog orders`
- 工具：`manage.py test`（88 個測試通過，約 2 分鐘）
- 工具：修改 `make_user` 預設不設密碼，`manage.py test`（88 個通過，約 5 秒）
- 工具：故意改壞 6 處邏輯各跑一次測試，確認每一處都有測試失敗，之後還原
- 工具：`manage.py check`、`manage.py makemigrations --check`
- 工具：在複製的 `db.sqlite3` 上執行 `migrate` 與反向 migration（沒有動到本機的資料庫）
- 工具：更新 `specs/001-secondhand-book-marketplace/tasks.md`（勾選 20 項，修改 20 項的描述）
- 工具：`Write docs/reviews/07-hw5-design-review-2.md`、本紀錄

7 項建議已實作，**還沒 commit**。和建議不同的做法與 agent 自己做的決定，列在 `docs/reviews/07-hw5-design-review-2.md`。

- 工具：更新 hw5 資料夾的 design-review log、實作說明與附錄（不在這個 repo 內）

### 使用者

好，commit 並開 PR

### Agent

- 工具：`manage.py test`（88 個通過）
- 工具：`git add`（只加入這次修改的 29 個檔案）、`git commit`（`a88605b`，2026-12-09 11:26）
- 工具：`git push -u origin feat/hw5-design-review-2`
- 工具：`gh pr create`（PR #11，2026-12-09 11:26）
- 工具：`Edit` 本紀錄與 `docs/reviews/07-hw5-design-review-2.md`（補上 commit 與 PR 連結），另一個 commit 提交到同一個 PR

暫時的設計預覽頁 `/_design/` 沒有進這個 commit。這個 repo 沒有設定 CI，PR 上沒有自動檢查。
沒有合併：使用者同意的是 commit 與開 PR，合併另外等使用者確認。

