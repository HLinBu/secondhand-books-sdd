"""訂單頁面（pages.md「交易與售後」）。

商業規則都在 services；這裡只負責：誰可以開啟頁面、把表單資料交給 service、
以及 service 拒絕時不改資料並顯示原因（pages.md 共同規則）。
"""

import mimetypes

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.accounts.decorators import verified_required
from apps.catalog.models import Listing

from . import services
from .forms import DisputeForm, OrderForm, ReviewForm, ShipForm
from .models import Dispute, DisputeEvidence, Order, Shipment
from .transitions import InvalidTransition

NO_PERMISSION = "沒有權限"
NOT_ALLOWED_NOW = "這筆訂單目前不能執行這個操作。"

# 訂單詳情上的下一步提示：狀態 → （給買家看的, 給賣家看的）
_NEXT_STEP_HINTS = {
    Order.Status.AWAITING_SHIPMENT: ("等待賣家出貨。", "請依收件資訊出貨，並填寫物流方式與託運單號。"),
    Order.Status.SHIPPING: ("收到書之後，請標記已取貨。", "等待買家取貨。"),
    Order.Status.AWAITING_CONFIRMATION: ("請確認收貨；書況與描述不符時可以提出爭議。", "等待買家確認收貨。"),
    Order.Status.DISPUTED: ("管理員正在處理爭議，裁決前訂單不會自動完成。",) * 2,
    Order.Status.COMPLETED: ("交易完成。",) * 2,
    Order.Status.CANCELLED: ("訂單已取消。",) * 2,
}


def _order_for_party(request, pk):
    """取得訂單；只有買家或賣家可以開啟，其他人顯示「沒有權限」（pages.md 共同規則）。"""
    order = get_object_or_404(Order.objects.select_related("listing__book", "buyer", "seller"), pk=pk)
    if request.user.pk not in (order.buyer_id, order.seller_id):
        raise PermissionDenied(NO_PERMISSION)
    return order


@login_required
def dispute_evidence(request, pk):
    """爭議證據照片。照片可能拍到收件資訊等個資，只有該訂單的買家、賣家與管理員看得到；
    正式環境不把 media/disputes/ 當成公開的靜態檔案提供，一律經過這裡檢查權限。
    """
    evidence = get_object_or_404(DisputeEvidence.objects.select_related("dispute__order"), pk=pk)
    order = evidence.dispute.order
    if request.user.pk not in (order.buyer_id, order.seller_id) and not request.user.is_staff:
        raise PermissionDenied(NO_PERMISSION)
    try:
        file = evidence.image.open("rb")
    except (FileNotFoundError, ValueError) as error:
        raise Http404("找不到這張照片。") from error
    content_type = mimetypes.guess_type(evidence.image.name)[0] or "application/octet-stream"
    response = FileResponse(file, content_type=content_type)
    response["Cache-Control"] = "private, max-age=3600"
    return response


def _reason(error):
    """service 拒絕的原因，給使用者看的文字。"""
    return " ".join(error.messages) if isinstance(error, ValidationError) else str(error)


def _to_detail(order):
    return redirect("orders:order_detail", pk=order.pk)


# --- 下單、我的訂單、訂單詳情 -----------------------------------------------


@verified_required
def order_create(request, pk):
    """OP-13：填寫收件資訊並下單。pk 是刊登編號。"""
    listing = get_object_or_404(Listing.objects.select_related("book", "seller"), pk=pk)
    if listing.seller_id == request.user.pk:
        # pages.md：下單頁的角色是「不是該刊登的賣家」；service 也會再檢查一次（AI-08）
        raise PermissionDenied(NO_PERMISSION)

    form = OrderForm(request.POST or None, initial={"expected_price": listing.price})
    if request.method == "POST" and form.is_valid():
        try:
            order = services.place_order(
                request.user, listing.pk, form.recipient(), expected_price=form.cleaned_data["expected_price"]
            )
        except (ValidationError, PermissionDenied) as error:
            form.add_error(None, _reason(error))
        else:
            messages.success(request, "下單成功，請等待賣家出貨。")
            return _to_detail(order)
    return render(request, "orders/order_form.html", {"listing": listing, "form": form})


@login_required
def order_list(request):
    """我的訂單：買家、賣家分頁。這一頁不顯示收件資訊（NFR-007）。"""
    role = "seller" if request.GET.get("role") == "seller" else "buyer"
    orders = (
        Order.objects.filter(**{role: request.user})
        .select_related("listing__book", "buyer", "seller")
        .prefetch_related("listing__photos")
    )
    return render(request, "orders/order_list.html", {"orders": orders, "role": role})


