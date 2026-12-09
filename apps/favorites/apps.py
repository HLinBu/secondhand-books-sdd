from django.apps import AppConfig


class FavoritesConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'apps.favorites'
    verbose_name = "收藏與通知"

    def ready(self):
        # 訂閱 catalog 的 listing_published（OP-30）。catalog 不認識 favorites，只送出訊號。
        from . import receivers  # noqa: F401
