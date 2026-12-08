# HW5 Part B：AI Agent 設計審查結果

- **審查對象**：`secondhand-books-sdd`（二手書交易平台 MVP），commit `ac738a8`（main，Implement-1 已合併）
- **審查者**：Claude Code（Claude Opus 5.5），以 reviewer 身分審查，未修改 repo 內任何檔案
- **日期**：2026-12-07
- **審查角度**：coupling（耦合）、cohesion（內聚）、information hiding（資訊隱藏）、SOLID
- **未讀取的內容**：`.env`；`config/settings.py` 中與密鑰相關的行已遮蔽，沒有讀取其值

## 使用的 prompt（原文）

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

## 讀過的材料

| 類別 | 檔案 |
| --- | --- |
| 模組清單 | `specs/001-secondhand-book-marketplace/plan.md` |
| 類別與關聯 | `specs/001-secondhand-book-marketplace/data-model.md` |
| 介面 | `contracts/system-operations.md`、`contracts/pages.md` |
| 預定實作 | `tasks.md`；補充參考 `research.md` |
| 現有程式碼 | `apps/accounts/`（`models.py`、`managers.py`、`decorators.py`）、`apps/backoffice/`（`models.py`、`services.py`、`tests/`）、`apps/catalog/`（`validators.py`、`tests/`）、`config/urls.py`、`config/settings.py`（密鑰行已遮蔽） |

目前只有 Phase 1、2 寫成程式。問題 1、2 針對**已存在的程式碼**；問題 3 到 12 針對 **tasks.md 預定的設計**，可以在實作前修正。

---

## 問題總覽

| # | 元素 | 原則 | 依據 |
| --- | --- | --- | --- |
| 1 | `User.save()` 由 role 同步 `is_staff`、`is_superuser` | Information hiding、單一事實來源 | 現有程式碼 |
| 2 | `AdminLog.actor` 的 `PROTECT` 與 Q-02、T080 衝突；`target` 為自由文字 | Coupling、information hiding | 現有程式碼 + T080 |
| 3 | `orders` 直接改寫 `Listing.status` | Information hiding、coupling、Law of Demeter | T055、T056 |
| 4 | `User.average_rating` 讓 accounts 反向依賴 orders | 依賴方向（ADP）、DIP | T066 |
| 5 | `orders` app 與 `orders/services.py` 責任過多 | SRP、cohesion | T052–T073 |
| 6 | 收件資訊的個資規則放在 view | Information hiding、SRP | T059、T082 |
| 7 | `apply_event` 與 Shipment、Dispute 建立不在同一交易；事件名稱不足 | OCP、cohesion | T055、T056、T071 |
| 8 | 爭議裁決、刪除帳號、下架等邏輯寫在 admin action | SRP、DRY | T079、T081、T083 |
| 9 | `listing_published` 訊號在交易內送出 | Temporal coupling | T038、T092 |
| 10 | 「Email 已驗證才能交易」的規則散在呼叫端 | Information hiding、DRY | T017、T056 |
| 11 | `Order.seller` 與 `Order.listing.seller` 重複 | Cohesion、資料一致性 | T052 |
| 12 | `User` 同時負責身分驗證與市集狀態 | SRP | T007、T066 |

---

## 1. `User.save()` 由角色同步 `is_staff` 與 `is_superuser`

**元素**：`apps/accounts/models.py:50-54` 的 `User.save()`、`User.role`、`is_staff`、`is_superuser`

**違反的原則**：Information hiding、單一事實來源（single source of truth）

**為什麼重要**
- 「是不是管理員」同時存在 `role`、`is_staff`、`is_superuser`、`is_admin_role` 四個地方，只靠 `save()` 保持一致。`User.objects.filter(...).update(role=...)`、`bulk_update()`、migration 或 fixture 都不會呼叫 `save()`，三個欄位會不一致。
- `is_superuser=True` 代表**跳過所有權限檢查**。依 T084，`AdminLog` 在後台應為唯讀，但 superuser 的 `has_perm()` 一律回傳 True。唯讀能否成立，完全取決於每個 `ModelAdmin` 有沒有覆寫 `has_change_permission()`、`has_delete_permission()`。以後若要加一個權限較低的角色（例如客服），也沒有空間。