@login_required
def order_detail(request, pk):
    """訂單詳情與 OP-18。收件資訊能不能看由 Order.recipient_info_for 決定，這裡不判斷狀態。"""
    order = _order_for_party(request, pk)
    shipment = Shipment.objects.filter(order=order).first()
    is_buyer = request.user.pk == order.buyer_id
    context = {
        "order": order,
        "is_buyer": is_buyer,
        "next_step": _NEXT_STEP_HINTS[order.status][0 if is_buyer else 1],
        "recipient": order.recipient_info_for(request.user),
        "actions": services.allowed_actions(order, request.user, timezone.now()),
        "shipment": shipment,
        "dispute": Dispute.objects.filter(order=order).prefetch_related("evidence").first(),
        "reviews": order.reviews.select_related("reviewer").order_by("created_at"),
        "review_deadline": services.review_deadline(order),
    }
    # 期限提示（FR-019、FR-020）：逾期由 process_order_deadlines 指令處理
    if order.status == Order.Status.AWAITING_SHIPMENT:
        context["ship_deadline"] = order.created_at + services.SHIP_DEADLINE
    elif order.status == Order.Status.AWAITING_CONFIRMATION and shipment and shipment.picked_up_at:
        context["confirm_deadline"] = shipment.picked_up_at + services.CONFIRM_DEADLINE
    return render(request, "orders/order_detail.html", context)


# --- 改變訂單狀態的操作 -----------------------------------------------------


def _button_action(request, pk, perform, success):
    """訂單詳情上的按鈕：直接 POST，結果用訊息顯示在訂單詳情。"""
    order = _order_for_party(request, pk)
    try:
        perform(order, request.user, timezone.now())
    except (ValidationError, PermissionDenied, InvalidTransition) as error:
        messages.error(request, _reason(error))
    else:
        messages.success(request, success)
    return _to_detail(order)


def _form_action(request, pk, *, action, form_class, template_name, perform, success):
    """有表單（或確認頁）的操作：GET 顯示頁面，POST 交給 service。perform(order, user, cleaned_data, now)。

    service 拒絕時不改資料並顯示原因：輸入的問題留在表單上；
    角色或狀態不符（這張表單怎麼填都不會成功）回訂單詳情。
    """
    order = _order_for_party(request, pk)
    allowed = action in services.allowed_actions(order, request.user, timezone.now())
    form = form_class(request.POST, request.FILES) if request.method == "POST" else form_class()
    if form.is_valid():
        try:
            perform(order, request.user, form.cleaned_data, timezone.now())
        except (ValidationError, PermissionDenied, InvalidTransition) as error:
            if not (allowed and isinstance(error, ValidationError)):
                messages.error(request, _reason(error))
                return _to_detail(order)
            form.add_error(None, error.messages)
        else:
            messages.success(request, success)
            return _to_detail(order)
    elif not allowed:
        messages.error(request, NOT_ALLOWED_NOW)
        return _to_detail(order)
    return render(request, template_name, {"order": order, "form": form})


@login_required
def order_ship(request, pk):
    """OP-14：賣家標記出貨。"""
    return _form_action(
        request,
        pk,
        action="ship",
        form_class=ShipForm,
        template_name="orders/ship_form.html",
        perform=lambda order, user, data, now: services.ship(order, user, now=now, **data),
        success="已標記出貨。",
    )


@login_required
@require_POST
def order_pickup(request, pk):
    """OP-15：買家標記已取貨。"""
    return _button_action(request, pk, services.pickup, "已標記取貨，請在 3 天內確認收貨。")


@login_required
@require_POST
def order_confirm(request, pk):
    """OP-16：買家確認收貨。"""
    return _button_action(request, pk, services.confirm, "已確認收貨，訂單完成。")


@login_required
def order_cancel(request, pk):
    """OP-19：出貨前取消。GET 是確認頁，POST 才取消；確認頁沒有欄位，所以用空的表單。"""
    return _form_action(
        request,
        pk,
        action="cancel",
        form_class=forms.Form,
        template_name="orders/cancel_confirm.html",
        perform=lambda order, user, data, now: services.cancel_order(order, user, now),
        success="訂單已取消，刊登回到上架中。",
    )


@login_required
def order_dispute(request, pk):
    """OP-20：買家提出爭議。"""
    return _form_action(
        request,
        pk,
        action="dispute",
        form_class=DisputeForm,
        template_name="orders/dispute_form.html",
        perform=lambda order, user, data, now: services.open_dispute(order, user, data["reason"], data["photos"], now),
        success="已提出爭議，請等待管理員裁決。",
    )


@login_required
def order_review(request, pk):
    """OP-21：評價對方。"""
    return _form_action(
        request,
        pk,
        action="review",
        form_class=ReviewForm,
        template_name="orders/review_form.html",
        perform=lambda order, user, data, now: services.create_review(order, user, data["stars"], data["content"], now),
        success="已送出評價。",
    )
