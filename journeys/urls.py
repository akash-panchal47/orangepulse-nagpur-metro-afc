"""URL patterns for passenger journey history."""

from django.urls import path
from journeys import views

app_name = 'journeys'

urlpatterns = [
    path('history/', views.journey_history_view, name='history'),
]