**修改方式**
- 讓 `role` 成為唯一的事實來源：把 `is_staff` 改成 property（Django admin 只讀取屬性，不要求一定是欄位），刪除 `is_staff` 欄位，或至少不再在 `save()` 寫入。
- 不要讓管理員等於 superuser。改用一個 `Group("管理員")` 授予需要的 model 權限，`AdminLog` 只給 `view` 權限，唯讀就會由權限系統保證。

```python
@property
def is_staff(self):
    return self.role == self.Role.ADMIN
```

**單元測試**

```python
def test_role_change_via_queryset_update_still_controls_admin_access(self):
    user = User.objects.create_user(email="m@example.com", password="x-Pass-123")
    User.objects.filter(pk=user.pk).update(role=User.Role.ADMIN)
    user.refresh_from_db()
    self.assertTrue(user.is_staff)  # 目前的實作會失敗：is_staff 仍是 False

def test_admin_cannot_change_admin_log(self):
    admin = User.objects.create_superuser(email="a@example.com", password="x-Pass-123")
    self.assertFalse(admin.has_perm("backoffice.change_adminlog"))
```

---

## 2. `AdminLog.actor` 用 `PROTECT`，與 Q-02、T080 衝突；`target` 為自由文字

**元素**：`apps/backoffice/models.py:18-23`（`actor`、`on_delete=models.PROTECT`）、`target = CharField`；`tasks.md` T080

**違反的原則**：Coupling（刪除帳號的規則分散在多個 app）、information hiding

**為什麼重要**
- 現有程式碼是 `PROTECT`，T080 卻寫 `AdminLog.actor` 要改成 `SET_NULL`。在 T080 完成前，**任何有操作紀錄的管理員都刪不掉**，會丟出 `ProtectedError`。
- T080 一次修改 accounts、catalog、orders、messaging、favorites、backoffice 六個 app 的 FK。「刪除帳號時怎麼處理關聯資料」這條規則沒有一個擁有者，之後新增一個指向 User 的 FK 時很容易漏掉。
- 改成 `SET_NULL` 後，紀錄會只剩「已刪除的使用者」，看不出是哪位管理員做的。這削弱了 FR-030「記錄操作者」的稽核價值。
- `target` 是像 `"Order #12"` 這樣的自由文字，無法依物件查詢某筆訂單的所有操作紀錄，格式也全靠呼叫端自律。
- 附帶說明：Django 刪除時處理 `SET_NULL`，是透過 `_base_manager` 更新（`django/db/models/deletion.py:406`），不會經過 `AdminLogQuerySet.update()`。所以改成 `SET_NULL` 可以正常運作，但也表示「只能新增」的保證只存在於預設 manager，`_base_manager` 或 raw SQL 都能繞過。

**修改方式**
- `actor` 改成 `null=True, on_delete=SET_NULL`，另加 `actor_label = CharField`，在建立時存入操作者的 Email 或暱稱快照。
- `target` 拆成 `target_type`（ContentType FK）、`target_id` 與 `target_label` 快照，由 `record_admin_action(actor, obj, content)` 自動填入，不讓呼叫端自己組字串。
- 新增 `accounts.services.delete_account(user, actor)` 作為刪除帳號的唯一入口，集中處理「刊登下架、FK 設為空、寫入紀錄」。

**單元測試**

```python
def test_deleting_admin_keeps_log_with_actor_snapshot(self):
    admin = User.objects.create_superuser(email="a@example.com", password="x-Pass-123")
    log = record_admin_action(admin, some_order, "裁決：賣家有理")
    admin.delete()  # 目前會丟出 ProtectedError
    log.refresh_from_db()
    self.assertIsNone(log.actor)
    self.assertEqual(log.actor_label, "a@example.com")
```

---

## 3. `orders` 直接改寫 `Listing.status`

**元素**：T056 `place_order()` 中的 `Listing.objects.filter(pk=..., status="上架中").update(status="交易中")`；T055 `apply_event()` 的「刊登連動」

**違反的原則**：Information hiding、coupling、Law of Demeter

