from django.core.exceptions import ValidationError
from PIL import Image, UnidentifiedImageError

# NFR-005、AI-11：只接受 JPEG、PNG、WebP，單張最多 5 MB
ALLOWED_IMAGE_FORMATS = {"JPEG", "PNG", "WEBP"}
MAX_IMAGE_BYTES = 5 * 1024 * 1024


def validate_image(file):
    """檢查上傳的圖片。用 Pillow 讀取實際格式，不只看副檔名（research R-07）。"""
    if file.size > MAX_IMAGE_BYTES:
        raise ValidationError("圖片不能超過 5 MB。")

    position = file.tell() if hasattr(file, "tell") else None
    try:
        file.seek(0)
        with Image.open(file) as image:
            image_format = image.format
            image.verify()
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
