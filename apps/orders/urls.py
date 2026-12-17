from django.urls import path

from . import views

app_name = "orders"

# pages.md「交易與售後」
urlpatterns = [
    path("listings/<int:pk>/order/", views.order_create, name="order_create"),
    path("orders/", views.order_list, name="order_list"),
    path("orders/<int:pk>/", views.order_detail, name="order_detail"),
    path("orders/<int:pk>/ship/", views.order_ship, name="order_ship"),
    path("orders/<int:pk>/pickup/", views.order_pickup, name="order_pickup"),
    path("orders/<int:pk>/confirm/", views.order_confirm, name="order_confirm"),
    path("orders/<int:pk>/cancel/", views.order_cancel, name="order_cancel"),
    path("orders/<int:pk>/dispute/", views.order_dispute, name="order_dispute"),
    path("orders/<int:pk>/review/", views.order_review, name="order_review"),
    path("orders/evidence/<int:pk>/", views.dispute_evidence, name="dispute_evidence"),
]
