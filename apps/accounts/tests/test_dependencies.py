import re
from pathlib import Path

from django.test import SimpleTestCase

ACCOUNTS_DIR = Path(__file__).resolve().parents[1]
HIGHER_LEVEL_APPS = ["catalog", "orders", "messaging", "favorites", "backoffice"]


class AccountsIsTheLowestModuleTests(SimpleTestCase):
    """accounts 被其他 app 依賴，自己不能反過來依賴它們（HW5 design review #4）。

    平均評價放在 orders.services.average_rating_for，所以 accounts 不需要認識 Review。
    """

    def test_accounts_does_not_import_orders(self):
        pattern = re.compile(r"apps\.orders|from \.\.orders|from \.\. import orders")
        for path in self.source_files():
            with self.subTest(path=path.name):
                self.assertIsNone(pattern.search(path.read_text("utf-8")))

    def test_accounts_does_not_import_any_higher_level_app(self):
        names = "|".join(HIGHER_LEVEL_APPS)
        pattern = re.compile(rf"apps\.({names})\b|from \.\.({names})\b")
        for path in self.source_files():
            with self.subTest(path=path.name):
                self.assertIsNone(pattern.search(path.read_text("utf-8")))

    def source_files(self):
        return [
            path
            for path in ACCOUNTS_DIR.rglob("*.py")
            if "tests" not in path.parts and "migrations" not in path.parts
        ]
