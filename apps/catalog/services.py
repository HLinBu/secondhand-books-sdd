"""刊登狀態的唯一入口（HW5 design review #3）。

data-model「刊登狀態轉換」只寫在這個檔案。orders、backoffice 呼叫這裡的函式，
不直接寫入 Listing.status，也不需要知道狀態代碼。
"""

from .models import Listing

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
