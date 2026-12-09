import itertools

from apps.accounts.tests.factories import make_user
from apps.catalog.models import Book, Listing

_sequence = itertools.count(1)


def make_book(**fields):
    """虛構的書目，ISBN 不對應真實書籍。"""
    number = next(_sequence)
    fields.setdefault("isbn", f"97800000{number:05d}")
    fields.setdefault("title", f"測試書籍{number}")
    fields.setdefault("author", "測試作者")
    fields.setdefault("publisher", "測試出版社")
    fields.setdefault("category", Book.Category.OTHER)
    return Book.objects.create(**fields)


def make_listing(**fields):
    if "seller" not in fields:
        fields["seller"] = make_user()
    if "book" not in fields:
        fields["book"] = make_book()
    fields.setdefault("condition_note", "書況良好")
    fields.setdefault("price", 300)
    return Listing.objects.create(**fields)