**為什麼重要**
- data-model 為 Listing 定義了自己的狀態轉換表，但依 tasks，**真正改寫 Listing 狀態的是 orders app**。catalog（賣家下架、OP-09）、backoffice（管理員下架、OP-25）、orders（交易）三處都會直接寫 `Listing.status`，沒有一個地方負責檢查 Listing 的轉換是否合法。
- orders 必須知道 catalog 內部的狀態字串，而且 T056 寫的是中文 literal `"上架中"`。現有的 `User.Role` 用英文代碼（`"member"`、`"admin"`），兩者不一致。只要改一個字，`filter(...).update()` 就會靜靜地回傳 0，所有下單都被拒絕，卻不會報錯。

**修改方式**
- 在 catalog 定義 `Listing.Status(TextChoices)`，值用英文代碼（`active`、`reserved`、`sold`、`withdrawn`），label 用中文。
- 在 `apps/catalog/services.py` 提供 `reserve_listing(listing_id) -> bool`、`release_listing(listing)`、`mark_listing_sold(listing)`、`withdraw_listing(listing, by)`，Listing 的轉換表只寫在這裡。orders 只呼叫這些函式，不 import `Listing.Status`。
- R-03 的條件更新照樣保留在 `reserve_listing()` 裡面，防止重複售出的保證不受影響。

**單元測試**

```python
def test_reserve_listing_only_succeeds_once(self):
    listing = make_listing(status=Listing.Status.ACTIVE)
    self.assertTrue(reserve_listing(listing.pk))
    self.assertFalse(reserve_listing(listing.pk))
    listing.refresh_from_db()
    self.assertEqual(listing.status, Listing.Status.RESERVED)

def test_release_rejects_listing_that_is_not_reserved(self):
    listing = make_listing(status=Listing.Status.SOLD)
    with self.assertRaises(InvalidListingTransition):
        release_listing(listing)
```

---

## 4. `User.average_rating` 讓 accounts 反向依賴 orders

**元素**：T066 在 `apps/accounts/models.py` 加入 `User.average_rating`，查詢 `Review`（`apps/orders/models.py`）

**違反的原則**：Acyclic Dependencies Principle（依賴方向）、DIP

**為什麼重要**
- orders 本來就依賴 accounts（`Order.buyer` 是 FK User）。T066 又讓 accounts 依賴 orders 的 `Review`，形成 **accounts ↔ orders 的循環依賴**。accounts 是最底層的模組，被六個 app 依賴，卻需要知道評價放在哪裡、欄位叫什麼。
- 以後若把 Review 搬到獨立的 app（見問題 5），或改成快取平均值，都必須修改 accounts。
- 這個 property 在列表頁容易造成 N+1 查詢，每顯示一位使用者就多一次 aggregate。

**修改方式**
- 把計算放在擁有 Review 的模組：`orders.services.reviews.average_rating_for(user) -> float | None`，個人檔案 view 呼叫它，再傳給範本。
- 列表頁需要時，提供 `with_average_rating(queryset)` 用 `annotate(Avg(...))` 一次算好。
- accounts 不 import orders。

**單元測試**

```python
def test_average_rating_counts_reviews_as_buyer_and_seller(self):
    user = make_user()
    make_review(reviewee=user, stars=5)   # 當賣家收到
    make_review(reviewee=user, stars=3)   # 當買家收到
    self.assertEqual(average_rating_for(user), 4.0)
    self.assertIsNone(average_rating_for(make_user()))

def test_accounts_does_not_import_orders(self):
    import pathlib, re
    for path in pathlib.Path("apps/accounts").rglob("*.py"):
        self.assertIsNone(re.search(r"apps\.orders|from \.\.orders", path.read_text("utf-8")), path)
```

---

## 5. `orders` app 與 `orders/services.py` 責任過多

**元素**：`apps/orders/`（T052 Order、T053 Shipment、T064 Review、T070 Dispute、DisputeEvidence）；`apps/orders/services.py`（`place_order`、`ship`、`pickup`、`confirm`、`create_review`、`cancel_order`、`open_dispute`）；`apps/orders/admin.py`（T082、T083）

**違反的原則**：SRP、cohesion

**為什麼重要**
- plan.md 把 orders 定義成「交易與售後」，結果 6 個 app 裡有 5 個實體集中在 orders。評價有自己的規則（14 天期限、一人一次、平均分數），爭議有自己的證據與裁決流程，跟物流的變動原因各不相同，卻放在同一個 `services.py`。
- 多人並行開發時（tasks 規劃 US5、US6 可平行），兩組人會同時修改 `orders/models.py`、`orders/services.py`、`orders/views.py`，容易發生合併衝突。
- 另一方面，backoffice app 只有 `AdminLog`，內聚度偏低（見問題 8）。

