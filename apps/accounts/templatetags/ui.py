"""各頁面共用的範本工具：表單欄位樣式、使用者顯示名稱與其他純顯示用的小工具。"""

from django import forms, template

register = template.Library()

DELETED_USER_LABEL = "已刪除的使用者"


@register.filter
def user_name(user):
    """顯示使用者暱稱；帳號已刪除（欄位為空）時顯示「已刪除的使用者」（Q-02）。"""
    return user.nickname if user is not None else DELETED_USER_LABEL


@register.filter
def initial(user):
    """頭像上顯示的一個字：暱稱的第一個字；帳號已刪除時是空字串（範本改顯示圖示）。"""
    if user is None or not user.nickname:
        return ""
    return user.nickname.strip()[:1].upper()


@register.filter
def money(value):
    """金額加上千分位，例如 1280 → 1,280。不是數字時原樣輸出。"""
    try:
        return f"{int(value):,}"
    except (TypeError, ValueError):
        return value


@register.filter
def is_file_input(bound_field):
    """欄位是不是檔案上傳（照片、封面），範本用來改用上傳區的版面。"""
    return isinstance(bound_field.field.widget, forms.FileInput)


@register.filter
def bootstrap_field(bound_field):
    """把表單欄位加上 Bootstrap 的 class 後輸出；有錯誤時加上 is-invalid。"""
    widget = bound_field.field.widget
    if isinstance(widget, (forms.CheckboxInput, forms.RadioSelect, forms.CheckboxSelectMultiple)):
        css_class = "form-check-input"
    elif isinstance(widget, (forms.Select, forms.SelectMultiple)):
        css_class = "form-select"
    else:
        css_class = "form-control"
    if bound_field.errors:
        css_class += " is-invalid"
    existing = widget.attrs.get("class", "")
    return bound_field.as_widget(attrs={"class": f"{existing} {css_class}".strip()})
