import datetime

from apps.messaging.models import Message

NOW = datetime.datetime(2026, 12, 1, 12, 0, tzinfo=datetime.timezone.utc)


def make_message(listing, sender, recipient, content="請問書況如何？", **fields):
    """直接建立一則訊息（不經過 services 的規則），用來準備測試資料。"""
    fields.setdefault("created_at", NOW)
    return Message.objects.create(listing=listing, sender=sender, recipient=recipient, content=content, **fields)