**修改方式**（取捨由團隊決定）
- 方案 A（改動小）：orders 維持一個 app，但 services 改成套件：`orders/services/{ordering,fulfilment,reviews,disputes}.py`，views 也照樣拆分。
- 方案 B：把 Review 拆成 `apps/reviews/`，依賴 orders 只讀不寫；Dispute 留在 orders，因為它會驅動訂單狀態。
- 無論選哪一種，對外只公開必要的函式（例如 `orders/services/__init__.py` 只匯出 `place_order`、`create_review` 等），內部 helper 不公開。

**單元測試**

```python
def test_review_rules_are_usable_without_fulfilment_module(self):
    from apps.orders.services.reviews import create_review  # 拆分後的路徑
    order = make_completed_order(completed_at=NOW - timedelta(days=13))
    review = create_review(order, order.buyer, stars=5, content="好", now=NOW)
    self.assertEqual(review.reviewee, order.seller)
```

---

## 6. 收件資訊的個資規則放在 view

**元素**：T059 `orders/views.py` 訂單詳情（「收件資訊只在 4 個進行中狀態顯示給賣家」）；T052 `Order.recipient_name`、`recipient_phone`、`recipient_address_or_store`；T082 `OrderAdmin`

**違反的原則**：Information hiding、SRP

**為什麼重要**
- NFR-007 是個資規則，但依 tasks，只在一個 view 裡用 if 判斷。其他會顯示 Order 的地方，例如我的訂單列表、後台 `OrderAdmin`、爭議頁、之後可能新增的匯出功能，都直接讀得到三個收件欄位，每個地方都得記得自己再檢查一次。
- 漏掉一處就是個資外洩，而且一般的功能測試不容易發現。

**修改方式**
- 在 `Order` 加 `recipient_info_for(viewer) -> RecipientInfo | None`。規則寫在這裡：賣家只在 4 個進行中狀態看得到，買家本人一律看得到，其他人一律為 None。
- 範本只使用這個方法的回傳值，不直接讀三個欄位。可以把欄位改名加底線前綴，例如 `_recipient_phone`（`db_column` 不變），讓直接讀取的程式碼一眼就看得出來。
- `OrderAdmin` 的列表不顯示收件欄位，詳情頁顯示時寫入 AdminLog。

**單元測試**

```python
def test_seller_cannot_see_recipient_after_completion(self):
    for status, visible in [
        (Order.Status.AWAITING_SHIPMENT, True),
        (Order.Status.DISPUTED, True),
        (Order.Status.COMPLETED, False),
        (Order.Status.CANCELLED, False),
    ]:
        with self.subTest(status=status):
            order = make_order(status=status)
            info = order.recipient_info_for(order.seller)
            self.assertEqual(info is not None, visible)
            self.assertIsNone(order.recipient_info_for(make_user()))
```

---

## 7. `apply_event` 與 Shipment、Dispute 的建立不在同一個交易；事件名稱不足

**元素**：T055 `apps/orders/transitions.py` 的 `apply_event(order, event, now)`；T056 `ship()`；T071 `cancel_order()`、`open_dispute()`；T083 裁決

**違反的原則**：OCP、cohesion（交易邊界）

**為什麼重要**
- R-04 把狀態轉換集中在一個入口，這個方向是對的。但 `apply_event` 只在**自己的** `transaction.atomic()` 內更新 Order 和 Listing。出貨要同時建立 Shipment，提出爭議要同時建立 Dispute 和證據照片，這些都在 `apply_event` 外面。例如 Shipment 建立失敗（託運單號為空、照片驗證失敗），訂單卻已經變成「運送中」，而且沒有物流紀錄。
- 取消原因要依「是買家還是賣家取消」決定，但事件只有「出貨前取消」一種。`apply_event` 只好多收一個 actor 參數，或由呼叫端事後補寫 `cancel_reason`。轉換表就不再是「唯一依據」，每多一種事件都得修改 `apply_event` 的內部邏輯。

