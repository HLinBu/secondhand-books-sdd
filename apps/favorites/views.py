"""收藏與站內通知的頁面（pages.md /favorites/、/notifications/）。

商業規則在 services；這裡負責登入檢查、只取自己的資料、POST 才能改資料，
以及 service 拒絕時顯示原因。

OP-29 的前置條件只有「已登入」：收藏不是交易，不要求 Email 已驗證（不檢查 can_trade）。
"""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import ValidationError
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from apps.catalog.models import Listing
from apps.catalog.services import find_book

from . import services
from .models import Favorite, Notification


def _checked(request, name="notify"):
    """核取方塊：有勾選時瀏覽器才會送出這個欄位。"""
    return request.POST.get(name) in ("on", "1", "true")


def _safe_next(request, fallback):
    """表單帶來的 next 只接受本站網址，其他一律回到 fallback（避免開放式轉址）。"""
    next_url = request.POST.get("next", "")
    if url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        return next_url
    return fallback


def _own_favorite(request, pk):
    """只能改自己的收藏；別人的收藏和不存在的一樣回 404，不透露是否存在。"""
    return get_object_or_404(Favorite, pk=pk, user=request.user)


@require_POST
def favorite_add(request, isbn):
    """OP-29：從刊登詳情或書籍頁收藏這本書，並設定是否通知。

    ISBN 與書籍頁一樣先正規化（可含連字號）。未登入（例如登入逾時後才按下）時導向登入頁，
    登入後回到原本的頁面，而不是回到這個只接受 POST 的網址。
    """
    book = find_book(isbn)
    if book is None:
        raise Http404("找不到這本書。")
    fallback = reverse("catalog:book_detail", args=[book.isbn])
    if not request.user.is_authenticated:
        return redirect_to_login(_safe_next(request, fallback))
    try:
        favorite = services.add_favorite(request.user, book, notify=_checked(request))
    except ValidationError as error:
        messages.error(request, " ".join(error.messages))
    else:
        if favorite.notify:
            messages.success(request, f"已收藏《{book.title}》，有新刊登時會通知你。")
        else:
            messages.success(request, f"已收藏《{book.title}》。")
    return redirect(_safe_next(request, fallback))


@login_required
def favorite_list(request):
    """我的收藏：列表、切換是否通知、取消收藏。"""
    favorites = Favorite.objects.filter(user=request.user).select_related("book")
    return render(request, "favorites/favorite_list.html", {"favorites": favorites})


@login_required
@require_POST
def favorite_notify(request, pk):
    """開啟或關閉到貨通知。送出 notify=on 開啟，其他值關閉。"""
    favorite = _own_favorite(request, pk)
    notify = _checked(request)
    services.set_notify(favorite, notify)
    state = "開啟" if notify else "關閉"
    messages.success(request, f"已{state}《{favorite.book.title}》的到貨通知。")
    return redirect("favorites:favorite_list")


@login_required
@require_POST
def favorite_remove(request, pk):
    favorite = _own_favorite(request, pk)
    title = favorite.book.title
    services.remove_favorite(favorite)
    messages.success(request, f"已取消收藏《{title}》。")
    return redirect("favorites:favorite_list")


@login_required
def notification_list(request):
    """OP-31：列出自己的通知，查看後標為已讀。

    先取出這次要顯示的通知（保留未讀狀態給頁面標示），再把它們標為已讀，
    所以導覽列在這一頁就不再顯示未讀數。
    """
    notifications = list(
        Notification.objects.filter(recipient=request.user)
        .select_related("listing__book")
        .prefetch_related("listing__photos")
    )
    for notification in notifications:
        # 已下架的刊登不再公開（catalog.views.listing_detail 對其他人回 404）：只留下通知文字，不顯示照片與連結
        notification.listing_is_public = notification.listing.status != Listing.Status.WITHDRAWN
    unread_ids = [notification.pk for notification in notifications if not notification.is_read]
    if unread_ids:
        services.mark_all_read(request.user, unread_ids)
    return render(
        request,
        "favorites/notification_list.html",
        {"notifications": notifications, "unread_total": len(unread_ids)},
    )
