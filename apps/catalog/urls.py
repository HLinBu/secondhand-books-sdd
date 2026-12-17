from django.urls import path, re_path

from . import views

app_name = "catalog"

# contracts/pages.md「上架與瀏覽」。listings/new/、listings/mine/ 要排在 listings/<pk>/ 前面。
urlpatterns = [
    path("", views.home, name="home"),
    path("books/<str:isbn>/", views.book_detail, name="book_detail"),
    path("listings/new/", views.listing_create, name="listing_create"),
    path("listings/mine/", views.listing_mine, name="listing_mine"),
    path("listings/<int:pk>/", views.listing_detail, name="listing_detail"),
    path("listings/<int:pk>/edit/", views.listing_edit, name="listing_edit"),
    path("listings/<int:pk>/withdraw/", views.listing_withdraw, name="listing_withdraw"),
    # 只接受公開資料夾與 uploads.random_image_name 產生的檔名；爭議證據不在這裡（見 orders 的 dispute_evidence）
    re_path(
        r"^media/(?P<folder>listings|covers)/(?P<filename>[0-9a-f]{32}\.(?:jpg|jpeg|png|webp))\Z",
        views.public_image,
        name="public_image",
    ),
]
