import mimetypes

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.storage import default_storage
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_safe

from apps.accounts.decorators import verified_required

from .forms import BookForm, ListingEditForm, ListingForm, SearchForm
from .models import Book, Listing
from .services import (
    InvalidListingTransition,
    ListingNotEditable,
    create_listing,
    find_book,
    normalize_isbn,
    update_listing,
    withdraw_listing,
)

PAGE_SIZE = 12


# 瀏覽：不需登入（contracts/pages.md 設計決定）


@require_safe
def public_image(request, folder, filename):
    """公開的刊登照片與封面。

    網頁伺服器有對應這兩個資料夾時由它直接送出，不會進到這裡；對應沒有生效時由這裡送出，圖片才不會變成 404。
    資料夾與檔名的格式由 urls.py 限制，所以拿不到其他檔案（例如 disputes/ 的爭議證據）。
    """
    try:
        file = default_storage.open(f"{folder}/{filename}", "rb")
    except FileNotFoundError as error:
        raise Http404("找不到這張圖片。") from error
    content_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"
    response = FileResponse(file, content_type=content_type)
    response["Cache-Control"] = "public, max-age=86400"  # 檔名是亂數，內容不會變
    return response


def home(request):
    """首頁與搜尋結果（OP-10、OP-11）：只列出「上架中」的刊登，新的在前（FR-011、FR-012、Q-01）。"""
    form = SearchForm(request.GET)
    form.is_valid()  # 填錯的欄位不會進 cleaned_data，等於不套用
    criteria = form.cleaned_data

    listings = (
        Listing.objects.filter(status=Listing.Status.ACTIVE)
        .select_related("book", "seller")
        .prefetch_related("photos")
        .order_by("-created_at", "-pk")
    )
    if q := criteria.get("q"):
        # 書名、作者部分符合；ISBN 要完全符合
        listings = listings.filter(
            Q(book__title__icontains=q) | Q(book__author__icontains=q) | Q(book__isbn=normalize_isbn(q))
        )
    if category := criteria.get("category"):
        listings = listings.filter(book__category=category)
    if (min_price := criteria.get("min_price")) is not None:
        listings = listings.filter(price__gte=min_price)
    if (max_price := criteria.get("max_price")) is not None:
        listings = listings.filter(price__lte=max_price)

    context = {
        "form": form,
        "criteria": criteria,
        "categories": Book.Category.choices,
        "listings": Paginator(listings, PAGE_SIZE).get_page(request.GET.get("page")),
        # 沒有任何條件時是首頁，顯示主視覺與最新刊登
        "is_search": any(value not in (None, "") for value in criteria.values()),
    }
    return render(request, "catalog/home.html", context)


def book_detail(request, isbn):
    """書籍頁（OP-12、FR-013）：書目資料與該書目下「上架中」的刊登，便宜的在前。"""
    # 網址裡的 ISBN 也可能有連字號或小寫 x，和上架時一樣先整理
    book = find_book(isbn)
    if book is None:
        raise Http404("找不到這本書。")
    listings = (
        book.listings.filter(status=Listing.Status.ACTIVE)
        .select_related("seller")
        .prefetch_related("photos")
        .order_by("price", "-created_at")
    )
    return render(request, "catalog/book_detail.html", {"book": book, "listings": listings})


def listing_detail(request, pk):
    """刊登詳情：照片、書況、價格、賣家；只有「上架中」可以下單。

    交易中、已售出的刊登仍可看（訂單頁會連到這裡）；已下架的刊登只有賣家本人看得到，
    賣家或管理員下架之後，內容不再公開（OP-09、OP-25）。
    """
    listing = get_object_or_404(Listing.objects.select_related("book", "seller"), pk=pk)
    is_owner = request.user.is_authenticated and listing.seller_id == request.user.pk
    if listing.status == Listing.Status.WITHDRAWN and not is_owner:
        raise Http404("這筆刊登已下架。")
    context = {
        "listing": listing,
        "photos": listing.photos.all(),
        # 賣家帳號已刪除時 seller 是空的，未登入的訪客不能因此被當成賣家
        "is_seller": request.user.is_authenticated and listing.seller_id == request.user.pk,
        "login_url": settings.LOGIN_URL,
    }
    return render(request, "catalog/listing_detail.html", context)


