import os
import subprocess
import sys

from django.conf import settings
from django.test import SimpleTestCase

READ_SETTINGS = "import config.settings as s; print(s.DEBUG)"


def load_settings(**env):
    """用另一個 Python 行程載入 config.settings，回傳 (exit code, 輸出)。

    行程的環境變數優先於 .env（load_dotenv 不覆寫已存在的變數），所以不會讀到開發者自己的 .env 內容。
    """
    environment = {
        **os.environ,
        # 子行程的中文錯誤訊息用 UTF-8 輸出，不受 Windows 的系統編碼（cp950）影響
        "PYTHONIOENCODING": "utf-8",
        "DJANGO_SECRET_KEY": "test-only-" + "k" * 40,
        "DJANGO_DEBUG": "False",
        **env,
    }
    result = subprocess.run(
        [sys.executable, "-c", READ_SETTINGS],
        cwd=settings.BASE_DIR,
        env=environment,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    return result.returncode, result.stdout + result.stderr


class SettingsSecurityTests(SimpleTestCase):
    """T098：密鑰與 DEBUG 只從 .env 或環境變數讀取（constitution 資料安全）。"""

    def test_example_secret_key_is_refused(self):
        code, output = load_settings(DJANGO_SECRET_KEY="replace-me-with-a-random-string")
        self.assertNotEqual(code, 0)
        self.assertIn("ImproperlyConfigured", output)

    def test_empty_secret_key_is_refused(self):
        code, output = load_settings(DJANGO_SECRET_KEY="")
        self.assertNotEqual(code, 0)
        self.assertIn("ImproperlyConfigured", output)

    def test_debug_accepts_common_true_values(self):
        for value in ["True", "true", "1", "yes", "on"]:
            with self.subTest(value=value):
                self.assertEqual(load_settings(DJANGO_DEBUG=value), (0, "True\n"))

    def test_debug_is_off_unless_turned_on(self):
        for value in ["False", "0", "no", ""]:
            with self.subTest(value=value):
                self.assertEqual(load_settings(DJANGO_DEBUG=value), (0, "False\n"))