**修改方式**
- 轉換表寫成資料：`TRANSITIONS = {(from_status, Event.X): Transition(to=..., listing_effect=..., stamp=..., cancel_reason=...)}`。`apply_event` 只負責查表與套用；新增事件時只加一筆資料。
- 事件拆細：`CANCEL_BY_BUYER`、`CANCEL_BY_SELLER`、`AUTO_CANCEL`、`RULE_FOR_SELLER`、`RULE_FOR_BUYER`。取消原因由表決定。
- service 函式負責交易邊界：`with transaction.atomic(): apply_event(...); Shipment.objects.create(...)`。`apply_event` 內部可以使用 `atomic()`（巢狀交易會變成 savepoint），但不能假設自己就是整個交易。

**單元測試**

```python
def test_ship_rolls_back_status_when_shipment_cannot_be_created(self):
    order = make_order(status=Order.Status.AWAITING_SHIPMENT)
    with self.assertRaises(ValidationError):
        ship(order, order.seller, method="home", tracking_number="", now=NOW)
    order.refresh_from_db()
    self.assertEqual(order.status, Order.Status.AWAITING_SHIPMENT)
    self.assertFalse(Shipment.objects.filter(order=order).exists())

def test_cancel_reason_is_determined_by_event(self):
    order = make_order(status=Order.Status.AWAITING_SHIPMENT)
    apply_event(order, Event.CANCEL_BY_SELLER, now=NOW)
    self.assertEqual(order.cancel_reason, Order.CancelReason.SELLER_BEFORE_SHIPMENT)
```

---

## 8. 爭議裁決、刪除帳號、下架等業務邏輯寫在 admin action

**元素**：T079 `apps/accounts/admin.py` 的「停權」「執行刪除帳號申請」；T081 `apps/catalog/admin.py` 的「下架」；T083 `apps/orders/admin.py` 的「裁決賣家有理／買家有理」；T078 `LoggedModelAdmin`

**違反的原則**：SRP、DRY

**為什麼重要**
- 依 tasks，前置條件（例如「有進行中訂單時不能刪除」「只能下架上架中的刊登」）、狀態變更和寫入 AdminLog 都放在各個 admin action 裡。admin 本來是展示層，現在同時承擔業務規則。
- 這些操作無法在 admin 以外重用或測試，例如之後的管理指令、seed 資料（T096）、單元測試。測試只能透過 admin 的 HTTP 請求進行，比較慢，也比較脆弱。
- FR-030 要求每一筆管理操作都要記錄，但這要靠每個 action 自己記得呼叫 `record_admin_action()`。`LoggedModelAdmin` 只涵蓋內建的新增、修改、刪除，不涵蓋自訂 action。
- backoffice app 只有 `AdminLog`，名稱是「管理」，實際的管理邏輯卻散在其他三個 app。

**修改方式**
- 每個管理操作寫成 service 函式，第一個參數是 `actor`，並在同一個交易內寫入 AdminLog：
  - `orders.services.disputes.rule_dispute(dispute, actor, ruling, now)`
  - `catalog.services.withdraw_listing(listing, by=actor)`
  - `accounts.services.suspend_user(user, actor)`、`delete_account(user, actor)`
- admin action 只做三件事：取得選取的物件、呼叫 service、把 `ValidationError` 轉成 `message_user()`。
- 可以寫一個 `@admin_operation` decorator，統一處理錯誤訊息，取代 `LoggedModelAdmin` 以外的重複程式碼。

**單元測試**

```python
def test_rule_dispute_without_admin_ui_transitions_and_logs(self):
    dispute = make_dispute()
    admin = make_admin()
    rule_dispute(dispute, admin, Dispute.Ruling.BUYER, now=NOW)
    dispute.order.refresh_from_db()
    self.assertEqual(dispute.order.status, Order.Status.CANCELLED)
    self.assertEqual(AdminLog.objects.filter(actor=admin).count(), 1)

def test_delete_account_refused_with_active_order(self):
    user = make_user(deletion_requested_at=NOW)
    make_order(buyer=user, status=Order.Status.SHIPPING)
    with self.assertRaises(ValidationError):
        delete_account(user, make_admin())
    self.assertTrue(User.objects.filter(pk=user.pk).exists())
```

---

## 9. `listing_published` 訊號在交易內送出

