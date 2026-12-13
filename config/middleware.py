from django.http import HttpResponse

# 一次請求的上限：刊登照片 5 張與封面 1 張、每張最多 5 MB，再留一些給表單欄位
MAX_REQUEST_BYTES = 32 * 1024 * 1024


class MaxRequestSizeMiddleware:
    """拒絕超過 32 MB 的請求。

    Django 的 DATA_UPLOAD_MAX_MEMORY_SIZE 不計算上傳的檔案，檔案會先完整寫到暫存區，
    之後才檢查每張 5 MB 的上限；不先擋下的話，送一個很大的請求就能塞滿免費主機的空間。
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        try:
            length = int(request.META.get("CONTENT_LENGTH") or 0)
        except ValueError:
            length = 0
        if length > MAX_REQUEST_BYTES:
            return HttpResponse("上傳的資料太大，照片每張最多 5 MB、最多 5 張。", status=413)
        return self.get_response(request)
