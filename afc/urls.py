"""URL patterns for AFC operator console, entry/exit gates, and gate simulator."""

from django.urls import path
from afc import views

app_name = 'afc'

urlpatterns = [
    path('', views.operator_console_view, name='operator_console'),
    path('counter/', views.counter_ticket_view, name='counter_ticket'),
    path('quick-gate/', views.quick_gate_action_view, name='quick_gate'),
    path('entry/', views.entry_gate_view, name='entry_gate'),
    path('exit/', views.exit_gate_view, name='exit_gate'),
    path('kiosk/', views.kiosk_simulator_view, name='kiosk'),
    path('gates/', views.gate_monitor_view, name='gate_monitor'),
    path('transactions/', views.station_transactions_view, name='station_transactions'),
]
