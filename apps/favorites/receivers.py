"""favorites 訂閱的訊號。在 apps.FavoritesConfig.ready() 載入。"""

from django.dispatch import receiver

from apps.catalog.signals import listing_published

from . import services


@receiver(listing_published, dispatch_uid="favorites.notify_favoriters")
def notify_favoriters_on_publish(sender, listing, **kwargs):
    """有新刊登上架時建立到貨通知（OP-30）。

    不攔截例外：訊號在 create_listing() 的交易內送出，通知建立失敗時刊登也一起不成立
    （HW5 design review #9 的決定）。
    """
    services.notify_favoriters(listing)
