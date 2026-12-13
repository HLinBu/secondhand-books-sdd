from django.test import TestCase

from config.middleware import MAX_REQUEST_BYTES


class MaxRequestSizeTests(TestCase):
    """超過 32 MB 的請求在讀取內容之前就拒絕，不會先寫到暫存區（config/middleware.py）。"""

    def test_oversized_request_is_refused(self):
        response = self.client.post(
            "/listings/new/", data=b"", content_type="multipart/form-data; boundary=x",
            CONTENT_LENGTH=str(MAX_REQUEST_BYTES + 1),
        )
        self.assertEqual(response.status_code, 413)

    def test_normal_request_passes(self):
        self.assertEqual(self.client.get("/").status_code, 200)