**元素**：T036 `apps/catalog/signals.py`；T038 `create_listing()`（「在同一交易中建立刊登與照片；完成後送出 `listing_published`」）；T092 `apps/favorites/receivers.py`

**違反的原則**：Temporal coupling（時序耦合）；DIP 的方向是對的，但錯誤會往回傳播

**為什麼重要**
- 用訊號讓 catalog 不依賴 favorites，這是好的設計。但 T038 的描述沒有說清楚「完成後」是在交易內還是 commit 之後：
  - 在交易內送出：通知的 receiver 一旦丟出例外，整筆刊登會被 rollback，**收藏功能的 bug 會讓賣家無法上架**。
  - 在交易內送出，但刊登稍後 rollback：通知已經建立，指向一筆不存在的刊登。
- 訊號是隱性的控制流程，閱讀 `create_listing()` 時看不出會建立通知。

**修改方式**
- 用 `transaction.on_commit(lambda: listing_published.send(sender=Listing, listing=listing))`，commit 之後才送出。
- receiver 內自行 try/except 並記錄 log，不讓例外傳回 catalog。
- 在 `create_listing()` 的 docstring 和 data-model 註明「上架成功後會觸發 OP-30」。

**單元測試**

```python
def test_listing_is_created_even_if_notification_receiver_fails(self):
    def broken_receiver(**kwargs):
        raise RuntimeError("boom")
    listing_published.connect(broken_receiver)
    self.addCleanup(listing_published.disconnect, broken_receiver)
    with self.captureOnCommitCallbacks(execute=True):
        listing = create_listing(seller, isbn, book_data, listing_data, photos)
    self.assertTrue(Listing.objects.filter(pk=listing.pk).exists())
```

---

## 10. 「Email 已驗證才能交易」的規則散在呼叫端

**元素**：`apps/accounts/decorators.py:8-21` 的 `verified_required`；T056 `place_order()` 再次檢查 Email 已驗證；T038 `create_listing()`

**違反的原則**：Information hiding、DRY

**為什麼重要**
- 「誰可以上架或下單」是 User 的業務規則，但目前每個呼叫端都直接讀 `user.email_verified`，decorator 一次、`place_order()` 一次，`create_listing()` 可能再一次。只要規則改變，例如「被停權或已申請刪除帳號的人也不能下單」，就要找出每個地方逐一修改，漏改的那個入口就會變成漏洞。
- decorator 寫死了 `redirect("/")` 和「才能上架或下單」的訊息，跟網址結構和特定功能耦合。用在其他頁面時，訊息會不正確。

**修改方式**
- 在 `User` 加 `can_trade` property（或 `accounts.policies.can_trade(user)`），回傳 `email_verified and is_active and deletion_requested_at is None`，具體條件由團隊依 spec 決定。
- decorator 和 service 都呼叫 `can_trade`。service 的檢查保留，作為縱深防禦，但兩邊共用同一條規則。
- `redirect("/")` 改成 `redirect(settings.LOGIN_REDIRECT_URL)` 或 `reverse("catalog:home")`；訊息改成可由參數傳入。

**單元測試**

```python
def test_can_trade_requires_verified_active_account(self):
    user = make_user(email_verified=True)
    self.assertTrue(user.can_trade)
    user.email_verified = False
    self.assertFalse(user.can_trade)

def test_place_order_and_decorator_agree_on_unverified_user(self):
    buyer = make_user(email_verified=False)
    with self.assertRaises(PermissionDenied):
        place_order(buyer, make_listing().pk, RECIPIENT)
    self.client.force_login(buyer)
    response = self.client.get(f"/listings/{make_listing().pk}/order/")
    self.assertNotEqual(response.status_code, 200)
```

---

## 11. `Order.seller` 與 `Order.listing.seller` 重複

**元素**：T052 `Order.seller`（FK User）與 `Order.listing`（FK Listing，而 `Listing.seller` 也指向賣家）

**違反的原則**：Cohesion、資料一致性（同一個事實存兩份）

**為什麼重要**
- 賣家同時存在 `Order.seller` 和 `Order.listing.seller`。只要有一個入口（admin、seed、測試 helper）沒有同步設定，就會出現「訂單的賣家跟刊登的賣家不同」，權限檢查（「訂單屬於該賣家」）會依讀取哪一個欄位而得到不同結果。

