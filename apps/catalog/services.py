"""刊登狀態的唯一入口（HW5 design review #3）。

data-model「刊登狀態轉換」只寫在這個檔案。orders、backoffice 呼叫這裡的函式，
不直接寫入 Listing.status，也不需要知道狀態代碼。

建立與修改刊登（OP-06 至 OP-08）也在這裡，寫在檔案後半。
"""

import re
import unicodedata

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction

from .models import Book, Listing, ListingPhoto
from .signals import listing_published
from .uploads import delete_files_on_error
from .images import sanitize_image
from .validators import validate_photos

_Status = Listing.Status

# 動作：（原狀態, 新狀態）。建立刊登時的「上架中」是欄位預設值，不在這張表。
_TRANSITIONS = {
    "reserve": (_Status.ACTIVE, _Status.RESERVED),  # 買家下單
    "release": (_Status.RESERVED, _Status.ACTIVE),  # 訂單轉為「已取消」
    "sell": (_Status.RESERVED, _Status.SOLD),  # 訂單轉為「訂單完成」
    "withdraw": (_Status.ACTIVE, _Status.WITHDRAWN),  # 賣家下架，或管理員下架
}


class InvalidListingTransition(Exception):
    """刊登目前的狀態不允許這個動作。"""


def _move(listing_id, action):
    """條件更新：只有資料庫裡還是原狀態時才會改（research R-03）。回傳是否有改到。"""
    source, target = _TRANSITIONS[action]
    return Listing.objects.filter(pk=listing_id, status=source).update(status=target) == 1


def _move_or_raise(listing, action):
    source, target = _TRANSITIONS[action]
    if not _move(listing.pk, action):
        raise InvalidListingTransition(f"只有「{source.label}」的刊登可以變成「{target.label}」。")
    listing.status = target


def reserve_listing(listing_id):
    """下單時鎖定刊登。兩人同時下單只有一人會得到 True（NFR-002）。"""
    return _move(listing_id, "reserve")


def release_listing(listing):
    """訂單取消後，刊登回到「上架中」。"""
    _move_or_raise(listing, "release")


def mark_listing_sold(listing):
    """訂單完成後，刊登變成「已售出」。"""
    _move_or_raise(listing, "sell")


def withdraw_listing(listing):
    """下架。誰可以下架由呼叫端檢查：賣家本人（OP-09）或管理員（OP-25）。"""
    _move_or_raise(listing, "withdraw")


def withdraw_active_listings_of(seller):
    """把某位賣家「上架中」的刊登全部下架，回傳筆數（Q-02：刪除帳號前執行）。"""
    source, target = _TRANSITIONS["withdraw"]
    return Listing.objects.filter(seller=seller, status=source).update(status=target)


# 上架：依 ISBN 帶入書目、建立刊登、修改刊登（OP-06 至 OP-08）


_ISBN_PATTERN = re.compile(r"[0-9]{9}[0-9X]|[0-9]{13}")

# 書況說明與價格的上限。規格沒有訂上限，這裡只擋掉明顯不合理的輸入（設計決定）。
MAX_CONDITION_NOTE_LENGTH = 2000
MAX_PRICE = 1_000_000


class ListingNotEditable(Exception):
    """刊登不是「上架中」，不能修改（FR-010、AI-03）。"""


def normalize_isbn(isbn):
    """去掉使用者輸入的連字號與空白，讓同一個 ISBN 只對應一筆書目（AI-02）。

    全形數字（輸入法常見）先轉成半形，否則「９７８…」會被當成另一個 ISBN。
    """
    isbn = unicodedata.normalize("NFKC", isbn)
    return "".join(isbn.split()).replace("-", "").upper()


def clean_isbn(isbn):
    """整理並檢查新書目的 ISBN：10 或 13 碼（ISBN-10 的最後一碼可以是 X）。

    只檢查長度與字元，不驗算檢查碼；也避免「/」這類字元進到書籍頁的網址。
    """
    isbn = normalize_isbn(isbn)
    if not _ISBN_PATTERN.fullmatch(isbn):
        raise ValidationError("ISBN 應為 10 或 13 碼數字（ISBN-10 的最後一碼可以是 X）。")
    return isbn


