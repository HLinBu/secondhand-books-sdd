from django.apps import AppConfig


class AccountsConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'apps.accounts'
    verbose_name = "帳號"

    def ready(self):
        # 登入失敗次數的 signal receiver（throttle.py）
        from . import throttle  # noqa: F401
