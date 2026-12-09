"""訊息頁的表單。這裡只檢查輸入格式；誰可以傳給誰由 services 檢查。"""

from django import forms

from .models import MAX_CONTENT_LENGTH


class MessageForm(forms.Form):
    """OP-28：訊息內容；賣家回覆時另帶隱藏的收件者（提問者的編號）。"""

    content = forms.CharField(
        label="訊息內容",
        max_length=MAX_CONTENT_LENGTH,
        error_messages={
            "required": "請輸入訊息內容。",
            "max_length": f"訊息內容最多 {MAX_CONTENT_LENGTH} 個字。",
        },
        widget=forms.Textarea(attrs={"rows": 3}),
        help_text=f"最多 {MAX_CONTENT_LENGTH} 個字。",
    )
    recipient = forms.IntegerField(required=False, widget=forms.HiddenInput)
