"""訂單頁面的表單。這裡只檢查輸入格式；誰可以做、狀態對不對由 services 檢查。"""

from django import forms

from apps.catalog.forms import MultipleFileInput, PhotosField
from apps.catalog.validators import MAX_PHOTOS, MIN_PHOTOS

from .models import RecipientInfo, Shipment


class OrderForm(forms.Form):
    """OP-13：收件資訊三欄，皆必填（V-05）。"""

    name = forms.CharField(label="收件人姓名", max_length=50)
    phone = forms.CharField(label="手機", max_length=20, widget=forms.TextInput(attrs={"type": "tel"}))
    address_or_store = forms.CharField(
        label="收件地址或取貨門市", max_length=200, help_text="宅配請填地址；超商取貨請填門市名稱。"
    )

    # 買家開啟下單頁時看到的價格；送出時和目前的價格不同就拒絕（見 place_order）
    expected_price = forms.IntegerField(required=False, widget=forms.HiddenInput)

    def recipient(self):
        data = self.cleaned_data
        return RecipientInfo(data["name"], data["phone"], data["address_or_store"])


class ShipForm(forms.Form):
    """OP-14：物流方式與託運單號（V-02）。"""

    method = forms.ChoiceField(label="物流方式", choices=Shipment.Method.choices)
    tracking_number = forms.CharField(label="託運單號", max_length=50, help_text="物流為模擬，填寫任意單號即可。")


class ReviewForm(forms.Form):
    """OP-21：星等 1 到 5（AI-04），內容可不填。"""

    stars = forms.TypedChoiceField(
        label="星等", coerce=int, choices=[(stars, f"{stars} 星") for stars in range(5, 0, -1)]
    )
    content = forms.CharField(label="評價內容", required=False, widget=forms.Textarea(attrs={"rows": 3}))


class DisputeForm(forms.Form):
    """OP-20：爭議原因與證據照片 1 到 5 張（規則同刊登照片，AI-11、NFR-005）。"""

    reason = forms.CharField(label="爭議原因", widget=forms.Textarea(attrs={"rows": 4}))
    photos = PhotosField(
        widget=MultipleFileInput(attrs={"accept": "image/jpeg,image/png,image/webp"}),
        label="證據照片", help_text=f"{MIN_PHOTOS} 到 {MAX_PHOTOS} 張，JPEG、PNG 或 WebP，每張最多 5 MB。"
    )
