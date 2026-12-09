from django.utils.functional import SimpleLazyObject

from . import services


def unread_notifications(request):
    """導覽列的未讀通知數（T094）。

    只給已登入的使用者；用到時才查詢（一次 COUNT），沒有用到這個值的頁面（例如後台）不會查。
    """
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated:
        return {}
    return {"unread_notification_count": SimpleLazyObject(lambda: services.unread_count(user))}
