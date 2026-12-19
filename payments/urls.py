"""URL patterns for simulated payment checkout, Smart Wallet, and receipts."""

from django.urls import path
from payments import views

app_name = 'payments'

urlpatterns = [
    path('checkout/<str:ticket_reference>/', views.checkout_view, name='checkout'),
    path('wallet/', views.wallet_view, name='wallet'),
    path('receipt/<str:payment_reference>/', views.receipt_view, name='receipt'),
]
