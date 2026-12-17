# 二手書交易平台

給學生買賣二手教科書與一般書籍的網站。這是軟體工程期中專題 Bonus「AI-Agent Method」的實作：
以 Spec-driven development（GitHub Spec Kit：Specify → Plan → Tasks → Implement）進行，
由 AI agent 起草規格與程式，每個階段由人類審查並以 Pull Request 合併。

需求來源是《二手書交易平台基礎規格書》（[docs/](docs/)），完整規格與設計見 [specs/](specs/001-secondhand-book-marketplace/)。

## 功能

依規格書的模組實作，6 個必做、2 個建議：

| 模組 | 內容 |
| --- | --- |
| 帳號（必做） | 註冊、Email 驗證、登入、個人檔案、申請刪除帳號 |
| 上架（必做） | 依 ISBN 帶入書目、建立刊登（1 至 5 張照片）、修改、下架 |
| 瀏覽（必做） | 依書名、作者、ISBN 搜尋；依分類、價格篩選；書籍頁 |
| 交易（必做） | 下單、出貨、取貨、確認收貨；同一筆刊登不會被賣出兩次 |
| 售後（必做） | 取消、爭議、互評；逾期自動取消或完成 |
| 管理（必做） | 後台、裁決爭議、下架、停權、刪除帳號、操作紀錄 |
| 溝通（建議） | 針對刊登的站內訊息 |
| 留存（建議） | 收藏書目、到貨站內通知 |

規格書列為「MVP 不做」的項目（線上付款、真實物流串接、競標等）不實作。

## 技術

