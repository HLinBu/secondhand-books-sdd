# HW5 設計審查（Part B）對話紀錄（節錄）

> 節錄整理版，非逐字紀錄。原始匯出檔由使用者保存。
> 分成兩段對話：第一段是 agent 的設計審查（2026-12-07），第二段是實作建議 #1（2026-12-08）。
> 使用者訊息的時間沒有記錄，只標日期；有工具紀錄可查的時間另外標明，時區為 UTC+8。

## 第一段：設計審查（2026-12-07）

### 使用者

以下為 prompt 原文：

```text
請以 reviewer 的身分審查這個 repo 的設計，不要修改任何檔案。

輸入材料：
- 模組清單：specs/001-secondhand-book-marketplace/plan.md
- 類別與關聯：specs/001-secondhand-book-marketplace/data-model.md
- 介面：specs/001-secondhand-book-marketplace/contracts/
- 預定的實作：specs/001-secondhand-book-marketplace/tasks.md
- 現有程式碼：apps/、config/

請針對 coupling、cohesion、information hiding、SOLID 四個角度審查。
每個問題請列出：
1. 元素（哪個類別、函式或模組）
2. 違反的原則
3. 為什麼重要
4. 具體的修改方式
5. 一個能抓到 regression 的單元測試

請至少提出 8 個問題並編號。你只是 reviewer，接受或否決由我們團隊決定。
不要讀取或輸出任何密碼、金鑰或個人資料。
```

### Agent

審查 commit `ac738a8`，沒有修改 repo 內任何檔案，沒有讀取 `.env`。提出 12 個問題，每個都附修改方式與單元測試。
問題 1、2 依據已存在的程式碼，問題 3 到 12 依據 `tasks.md` 預定的設計。

完整輸出保存在 `docs/hw5/agent-design-review.md`。

## 第二段：實作建議 #1（2026-12-08）

### 使用者

請幫我閱讀目前裡面的文件，並且幫我做完 hw5 的 partB，在開始製作之前請列出接下來要做什麼、還差甚麼。

### Agent

- 工具：`Read` HW5 作業說明、設計審查結果、design-review log 草稿
- 工具：`git fetch origin`（本機的 `origin/main` 更新到 `ac738a8`）
- 工具：`manage.py test`（修改前 8 個測試通過）

列出現況：設計審查與 log 草稿已完成，還缺「至少 1 個 Accept 的修改實作完成並跑過測試」、測試執行紀錄，以及 log 的證據欄。
需要團隊處理的：確認每一項決定、是否 commit 與 push。

接著開始實作建議 #1：

- 工具：`git switch -c feat/hw5-design-review origin/main`
- 工具：`Write apps/accounts/tests/test_role_permissions.py`
- 工具：`manage.py test apps.accounts`（新測試在未修改的程式碼上執行，6 個失敗）
- 工具：修改 `apps/accounts/models.py`；`Write apps/accounts/backends.py`；`Edit config/settings.py`
- 工具：`manage.py makemigrations accounts`、`manage.py check`
- 工具：`git worktree add`（在暫存資料夾取出 `ac738a8`，只放入新測試檔，重跑一次作為修改前的紀錄，之後移除）
- 工具：`manage.py test`（19 個測試通過）

建議 #1 已實作，**還沒 commit**：

- `is_staff` 改成由 role 推導的 property；`is_superuser` 固定為 False；兩個欄位由 migration 刪除
- 新增 `RolePermissionBackend`，管理員的權限依 role 計算，`AdminLog` 只給檢視權限
- 新測試在 `ac738a8` 上 6 個失敗，修改後全專案 19 個通過

我自己做的決定：

1. 沒有照建議改用 `Group("管理員")`。群組成員也是存起來的副本，`update(role=...)` 一樣不會同步，所以改由 backend 依 role 計算
2. `is_superuser` 設成類別常數 `False`，資料庫不再有這一欄
3. 唯讀的 model 列在 `settings.ADMIN_ROLE_VIEW_ONLY_MODELS`，accounts 不需要認識 backoffice

### 使用者

好，commit

### Agent

- 工具：`git add`（只加入這次修改的 5 個檔案）、`manage.py test`、`git commit`（`c030dfb`，2026-12-08 08:35）

沒有 push。暫時的設計預覽頁 `/_design/` 沒有進這個 commit。

### 使用者

好，push

### Agent

- 工具：`git push -u origin feat/hw5-design-review`

### 使用者

好，開 PR

### Agent

- 工具：`gh pr view 8`（參考先前 PR 的寫法）
- 工具：`gh pr create`（PR #9，2026-12-08 08:46）

這個 repo 沒有設定 CI，PR 上沒有自動檢查。

### 使用者

確認 log 的 12 項決定與理由。都沒問題，理由簡單幫我想一下就好。

也幫我做：合併後本機 db.sqlite3 要跑 manage.py migrate。

以及幫我做：tasks.md 的 T007 和 docs/reviews/05-implement-1.md 還寫著舊做法；這個 PR 也沒有新增 docs/reviews/、docs/transcripts/ 的紀錄。

### Agent

- 工具：備份本機 `db.sqlite3`（放在 repo 外），`manage.py migrate`（套用 `accounts.0002`）
- 工具：`manage.py shell`（確認原有的管理員帳號仍可進後台，對 `AdminLog` 只有檢視權限）
- 工具：`Edit specs/001-secondhand-book-marketplace/tasks.md`（T007 改成現在的做法）
- 工具：`Edit docs/reviews/05-implement-1.md`（補記做法已被取代）
- 工具：`Write docs/reviews/06-hw5-design-review.md`、`docs/transcripts/06-hw5-design-review.md`
- 工具：複製設計審查的完整輸出到 `docs/hw5/agent-design-review.md`

12 項決定定稿：Accept 8 項（#1、2、3、4、6、7、8、10），Reject 4 項（#5、9、11、12），理由簡化後寫進 `docs/reviews/06-hw5-design-review.md`。

紀錄文件**還沒 commit**，`docs/reviews/06-hw5-design-review.md` 的審查者、結果與審查時間還沒填。

### 使用者

審查者填林碩斌。結果與花費時間請直接填入。

### Agent

- 工具：`Edit docs/reviews/06-hw5-design-review.md`（審查者林碩斌、結果「修改後核准」、審查時間約 15 分鐘）
- 工具：`manage.py test`
- 工具：`git commit`、`git push`（`b86d5d9`）
- 工具：`gh pr view 9`（PR #9 已在 2026-12-08 08:47 由 HLinBu 合併，只含 `c030dfb`）
- 工具：`gh pr create`（PR #10，只含紀錄文件）
- 工具：`Edit` 本紀錄與 `docs/reviews/06-hw5-design-review.md`（補上 PR #10 的連結與實際經過）

我原本以為 PR #9 還開著，紀錄文件 push 之後才發現它已合併，所以紀錄文件沒有進到 PR #9，改由 PR #10 提交。
