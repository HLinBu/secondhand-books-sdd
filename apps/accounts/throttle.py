"""次數限制：擋住密碼猜測與大量寄信。

- 登入：同一個 Email 在 15 分鐘內失敗 5 次，或同一個 IP 失敗 20 次，就暫停登入 15 分鐘
  （前台登入頁與後台登入頁都適用，見 backends.py）。
- 註冊：同一個 IP 每小時最多 5 次。
- 驗證信：每位使用者每分鐘 1 封、每天 3 封；全站每天最多 300 封
  （Gmail 一般帳號每天約可寄 500 封，超過會被暫停）。

計數存在 Django 的 cache；預設的 LocMemCache 只在單一行程內有效，網站重新載入時會歸零。
網站跑多個行程時要改用共用的 cache（例如資料庫 cache）。

取捨：以 Email 計數時，別人可以故意輸錯密碼讓某個帳號暫時無法登入；
暫停只有 15 分鐘，比讓密碼被無限次猜測的風險小。
"""

import hashlib

from django.conf import settings
from django.contrib.auth.signals import user_logged_in, user_login_failed
from django.core.cache import cache
from django.dispatch import receiver

MAX_FAILURES = 5
MAX_FAILURES_PER_IP = 20
WINDOW_SECONDS = 15 * 60
LOCKED_MESSAGE = "登入失敗次數過多，請 15 分鐘後再試。"

REGISTRATIONS_PER_IP_PER_HOUR = 5
VERIFICATION_EMAILS_PER_USER_PER_DAY = 3
VERIFICATION_EMAILS_PER_DAY = 300
DAY = 24 * 60 * 60
HOUR = 60 * 60


def _digest(value):
    # 不把 Email、IP 原文放進 cache key（個資），只用雜湊
    return hashlib.sha256((value or "").strip().lower().encode("utf-8")).hexdigest()


def client_ip(request):
    """發出請求的 IP。網站在 HTTPS 代理後面時，REMOTE_ADDR 是代理的位址，要看代理加上的標頭；
    只有設定 DJANGO_BEHIND_HTTPS_PROXY 時才相信這些標頭，否則任何人都能偽造。
    """
    if request is None:
        return ""
    if getattr(settings, "TRUST_PROXY_HEADERS", False):
        real_ip = request.META.get("HTTP_X_REAL_IP", "").strip()
        if real_ip:
            return real_ip
        forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
        if forwarded:
            return forwarded.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR", "")


def _count(key):
    return cache.get(key, 0)


def _increment(key, window):
    if cache.add(key, 1, window):
        return 1
    try:
        return cache.incr(key)
    except ValueError:  # 剛好過期
        cache.add(key, 1, window)
        return 1


def take(name, identity, limit, window):
    """在 window 秒內，同一個 identity 最多 limit 次。還有額度時計一次並回傳 True。"""
    key = f"rate:{name}:{_digest(identity)}"
    if _count(key) >= limit:
        return False
    _increment(key, window)
    return True


# --- 登入 -------------------------------------------------------------------


def _email_key(email):
    return f"login-failures:{_digest(email)}"


def _ip_key(ip):
    return f"login-failures-ip:{_digest(ip)}"


def is_locked(email, request=None):
    if _count(_email_key(email)) >= MAX_FAILURES:
        return True
    ip = client_ip(request)
    return bool(ip) and _count(_ip_key(ip)) >= MAX_FAILURES_PER_IP


def record_failure(email, request=None):
    _increment(_email_key(email), WINDOW_SECONDS)
    ip = client_ip(request)
    if ip:
        _increment(_ip_key(ip), WINDOW_SECONDS)


def reset(email):
    # 只清掉這個 Email 的計數；IP 的計數照算，避免猜中一個帳號就能繼續猜其他帳號
    cache.delete(_email_key(email))


@receiver(user_login_failed)
def _count_failure(sender, credentials, request=None, **kwargs):
    record_failure(credentials.get("username"), request)


@receiver(user_logged_in)
def _clear_failures(sender, user, **kwargs):
    reset(user.email)


# --- 註冊與驗證信 -----------------------------------------------------------


def allow_registration(request):
    return take("register-ip", client_ip(request), REGISTRATIONS_PER_IP_PER_HOUR, HOUR)


def allow_verification_email(user):
    """這位使用者今天還能收驗證信，而且全站今天還有寄信額度。"""
    if _count(f"rate:verify-site:{_digest('all')}") >= VERIFICATION_EMAILS_PER_DAY:
        return False
    if not take("verify-user", str(user.pk), VERIFICATION_EMAILS_PER_USER_PER_DAY, DAY):
        return False
    return take("verify-site", "all", VERIFICATION_EMAILS_PER_DAY, DAY)
