from django.urls import path

from . import views

app_name = "messaging"

# pages.md「刊登的訊息」：listings/<id>/messages/（US8，T087）
urlpatterns = [
    path("listings/<int:pk>/messages/", views.listing_messages, name="listing_messages"),
]
