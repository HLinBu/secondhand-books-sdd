from pathlib import PurePosixPath

from django.core.exceptions import ValidationError
from PIL import Image, UnidentifiedImageError

from .uploads import SAFE_IMAGE_EXTENSIONS

# NFR-005、AI-11：只接受 JPEG、PNG、WebP，單張最多 5 MB。
# MPO 是手機相機常見的 JPEG 變體（一個檔案裡有多張 JPEG），視為 JPEG。
ALLOWED_IMAGE_FORMATS = {"JPEG", "MPO", "PNG", "WEBP"}
MAX_IMAGE_BYTES = 5 * 1024 * 1024
# Pillow 只嘗試這幾種解碼器（MPO 由 JPEG 解碼器辨識）
_DECODERS = ["JPEG", "PNG", "WEBP"]


def validate_image(file):
    """檢查上傳的圖片。用 Pillow 讀取實際格式，不只看副檔名（research R-07）。

    副檔名也要是圖片的副檔名：內容是合法圖片、檔名卻是 .html 的檔案，存檔後會被瀏覽器當成網頁。
    """
    if file.size > MAX_IMAGE_BYTES:
        raise ValidationError("圖片不能超過 5 MB。")

    extension = PurePosixPath(str(file.name).replace("\\", "/")).suffix.lower()
    if extension not in SAFE_IMAGE_EXTENSIONS:
        raise ValidationError("圖片的副檔名必須是 .jpg、.jpeg、.png 或 .webp。")

    position = file.tell() if hasattr(file, "tell") else None
    try:
        file.seek(0)
        with Image.open(file, formats=_DECODERS) as image:
            image_format = image.format
            image.verify()
    except Image.DecompressionBombError:
        raise ValidationError("圖片的尺寸太大。")
    except (UnidentifiedImageError, OSError, SyntaxError):
        raise ValidationError("無法辨識的圖片檔，只接受 JPEG、PNG、WebP。")
    finally:
        file.seek(position or 0)

    if image_format not in ALLOWED_IMAGE_FORMATS:
        raise ValidationError("只接受 JPEG、PNG、WebP 格式的圖片。")


# FR-008、AI-11：刊登照片 1 到 5 張；爭議證據的規則相同（data-model：Dispute）
MIN_PHOTOS = 1
MAX_PHOTOS = 5


def validate_photos(files):
    """檢查一組上傳的照片：張數 1 到 5，每張都通過 validate_image。"""
    files = list(files)
    if not MIN_PHOTOS <= len(files) <= MAX_PHOTOS:
        raise ValidationError(f"照片需要 {MIN_PHOTOS} 到 {MAX_PHOTOS} 張。")
    for file in files:
        validate_image(file)
