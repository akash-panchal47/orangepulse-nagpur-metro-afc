"""URL patterns for passenger ticket booking and viewing."""

from django.urls import path
from tickets import views

app_name = 'tickets'

urlpatterns = [
    path('book/', views.book_ticket_view, name='book'),
    path('find/', views.find_ticket_view, name='find'),
    path('my/', views.my_tickets_view, name='my_tickets'),
    path('<str:ticket_reference>/', views.ticket_detail_view, name='detail'),
    path('<str:ticket_reference>/qr/download/', views.download_qr_view, name='download_qr'),
    path('<str:ticket_reference>/cancel/', views.cancel_ticket_view, name='cancel'),
]
