from django.urls import path

from . import views


app_name = "billing"

urlpatterns = [
    path("premium/", views.premium, name="premium"),
    path("checkout/", views.checkout, name="checkout"),
    path("portal/", views.portal, name="portal"),
    path("cancel/", views.cancel_contract, name="cancel"),
    path("withdraw/", views.withdraw_contract, name="withdraw"),
    path("webhook/", views.webhook, name="webhook"),
]
