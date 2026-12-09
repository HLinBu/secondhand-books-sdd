"""刊登的訊息頁（pages.md `/listings/<id>/messages/`，OP-28）。

商業規則都在 services；這裡只負責：誰可以開啟頁面、把表單資料交給 service、
service 拒絕時不改資料並顯示原因（pages.md 共同規則）。
"""

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from apps.catalog.models import Listing

from . import services
from .forms import MessageForm


def _reason(error):
    return " ".join(error.messages) if isinstance(error, ValidationError) else str(error)


def _all_errors(form):
    """表單的所有錯誤；表單本身沒有顯示在頁面上時，改顯示在頁面上方。"""
    return [error for errors in form.errors.values() for error in errors]


def _form(data=None, recipient_pk=None):
    """一個對話一張表單；id 加上收件者編號，同一頁有多張表單時 id 才不會重複。"""
    suffix = recipient_pk if recipient_pk is not None else "seller"
    return MessageForm(data, initial={"recipient": recipient_pk}, auto_id=f"id_%s_{suffix}")


def _posted_recipient_pk(request):
    raw = request.POST.get("recipient", "")
    # isdigit() 對「²」等非 ASCII 數字也是 True，但 int() 轉不過去，所以要求 ASCII
    return int(raw) if raw.isascii() and raw.isdigit() else None


def _conversations(user, thread, posted_form, posted_pk):
    """賣家看到的訊息依提問者分組，最近有訊息的排前面。

    帳號已刪除的提問者（欄位為空）歸成一組，沒有回覆表單（Q-02）。
    """
    groups = {}
    for message in thread:
        counterpart = message.recipient if message.sender_id == user.pk else message.sender
        key = counterpart.pk if counterpart is not None else None
        group = groups.setdefault(key, {"counterpart": counterpart, "messages": []})
        group["messages"].append(message)
    conversations = sorted(groups.values(), key=lambda g: g["messages"][-1].created_at, reverse=True)
    for conversation in conversations:
        counterpart = conversation["counterpart"]
        if counterpart is None:
            conversation["form"] = None
        elif posted_form is not None and counterpart.pk == posted_pk:
            conversation["form"] = posted_form
        else:
            conversation["form"] = _form(recipient_pk=counterpart.pk)
    return conversations


@login_required
def listing_messages(request, pk):
    """GET：列出自己在這筆刊登的訊息；POST：送出新訊息（買家給賣家；賣家選擇回覆對象）。"""
    listing = get_object_or_404(Listing.objects.select_related("book", "seller"), pk=pk)
    if not services.can_open_thread(request.user, listing):
        # 與刊登詳情一致：已下架的刊登對其他人當作不存在
        raise Http404("這筆刊登已下架。")
    is_seller = listing.seller_id == request.user.pk

    posted_form = posted_pk = None
    if request.method == "POST":
        posted_pk = _posted_recipient_pk(request) if is_seller else None
        posted_form = _form(request.POST, recipient_pk=posted_pk)
        if posted_form.is_valid():
            recipient = None
            if is_seller and posted_pk is not None:
                recipient = get_user_model().objects.filter(pk=posted_pk).first()
            try:
                services.send_message(request.user, listing, posted_form.cleaned_data["content"], recipient=recipient)
            except (ValidationError, PermissionDenied) as error:
                posted_form.add_error(None, _reason(error))
            else:
                messages.success(request, "訊息已送出。")
                url = reverse("messaging:listing_messages", args=[listing.pk])
                if is_seller:
                    url += f"#conversation-{posted_pk}"
                return redirect(url)

    thread = list(services.messages_visible_to(request.user, listing))
    context = {
        "listing": listing,
        "is_seller": is_seller,
        # 已下架的刊登詳情只有賣家看得到，其他人的麵包屑不連過去（會是 404）
        "listing_is_public": listing.status != Listing.Status.WITHDRAWN,
    }
    if is_seller:
        conversations = _conversations(request.user, thread, posted_form, posted_pk)
        context["conversations"] = conversations
        # 送出失敗、但收件者不是任何一組對話（例如不曾提問的人）時，錯誤顯示在頁面上方
        if posted_form is not None and not any(c["form"] is posted_form for c in conversations):
            context["page_errors"] = _all_errors(posted_form)
    else:
        # 不能叫 messages：base.html 用這個名稱顯示 Django 的提示訊息
        context["thread"] = thread
        context["form"] = posted_form or _form()
        context["can_send"] = listing.seller_id is not None
        if posted_form is not None and not context["can_send"]:
            # 賣家帳號已刪除時頁面沒有表單，錯誤顯示在頁面上方
            context["page_errors"] = _all_errors(posted_form)
    return render(request, "messaging/thread.html", context)
