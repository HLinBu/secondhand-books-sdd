from django.urls import path

from . import views

app_name = "favorites"

# pages.md「我的收藏」favorites/、「站內通知」notifications/（US9，T093）。
# 收藏書目從刊登詳情或書籍頁送出，網址掛在書籍頁底下（POST）。
urlpatterns = [
    path("books/<str:isbn>/favorite/", views.favorite_add, name="favorite_add"),
    path("favorites/", views.favorite_list, name="favorite_list"),
    path("favorites/<int:pk>/notify/", views.favorite_notify, name="favorite_notify"),
    path("favorites/<int:pk>/remove/", views.favorite_remove, name="favorite_remove"),
    path("notifications/", views.notification_list, name="notification_list"),
]
