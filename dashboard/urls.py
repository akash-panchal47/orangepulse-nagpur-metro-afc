"""URL patterns for Admin Portal."""

from django.urls import path
from dashboard import views

app_name = 'dashboard'

urlpatterns = [
    path('', views.admin_home_view, name='admin_home'),
    path('stations/', views.admin_stations_view, name='stations'),
    path('stations/<int:station_id>/toggle/', views.admin_station_toggle_view, name='station_toggle'),
    path('routes/', views.admin_routes_view, name='routes'),
    path('routes/<int:route_id>/', views.admin_route_detail_view, name='route_detail'),
    path('fares/', views.admin_fares_view, name='fares'),
    path('passengers/', views.admin_passengers_view, name='passengers'),
    path('tickets/', views.admin_tickets_view, name='tickets'),
    path('transactions/', views.admin_transactions_view, name='transactions'),
    path('audit-logs/', views.admin_audit_logs_view, name='audit_logs'),
]