# 上架與管理刊登


@verified_required
def listing_create(request):
    """建立刊登（OP-06、OP-07）。網址帶 ?isbn= 時先從平台既有書目帶入（FR-006、AI-02）。"""
    isbn = normalize_isbn(request.POST.get("isbn") or request.GET.get("isbn") or "")
    book = find_book(isbn)
    book_form = None  # 平台已有這個 ISBN 時沿用既有書目，不需要填書目欄位

    if request.method == "POST":
        listing_form = ListingForm(request.POST, request.FILES)
        if book is None:
            book_form = BookForm(request.POST, request.FILES)
        # 兩個表單都要檢查，錯誤才會一次顯示完
        if all([listing_form.is_valid(), book is not None or book_form.is_valid()]):
            try:
                listing = create_listing(
                    request.user,
                    isbn,
                    book_form.book_data() if book_form else {},
                    listing_form.listing_data(),
                    listing_form.cleaned_data["photos"],
                )
            except ValidationError as error:
                # 表單之外的規則（例如價格上限）由 service 檢查，原因顯示在表單上方
                listing_form.add_error(None, error)
            else:
                messages.success(request, "刊登已上架。")
                return redirect("catalog:listing_detail", pk=listing.pk)
    else:
        listing_form = ListingForm()
        if book is None:
            book_form = BookForm(initial={"isbn": isbn})

    context = {"isbn": isbn, "book": book, "book_form": book_form, "listing_form": listing_form}
    return render(request, "catalog/listing_form.html", context)


@login_required
def listing_mine(request):
    """我的刊登：列出自己所有狀態的刊登，新的在前。"""
    listings = request.user.listings.select_related("book").prefetch_related("photos")
    return render(request, "catalog/listing_mine.html", {"listings": listings})


def _own_listing_or_403(request, pk):
    """取得自己的刊登；已登入但不是賣家本人時顯示「沒有權限」（pages.md 共同規則）。"""
    listing = get_object_or_404(Listing.objects.select_related("book"), pk=pk)
    if listing.seller_id != request.user.pk:
        raise PermissionDenied("只有刊登的賣家本人可以修改或下架這筆刊登。")
    return listing


def _reject_not_active(request, listing, action):
    """前置條件不符：不改資料，說明原因後回到「我的刊登」（FR-010、AI-03）。"""
    listing.refresh_from_db()
    messages.error(
        request,
        f"只有「{Listing.Status.ACTIVE.label}」的刊登可以{action}，"
        f"「{listing.book.title}」目前是「{listing.get_status_display()}」。",
    )
    return redirect("catalog:listing_mine")


@login_required
def listing_edit(request, pk):
    """修改刊登（OP-08）：只允許賣家本人，且刊登為「上架中」。"""
    listing = _own_listing_or_403(request, pk)
    if listing.status != Listing.Status.ACTIVE:
        return _reject_not_active(request, listing, "修改")

    form = ListingEditForm(request.POST or None, instance=listing)
    if form.is_valid():
        try:
            # 不用 form.save()：整筆存回去會把剛被下單的刊登狀態蓋掉
            update_listing(listing, **form.cleaned_data)
        except ListingNotEditable:
            return _reject_not_active(request, listing, "修改")
        messages.success(request, "刊登已更新。")
        return redirect("catalog:listing_mine")

    context = {"listing": listing, "book": listing.book, "listing_form": form}
    return render(request, "catalog/listing_form.html", context)


@login_required
def listing_withdraw(request, pk):
    """下架刊登（OP-09）：只允許賣家本人，且刊登為「上架中」。GET 顯示確認頁，POST 才下架。"""
    listing = _own_listing_or_403(request, pk)
    if request.method == "POST":
        try:
            withdraw_listing(listing)
        except InvalidListingTransition:
            return _reject_not_active(request, listing, "下架")
        messages.success(request, "刊登已下架。")
        return redirect("catalog:listing_mine")

    if listing.status != Listing.Status.ACTIVE:
        return _reject_not_active(request, listing, "下架")
    return render(request, "catalog/listing_withdraw_confirm.html", {"listing": listing})