**修改方式**（兩種都合理，由團隊選擇）
- 方案 A：刪除 `Order.seller`，改用 property `order.seller` 回傳 `self.listing.seller`。
- 方案 B：保留，作為下單當下的快照（跟 `price` 同樣的道理），但只能由 `place_order()` 設定：從 listing 帶入，不接受呼叫端傳入，並加 DB 層級或 `clean()` 檢查。

**單元測試**

```python
def test_order_seller_always_matches_listing_seller(self):
    listing = make_listing()
    order = place_order(make_verified_user(), listing.pk, RECIPIENT)
    self.assertEqual(order.seller, listing.seller)
```

---

## 12. `User` 同時負責身分驗證與市集狀態

**元素**：`apps/accounts/models.py` 的 `User`（`email_verified`、`deletion_requested_at`、`nickname`）；T066 `average_rating`；問題 10 建議的 `can_trade`

**違反的原則**：SRP

**為什麼重要**
- `User` 目前同時是登入身分（Email、密碼、`is_active`）、個人檔案（暱稱、平均評價）和帳號生命週期（驗證、刪除申請）。之後只要再加市集相關的欄位，例如賣家評價、偏好的取貨門市，就會繼續擠進 User，而 User 是被每個 app 依賴的核心模型。

**修改方式**
- 把市集相關的資料移到 `accounts.Profile`（OneToOne User）：暱稱、刪除申請時間等。`User` 只保留身分驗證需要的欄位。
- 取捨：MVP 階段欄位不多，拆開會多一次 join，還要處理註冊時建立 Profile。這一條可以依 YAGNI 判斷現在不做，只要記錄觸發條件，例如「User 欄位超過 N 個」或「新增賣家專屬資料」時再拆。

**單元測試**

```python
def test_registration_creates_profile_with_nickname(self):
    user = register_user(email="n@example.com", nickname="小明", password="x-Pass-123")
    self.assertEqual(user.profile.nickname, "小明")
```

---

## 給團隊的決策紀錄表（空白，請團隊填寫）

依作業要求，以下由團隊決定接受或否決，並寫明理由。審查者不做決定。

| # | AI 建議 | 原則 | 決定（Accept/Reject） | 理由 | 證據 |
| --- | --- | --- | --- | --- | --- |
| 1 | `is_staff` 由 role 推導；管理員不等於 superuser，改用 Group 權限 | Information hiding、單一事實來源 | | | |
| 2 | `AdminLog.actor` 改 `SET_NULL` 並加快照；`target` 結構化；集中 `delete_account()` | Coupling、information hiding | | | |
| 3 | Listing 狀態轉換只由 catalog services 負責；狀態改用 TextChoices 英文代碼 | Information hiding、Law of Demeter | | | |
| 4 | 平均評價移到 orders（或 reviews），消除 accounts ↔ orders 循環依賴 | ADP、DIP | | | |
| 5 | 拆分 orders services（或把 reviews 獨立成 app） | SRP、cohesion | | | |
| 6 | `Order.recipient_info_for(viewer)` 集中個資規則 | Information hiding | | | |
| 7 | 轉換表資料化、事件拆細、service 擁有交易邊界 | OCP、cohesion | | | |
| 8 | 管理操作寫成帶 `actor` 的 service，admin action 只負責轉接 | SRP、DRY | | | |
| 9 | `listing_published` 改用 `on_commit` 送出，receiver 隔離錯誤 | Temporal coupling | | | |
| 10 | 新增 `User.can_trade`，decorator 與 service 共用 | Information hiding、DRY | | | |
| 11 | 移除 `Order.seller`，或只允許 `place_order()` 設定 | Cohesion | | | |
| 12 | 拆出 `Profile` | SRP | | | |

## 審查者備註

- 問題 1、2 依據已存在的程式碼。問題 2 引用的 Django 行為（`SET_NULL` 透過 `_base_manager` 更新），是對照 repo `.venv` 中 Django 5.2.19 的原始碼確認的。
- 問題 3 到 12 依據 tasks.md 的文字描述，實作時的細節可能不同，請以實際程式碼為準。
- 各測試是示意寫法，`make_order`、`make_listing` 等 helper 和 `Order.Status` 等名稱要依實作調整。
- 本次審查沒有執行測試，也沒有修改 repo 內任何檔案。