def find_book(isbn):
    """依 ISBN 找平台既有的書目，沒有時回傳 None（OP-06）。"""
    isbn = normalize_isbn(isbn)
    return Book.objects.filter(isbn=isbn).first() if isbn else None


def create_listing(seller, isbn, book_data, listing_data, photos):
    """建立一筆「上架中」的刊登（OP-07）。上架成功後送出 listing_published，觸發到貨通知（OP-30）。

    - 可否上架只看 seller.can_trade（AI-01、HW5 design review #10）
    - ISBN 已有書目時沿用既有書目，book_data 不使用；沒有時用 book_data 建立新書目（AI-02）
    - photos 需要 1 到 5 張且通過圖片檢查（FR-008、AI-11）；價格至少 1 元（V-04）
    - 書目、刊登、照片與訊號在同一個交易內，任何一步失敗就全部不成立
    """
    if not seller.can_trade:
        raise PermissionDenied("請先完成 Email 驗證，才能上架。")
    photos = list(photos)
    validate_photos(photos)

    # 只取這兩個欄位：狀態、賣家等其他欄位不能由呼叫端指定
    condition_note, price = listing_data["condition_note"], listing_data["price"]
    _check_listing_fields(condition_note, price)

    # 交易 rollback 不會刪檔案，失敗時要自己把已存檔的封面與照片刪掉
    with delete_files_on_error() as saved_files, transaction.atomic():
        book = find_book(isbn)
        if book is None:
            book = _create_book(isbn, book_data, saved_files)
        listing = Listing(seller=seller, book=book, condition_note=condition_note, price=price)
        listing.full_clean()
        listing.save()
        for photo in photos:
            # 存檔前去掉 EXIF（GPS 位置等）並縮小過大的圖片（images.py）
            saved_files.append(ListingPhoto.objects.create(listing=listing, image=sanitize_image(photo)).image)
        listing_published.send(sender=Listing, listing=listing)
    return listing


def _create_book(isbn, book_data, saved_files):
    """建立新書目。兩位賣家同時上架同一個新 ISBN 時，後到的人沿用先建立的書目。"""
    book_data = dict(book_data)
    if book_data.get("cover"):
        book_data["cover"] = sanitize_image(book_data["cover"])
    book = Book(isbn=clean_isbn(isbn), **book_data)
    book.full_clean()
    try:
        with transaction.atomic():
            book.save()
    except IntegrityError:
        if book.cover:
            book.cover.delete(save=False)
        return Book.objects.get(isbn=book.isbn)
    if book.cover:
        saved_files.append(book.cover)
    return book


def _check_listing_fields(condition_note, price):
    if len(condition_note) > MAX_CONDITION_NOTE_LENGTH:
        raise ValidationError(f"書況說明最多 {MAX_CONDITION_NOTE_LENGTH} 個字。")
    if price > MAX_PRICE:
        raise ValidationError(f"價格最高 {MAX_PRICE} 元。")


def update_listing(listing, condition_note, price):
    """修改刊登的書況說明與價格（OP-08）。誰可以修改由呼叫端檢查。

    和狀態轉換一樣用條件更新：資料庫裡還是「上架中」才會改，
    賣家開著修改頁時被下單的刊登不會被改到（research R-03）。
    """
    # update() 不會執行欄位驗證，這裡先檢查（價格至少 1 元，V-04）
    for name, value in [("condition_note", condition_note), ("price", price)]:
        Listing._meta.get_field(name).clean(value, listing)
    _check_listing_fields(condition_note, price)
    updated = Listing.objects.filter(pk=listing.pk, status=_Status.ACTIVE).update(
        condition_note=condition_note, price=price
    )
    if not updated:
        raise ListingNotEditable(f"只有「{_Status.ACTIVE.label}」的刊登可以修改。")
    listing.condition_note = condition_note
    listing.price = price
