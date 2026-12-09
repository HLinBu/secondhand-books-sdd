"""測試用的使用者。Email 一律使用 example.com，不放真實個人資料。"""

import itertools

from django.contrib.auth import get_user_model

_sequence = itertools.count(1)
TEST_PASSWORD = "Test-pass-123"


def make_user(password=None, **fields):
    """建立一位 Email 已驗證的一般使用者；要測未驗證時傳 email_verified=False。

    預設不設密碼（省下雜湊的時間）；要測登入時傳 password=TEST_PASSWORD。
    """
    number = next(_sequence)
    fields.setdefault("email", f"user{number}@example.com")
    fields.setdefault("nickname", f"測試使用者{number}")
    fields.setdefault("email_verified", True)
    return get_user_model().objects.create_user(password=password, **fields)


def make_admin(password=None, **fields):
    number = next(_sequence)
    fields.setdefault("email", f"admin{number}@example.com")
    return get_user_model().objects.create_superuser(password=password, **fields)