- Python 3.12、Django 5.2 LTS，以 [uv](https://docs.astral.sh/uv/) 管理依賴
- SQLite（單一檔案 `db.sqlite3`）；上傳的照片存在本機 `media/`
- Pillow（檢查上傳圖片的實際格式與大小）、python-dotenv（讀取 `.env`）
- 後台：Django admin 加上 django-unfold 主題
- 前台：伺服器端產生頁面，Bootstrap 5.3.3 與 Bootstrap Icons 1.11.3（放在 `static/vendor/`）
- 測試：Django 內建測試框架

技術選型與設計決策見 [research.md](specs/001-secondhand-book-marketplace/research.md)。

## 本機啟動

以下步驟依 [quickstart.md](specs/001-secondhand-book-marketplace/quickstart.md)。需要先安裝 uv；Python 3.12 可由 uv 自動安裝。

### 1. 安裝依賴

```bash
uv sync
```

### 2. 建立 `.env`

```bash
cp .env.example .env
```

Windows PowerShell 用 `Copy-Item .env.example .env`。

打開 `.env`，把 `DJANGO_SECRET_KEY` 換成自己產生的隨機字串（產生方式寫在 `.env.example` 的註解裡）。
`.env` 已列在 `.gitignore`，不會提交到 Git。

| 變數 | 用途 |
| --- | --- |
| `DJANGO_SECRET_KEY` | Django 密鑰。沒有設定、或仍是 `.env.example` 的範例值時，網站不會啟動 |
| `DJANGO_DEBUG` | 本機開發設為 `True`（也接受 `1`、`yes`、`on`）；沒有設定時視為 `False`。`False` 時開發伺服器不會提供上傳的照片 |
| `EMAIL_FILE_PATH` | 驗證信存放的資料夾，預設 `sent_emails` |

### 3. 建立資料庫

```bash
uv run python manage.py migrate
```

### 4. 建立管理員

```bash
uv run python manage.py createsuperuser
```

依提示輸入 Email 與密碼。這個指令建立的是「管理員」角色的帳號（Email 視為已驗證、暱稱為「管理員」），
可以進入後台。後台權限由使用者的角色決定，不使用 Django 的 superuser 旗標。
一般使用者只能從網站註冊，註冊後一律是「一般使用者」。

### 5. 建立展示資料（選用）

```bash
uv run python manage.py seed_demo_data
```

建立驗收情境用的假資料：

- 帳號：測試買家A（`buyer-a@example.com`）、測試賣家B（`seller-b@example.com`）、
  測試買家C（`buyer-c@example.com`），都是已驗證 Email 的一般使用者
- 測試賣家B 的數筆「上架中」刊登，書目的 ISBN 是虛構的；刊登透過與網站相同的上架流程建立

程式碼不內建任何密碼。執行前先用環境變數 `DEMO_PASSWORD` 指定這三個帳號的密碼：

```bash
# macOS、Linux、Git Bash
export DEMO_PASSWORD='<自己決定的密碼>'
```

```powershell
# Windows PowerShell
$env:DEMO_PASSWORD = "<自己決定的密碼>"
```

也可以用 `--password <密碼>` 指定，但密碼會留在指令紀錄裡，建議用環境變數。
兩者都沒有時指令會拒絕執行；密碼需符合 Django 的密碼規則（至少 8 個字元、不能太常見、不能全是數字）。

這個指令可以重複執行：已存在的帳號、書目與刊登會略過並列出，不會重複建立，也不會改掉既有帳號的密碼。
執行結果只列出帳號、書目與刊登的數量，不會印出密碼。

### 6. 啟動網站

```bash
uv run python manage.py runserver
```

開啟 <http://127.0.0.1:8000/>。後台在 <http://127.0.0.1:8000/admin/>。

## Email 驗證信

網站不會真的寄信。驗證信由 Django 的檔案寄信後端存成本機檔案，放在 `.env` 的 `EMAIL_FILE_PATH`
指定的資料夾（預設是專案根目錄下的 `sent_emails/`），每封信一個 `.log` 檔。
用文字編輯器打開最新的檔案，把信裡的驗證連結貼到瀏覽器即可完成驗證。
`sent_emails/` 已列在 `.gitignore`。

## 執行測試

```bash
uv run python manage.py test
```

只跑某個 app 或某個檔案：

```bash
uv run python manage.py test apps.orders
uv run python manage.py test apps.backoffice.tests.test_seed_demo_data
```

每個 app 的測試放在自己的 `tests/` 底下。測試上傳的照片寫到暫存資料夾，不會寫進 `media/`。

## 期限處理

```bash
uv run python manage.py process_order_deadlines
```

處理逾期訂單（OP-17）：

- 下單滿 3 天未出貨 → 自動取消，刊登回到「上架中」
- 取貨滿 3 天未確認收貨 → 自動完成
- 「爭議處理中」的訂單不處理

這個指令要交給排程定時執行，例如 Windows 工作排程器或 cron（research R-05）。
有訂單處理失敗時，其他訂單仍會處理完，指令以非零的結束代碼結束，讓排程看得出需要人工檢查。

展示或測試時可用 `--now` 指定「現在時間」（ISO 格式，沒寫時區時當成台北時間），不必真的等 3 天：

```bash
uv run python manage.py process_order_deadlines --now 2026-12-04T12:00:00+08:00
```

## 部署到 PythonAnywhere

免費方案（Beginner）即可，網址是 `https://<帳號>.pythonanywhere.com`。以下 `<帳號>` 換成自己的 PythonAnywhere 帳號名稱。

1. 在 PythonAnywhere 開一個 **Bash console**，下載程式並建立虛擬環境：

   ```bash
   git clone https://github.com/HLinBu/secondhand-books-sdd.git
   cd secondhand-books-sdd
   python3.12 -m venv ~/.venvs/books
   ~/.venvs/books/bin/pip install -r requirements.txt
   ```

2. 建立 `.env`（密鑰在伺服器上產生，不經過任何人的電腦）：

   ```bash
   cp .env.example .env
   SECRET=$(~/.venvs/books/bin/python -c "from django.core.management.utils import get_random_secret_key as k; print(k())")
   sed -i "s|^DJANGO_SECRET_KEY=.*|DJANGO_SECRET_KEY=$SECRET|; s|^DJANGO_DEBUG=.*|DJANGO_DEBUG=False|" .env
   ```

   再用 PythonAnywhere 的 Files 頁面編輯 `.env`，加上（取消 `.env.example` 裡正式環境那幾行的註解並填入）：

   | 變數 | 值 |
   | --- | --- |
   | `DJANGO_ALLOWED_HOSTS` | `<帳號>.pythonanywhere.com` |
   | `DJANGO_CSRF_TRUSTED_ORIGINS` | `https://<帳號>.pythonanywhere.com` |
   | `DJANGO_SITE_URL` | `https://<帳號>.pythonanywhere.com` |
   | `DJANGO_BEHIND_HTTPS_PROXY` | `True` |
   | `EMAIL_HOST`、`EMAIL_PORT`、`EMAIL_HOST_USER`、`EMAIL_HOST_PASSWORD`、`DEFAULT_FROM_EMAIL` | 寄信用的 Gmail 與應用程式密碼 |

3. 建立資料庫、收集靜態檔、建立管理員：

   ```bash
   ~/.venvs/books/bin/python manage.py migrate
   ~/.venvs/books/bin/python manage.py collectstatic --noinput
   ~/.venvs/books/bin/python manage.py createsuperuser
   ```

   正式環境不要執行 `seed_demo_data`（展示帳號共用一個密碼且已驗證）。

4. 在 **Web** 頁面新增網站：選 Manual configuration、Python 3.12，然後設定：

   - Source code：`/home/<帳號>/secondhand-books-sdd`
   - Virtualenv：`/home/<帳號>/.venvs/books`
   - WSGI configuration file 的內容換成：

     ```python
     import os
     import sys

     sys.path.insert(0, "/home/<帳號>/secondhand-books-sdd")
     os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings"

     from django.core.wsgi import get_wsgi_application

     application = get_wsgi_application()
     ```

   - Static files（**只對應公開的資料夾**；爭議證據 `media/disputes/` 不能對應，它只經過有權限檢查的網址提供）：

     | URL | Directory |
     | --- | --- |
     | `/static/` | `/home/<帳號>/secondhand-books-sdd/staticfiles` |
     | `/media/listings/` | `/home/<帳號>/secondhand-books-sdd/media/listings` |
     | `/media/covers/` | `/home/<帳號>/secondhand-books-sdd/media/covers` |

     圖片的兩個資料夾要先建立，再按 Reload：`mkdir -p ~/secondhand-books-sdd/media/{listings,covers}`。
     對應沒有生效時，圖片改由 Django 送出（`catalog.views.public_image`），仍然看得到，只是比較慢。

   - Security：打開 **Force HTTPS**。
   - 按 **Reload**。

5. 期限處理：排程（**Tasks** 頁面）只有付費帳號能用。免費帳號要自己定期在 Bash console 執行，
   沒有執行時，逾期的訂單不會自動取消或完成；付費帳號可以把同一行設成每日排程：

   ```bash
   cd ~/secondhand-books-sdd && ~/.venvs/books/bin/python manage.py process_order_deadlines
   ```

免費帳號的網站每個月要到 **Web** 頁面按一次「Run until 1 month from today」，否則到期會停用。

更新程式時：`git pull`、`pip install -r requirements.txt`、`migrate`、`collectstatic --noinput`，再到 Web 頁面按 Reload。

`requirements.txt` 由 `uv export --no-hashes --no-dev --format requirements-txt -o requirements.txt` 產生，修改 `pyproject.toml` 後要重新產生。

## 專案結構

```text
config/              Django 設定（settings.py 從 .env 讀取密鑰）與網址總表
apps/
├── accounts/        帳號：使用者模型與角色、註冊、Email 驗證、登入、個人檔案、刪除帳號申請
├── catalog/         上架與瀏覽：書目、刊登、照片、搜尋、篩選、書籍頁；刊登狀態只能由 catalog/services.py 變更
├── orders/          交易與售後：訂單狀態轉換、出貨與取貨、取消、爭議、評價、期限處理指令
├── messaging/       溝通（建議）：針對刊登的站內訊息
├── favorites/       留存（建議）：收藏書目、到貨站內通知
└── backoffice/      管理：後台畫面、裁決、下架、停權、刪除帳號、操作紀錄、展示資料指令
templates/           共用版面與各頁面範本
static/              品牌樣式（css/site.css）與 Bootstrap 發行檔（vendor/）
specs/               Spec Kit 各階段產出
docs/                規格書、人類審查紀錄、agent 對話紀錄
```

依賴方向（箭頭指向被依賴的一方；被依賴的一方不 import 依賴它的 app）：

```text
accounts  ←  catalog  ←  orders  ←  backoffice
               ↑                       │
      messaging、favorites  ←──────────┘
```

- `accounts` 是最底層，不依賴其他 app（`apps/accounts/tests/test_dependencies.py` 檢查）。
- `catalog` 只依賴 `accounts`。上架成功時送出 `listing_published` 訊號，`favorites` 訂閱它建立到貨通知，
  所以 `catalog` 不需要知道 `favorites`。
- `orders` 依賴 `accounts`、`catalog`，透過 `catalog.services` 的函式改變刊登狀態，不直接寫入。
- `backoffice` 在最上層，依賴其他所有 app（所有後台畫面都在 `backoffice/admin.py`，爭議頁會列出該刊登的站內訊息）；
  管理員的操作都在 `backoffice/operations.py`，並寫入後台操作紀錄。其他 app 不依賴 `backoffice`。

## 文件

- 專案原則：[.specify/memory/constitution.md](.specify/memory/constitution.md)
- 需求規格：[spec.md](specs/001-secondhand-book-marketplace/spec.md)
- 實作計畫：[plan.md](specs/001-secondhand-book-marketplace/plan.md)、
  [research.md](specs/001-secondhand-book-marketplace/research.md)、
  [data-model.md](specs/001-secondhand-book-marketplace/data-model.md)
- 系統操作與頁面契約：[contracts/](specs/001-secondhand-book-marketplace/contracts/)
- 工作項目：[tasks.md](specs/001-secondhand-book-marketplace/tasks.md)
- 本機執行與驗收情境：[quickstart.md](specs/001-secondhand-book-marketplace/quickstart.md)
- 人類審查紀錄：[docs/reviews/](docs/reviews/)
- agent 對話紀錄：[docs/transcripts/](docs/transcripts/)
- HW5 設計審查：[docs/hw5/agent-design-review.md](docs/hw5/agent-design-review.md)

## 資料安全

- 密鑰只放在 `.env`，repo 只提交 `.env.example`。
- `db.sqlite3`、`media/`、`sent_emails/` 是本機資料，已列在 `.gitignore`。
- 範例與測試資料一律是虛構的假資料，Email 使用 `@example.com`。
