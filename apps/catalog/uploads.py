"""上傳圖片的存放路徑，以及交易失敗時清掉已存檔的圖片。"""

import uuid
from contextlib import contextmanager
from pathlib import PurePosixPath

# 存檔時只保留這些副檔名。檔名由伺服器產生，不使用上傳者提供的檔名：
# 否則一個內容是圖片、檔名是 evil.html 的檔案會被當成網頁送出（stored XSS）。
SAFE_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}


def random_image_name(folder, filename):
    extension = PurePosixPath(filename.replace("\\", "/")).suffix.lower()
    if extension not in SAFE_IMAGE_EXTENSIONS:
        extension = ".bin"  # 不該發生（validate_image 會先擋下）；萬一發生也不會被當成網頁
    return f"{folder}/{uuid.uuid4().hex}{extension}"


def cover_path(instance, filename):
    return random_image_name("covers", filename)


def listing_photo_path(instance, filename):
    return random_image_name("listings", filename)


@contextmanager
def delete_files_on_error():
    """區塊內發生例外時，刪除已經寫進儲存空間的檔案。

    資料庫交易 rollback 不會刪檔案。用法：把存檔後的欄位（例如 photo.image）加進 yield 出來的 list。
    """
    saved = []
    try:
        yield saved
    except BaseException:
        for field_file in saved:
            if field_file:
                field_file.delete(save=False)
        raise
