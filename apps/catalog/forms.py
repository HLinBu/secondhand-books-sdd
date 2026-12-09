from django import forms

from .models import Book, Listing
from .services import clean_isbn
from .validators import MAX_PHOTOS, MIN_PHOTOS, validate_photos


class MultipleFileInput(forms.FileInput):
    """可以一次選多個檔案的上傳欄位。"""

    allow_multiple_selected = True


class PhotosField(forms.FileField):
    """一組照片：1 到 5 張，每張通過圖片檢查（FR-008、NFR-005、AI-11）。清理後是檔案的 list。"""

    widget = MultipleFileInput

    def clean(self, data, initial=None):
        clean_one = super().clean
        # 沒選檔案時 data 是空的 list；張數與圖片格式交給 validate_photos 檢查
        files = [clean_one(item, initial) for item in data or []]
        validate_photos(files)
        return files


class BookForm(forms.ModelForm):
    """書目欄位（OP-06、FR-006）。平台已有這個 ISBN 時不使用這個表單，直接沿用既有書目（AI-02）。"""

    class Meta:
        model = Book
        fields = ["isbn", "title", "author", "publisher", "edition", "category", "cover"]

    def clean_isbn(self):
        return clean_isbn(self.cleaned_data["isbn"])

    def book_data(self):
        """交給 create_listing 的書目欄位（ISBN 另外傳）。"""
        data = {name: value for name, value in self.cleaned_data.items() if name != "isbn"}
        # 勾選「清除」但沒有封面時，cover 是 False；不傳給 create_listing
        if not data.get("cover"):
            data.pop("cover", None)
        return data


class ListingEditForm(forms.ModelForm):
    """刊登可以修改的欄位：書況說明與價格（OP-08）。"""

    # 自己宣告是為了讓輸入框的下限是 1 元（V-04）；模型欄位產生的表單欄位下限是 0
    price = forms.IntegerField(label="價格（新台幣）", min_value=1, help_text="整數，至少 1 元。")

    class Meta:
        model = Listing
        fields = ["condition_note", "price"]
        widgets = {"condition_note": forms.Textarea(attrs={"rows": 4})}
        help_texts = {"condition_note": "例如：有無劃記、摺痕、泛黃、缺頁。"}


class ListingForm(ListingEditForm):
    """建立刊登：書況說明、價格與實拍照片（OP-07、FR-008）。"""

    photos = PhotosField(
        label="實拍照片",
        widget=MultipleFileInput(attrs={"accept": "image/jpeg,image/png,image/webp"}),
        help_text=f"{MIN_PHOTOS} 到 {MAX_PHOTOS} 張，可一次選取多張；只接受 JPEG、PNG、WebP，單張最多 5 MB。",
    )

    def listing_data(self):
        """交給 create_listing 的刊登欄位（照片另外傳）。"""
        return {name: self.cleaned_data[name] for name in self.Meta.fields}


class SearchForm(forms.Form):
    """首頁的搜尋與篩選條件（OP-10、OP-11）。全部選填；填錯的欄位不套用。"""

    q = forms.CharField(
        label="關鍵字",
        required=False,
        max_length=100,
        widget=forms.TextInput(attrs={"type": "search", "placeholder": "書名、作者或 ISBN"}),
    )
    category = forms.ChoiceField(label="分類", required=False, choices=Book.Category.choices)
    min_price = forms.IntegerField(
        label="最低價", required=False, min_value=0, widget=forms.NumberInput(attrs={"placeholder": "不限"})
    )
    max_price = forms.IntegerField(
        label="最高價", required=False, min_value=0, widget=forms.NumberInput(attrs={"placeholder": "不限"})
    )
