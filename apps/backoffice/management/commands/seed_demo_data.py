"""建立展示用的假資料（T096，quickstart 驗收情境的帳號）。

用法：
    set DEMO_PASSWORD=<自己決定的密碼>        （PowerShell：$env:DEMO_PASSWORD="<密碼>"）
    python manage.py seed_demo_data
    python manage.py seed_demo_data --password <自己決定的密碼>

- 建立測試買家A、測試賣家B、測試買家C 三個一般使用者，Email 都是 @example.com、已驗證。
- 由測試賣家B 上架數本書：一律透過 catalog.services.create_listing，所以照片張數、圖片檢查、
  價格與 ISBN 規則都和網站上架相同；照片是程式產生的純色圖片。
- 書目的 ISBN 是虛構的（978-0-00-099xxx，檢查碼正確），資料皆為假資料（constitution 資料安全）。
- 密碼不寫在程式碼裡，也不印出來：由 --password 或環境變數 DEMO_PASSWORD 提供，兩者都沒有時拒絕執行。
- 可重複執行：已存在的帳號、書目、刊登會略過，不會重複建立，也不會改掉既有帳號的密碼。
"""

import io
import os

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from PIL import Image

from apps.catalog.models import Book, Listing
from apps.catalog.services import create_listing

PASSWORD_ENV_VAR = "DEMO_PASSWORD"

# （代號, Email, 暱稱）：對應 quickstart「驗收情境」的帳號表
DEMO_USERS = [
    ("buyer_a", "buyer-a@example.com", "測試買家A"),
    ("seller_b", "seller-b@example.com", "測試賣家B"),
    ("buyer_c", "buyer-c@example.com", "測試買家C"),
]
SELLER = "seller_b"

# 虛構的書目與刊登。ISBN-13 的檢查碼正確，但不對應真實書籍。
DEMO_BOOKS = [
    {
        "isbn": "9780000990013",
        "book": {
            "title": "展示用微積分",
            "author": "王小明",
            "publisher": "範例出版社",
            "edition": "第三版",
            "category": Book.Category.TEXTBOOK,
        },
        "listing": {"condition_note": "內頁有少量鉛筆劃記，封面完整。", "price": 350},
        "photos": 2,
        "color": (0, 128, 128),
    },
    {
        "isbn": "9780000990020",
        "book": {
            "title": "展示用資料結構",
            "author": "陳小華",
            "publisher": "範例出版社",
            "edition": "第二版",
            "category": Book.Category.COMPUTING,
        },
        "listing": {"condition_note": "九成新，無劃記。", "price": 420},
        "photos": 1,
        "color": (32, 96, 160),
    },
    {
        "isbn": "9780000990037",
        "book": {
            "title": "展示用經濟學原理",
            "author": "林大同",
            "publisher": "示範書局",
            "edition": "",
            "category": Book.Category.BUSINESS,
        },
        "listing": {"condition_note": "書角有摺痕，有螢光筆重點。", "price": 200},
        "photos": 3,
        "color": (176, 112, 32),
    },
    {
        "isbn": "9780000990044",
        "book": {
            "title": "展示用英文文法練習",
            "author": "張美玲",
            "publisher": "示範書局",
            "edition": "修訂版",
            "category": Book.Category.LANGUAGE,
        },
        "listing": {"condition_note": "練習題未作答，書況良好。", "price": 150},
        "photos": 1,
        "color": (144, 48, 96),
    },
]


def demo_photo(name, color):
    """產生一張小的純色 JPEG，當作展示用的刊登照片。"""
    buffer = io.BytesIO()
    image = Image.new("RGB", (480, 640), color)
    inner = tuple(min(255, value + 80) for value in color)
    image.paste(inner, (60, 80, 420, 560))
    image.save(buffer, format="JPEG", quality=80)
    return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/jpeg")


class Command(BaseCommand):
    help = (
        "建立展示用假資料：測試買家A、測試賣家B、測試買家C（@example.com、已驗證）與測試賣家B 的刊登。"
        f"密碼由 --password 或環境變數 {PASSWORD_ENV_VAR} 提供；可重複執行，已存在的資料會略過。"
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--password",
            help=f"新建帳號的密碼。建議改用環境變數 {PASSWORD_ENV_VAR}，避免密碼留在指令紀錄裡。",
        )

    def handle(self, *args, **options):
        password = self.get_password(options.get("password"))

        with transaction.atomic():
            users = {key: self.ensure_user(email, nickname, password) for key, email, nickname in DEMO_USERS}
            seller = users[SELLER]
            if not seller.can_trade:
                raise CommandError(
                    f"{seller.email} 已存在，但未完成 Email 驗證或已停權，無法上架。"
                    "請先在後台處理這個帳號，再重新執行。"
                )
            created_listings = sum(self.ensure_listing(seller, entry) for entry in DEMO_BOOKS)

        self.stdout.write(self.style.SUCCESS("展示資料建立完成。"))
        self.stdout.write(f"帳號：{', '.join(email for _, email, _ in DEMO_USERS)}（密碼為執行時提供的密碼）")
        self.stdout.write(f"書目：共 {Book.objects.filter(isbn__in=[e['isbn'] for e in DEMO_BOOKS]).count()} 本")
        self.stdout.write(
            f"刊登：新建 {created_listings} 筆，{seller.nickname} 目前有 "
            f"{Listing.objects.filter(seller=seller).count()} 筆刊登"
        )

    def get_password(self, password):
        password = password or os.environ.get(PASSWORD_ENV_VAR)
        if not password:
            raise CommandError(
                f"請提供展示帳號的密碼：設定環境變數 {PASSWORD_ENV_VAR}，或加上 --password。"
                "程式碼不內建任何密碼。"
            )
        try:
            validate_password(password)
        except ValidationError as error:
            raise CommandError("密碼不符合規則：" + " ".join(error.messages))
        return password

    def ensure_user(self, email, nickname, password):
        User = get_user_model()
        user = User.objects.filter(email=email).first()
        if user is not None:
            self.stdout.write(f"略過帳號 {email}：已存在（密碼未變更）。")
            return user
        user = User.objects.create_user(email=email, password=password, nickname=nickname, email_verified=True)
        self.stdout.write(f"建立帳號 {email}（{nickname}）。")
        return user

    def ensure_listing(self, seller, entry):
        """seller 對這個 ISBN 已有任何狀態的刊登時略過；回傳是否新建。"""
        isbn, title = entry["isbn"], entry["book"]["title"]
        if Listing.objects.filter(seller=seller, book__isbn=isbn).exists():
            self.stdout.write(f"略過刊登《{title}》：{seller.nickname} 已有這本書的刊登。")
            return False
        photos = [demo_photo(f"demo-{isbn}-{number}.jpg", entry["color"]) for number in range(1, entry["photos"] + 1)]
        try:
            create_listing(seller, isbn, entry["book"], entry["listing"], photos)
        except ValidationError as error:
            raise CommandError(f"無法建立刊登《{title}》：" + " ".join(error.messages))
        self.stdout.write(f"建立刊登《{title}》（ISBN {isbn}，{entry['listing']['price']} 元）。")
        return True
