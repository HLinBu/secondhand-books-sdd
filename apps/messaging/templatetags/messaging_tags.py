"""刊登詳情上的訊息區塊用到的範本工具。"""

from django import template

from apps.messaging import services

register = template.Library()


@register.simple_tag
def asker_count(listing):
    """傳過訊息給賣家的人數。用法：{% asker_count listing as count %}"""
    return services.asker_count(listing)
