"""存檔前重新產生上傳的圖片：去掉 EXIF 等中繼資料，並縮小過大的圖片。

手機拍的照片常帶有 GPS 座標；刊登照片是公開的，不處理的話任何人下載照片就能知道賣家在哪裡拍的。
重新編碼也會丟掉藏在圖片後面的其他資料。縮到最長邊 1600 px，避免免費主機的空間被大量大圖用完。
"""

import io

from django.core.files.base import ContentFile
from PIL import Image, ImageOps

MAX_SIDE = 1600
_DECODERS = ["JPEG", "PNG", "WEBP"]  # 與 validators.py 相同；MPO 由 JPEG 解碼器辨識
_EXTENSIONS = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp"}


def sanitize_image(file):
    """回傳重新編碼後的圖片（ContentFile）。file 必須已經通過 validate_image。"""
    file.seek(0)
    with Image.open(file, formats=_DECODERS) as original:
        image_format = "JPEG" if original.format in ("JPEG", "MPO") else original.format
        # 依 EXIF 的方向資訊轉正，之後丟掉 EXIF 也不會讓照片變成橫的
        image = ImageOps.exif_transpose(original)
        image.thumbnail((MAX_SIDE, MAX_SIDE))
        if image_format == "JPEG" and image.mode not in ("RGB", "L"):
            image = image.convert("RGB")
        output = io.BytesIO()
        options = {"PNG": {"optimize": True}}.get(image_format, {"quality": 85})
        # 不傳 exif、icc 以外的中繼資料，存出來的檔案就不含 GPS 等資訊
        image.save(output, image_format, exif=b"", **options)
    file.seek(0)
    return ContentFile(output.getvalue(), name=f"upload{_EXTENSIONS[image_format]}")
