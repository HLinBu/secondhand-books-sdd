from django.dispatch import Signal

# 有新刊登上架時送出，參數：listing。favorites 訂閱後建立到貨通知（OP-30、FR-033）。
# create_listing() 在交易內送出：receiver 失敗時刊登也不成立（HW5 design review #9 的決定）。
listing_published = Signal()
