"""收藏按鈕用的範本工具。"""

from django import template

from apps.favorites.models import Favorite

register = template.Library()


@register.simple_tag
def favorite_for(user, book):
    """使用者對這本書的收藏，沒有收藏或未登入時是 None。

    用法：{% favorite_for user book as favorite %}
    """
    if not getattr(user, "is_authenticated", False) or book is None:
        return None
    return Favorite.objects.filter(user=user, book=book).first()
