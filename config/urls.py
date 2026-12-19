"""Root URL configuration for MetroFlow AFC (Web MVT + REST APIs)."""

from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path
from accounts.api_views import LoginAPIView, LogoutAPIView, RegisterAPIView
from afc.api_views import (
    AFCEntryValidateAPIView,
    AFCExitResolveAPIView,
    AFCExitValidateAPIView,
    GateCommandAPIView,
    GateListAPIView,
    GateStatusAPIView,
)
from dashboard.views import home_view, live_screen_view
from fares.api_views import FareCalculateAPIView
from payments.api_views import (
    PaymentConfirmAPIView,
    PaymentCreateAPIView,
    WalletDetailAPIView,
    WalletPayTicketAPIView,
    WalletTopupAPIView,
)
from reports.api_views import DashboardMetricsAPIView, TransactionReportAPIView
from routes.api_views import (
    LiveTrainTelemetryAPIView,
    SitabuldiInterchangeAPIView,
    StationArrivalsAPIView,
)
from stations.api_views import StationDetailAPIView, StationListAPIView
from tickets.api_views import (
    TicketBookAPIView,
    TicketDetailAPIView,
    TicketListAPIView,
    TicketLiveJourneyAPIView,
    TicketQRAPIView,
)

urlpatterns = [
    path('django-admin/', admin.site.urls),
    path('', home_view, name='home'),
    path('live-screen/', live_screen_view, name='live_screen'),
    path('accounts/', include('accounts.urls')),
    path('tickets/', include('tickets.urls')),
    path('payments/', include('payments.urls')),
    path('journeys/', include('journeys.urls')),
    path('afc/', include('afc.urls')),
    path('admin-panel/', include('dashboard.urls')),
    # REST APIs
    path('api/auth/register/', RegisterAPIView.as_view(), name='api_register'),
    path('api/auth/login/', LoginAPIView.as_view(), name='api_login'),
    path('api/auth/logout/', LogoutAPIView.as_view(), name='api_logout'),
    path('api/stations/', StationListAPIView.as_view(), name='api_station_list'),
    path('api/stations/<int:station_id>/', StationDetailAPIView.as_view(), name='api_station_detail'),
    path('api/routes/live-trains/', LiveTrainTelemetryAPIView.as_view(), name='api_live_trains'),
    path('api/routes/station-arrivals/<str:station_code>/', StationArrivalsAPIView.as_view(), name='api_station_arrivals'),
    path('api/routes/sitabuldi-interchange/', SitabuldiInterchangeAPIView.as_view(), name='api_sitabuldi_interchange'),
    path('api/fares/calculate/', FareCalculateAPIView.as_view(), name='api_fare_calculate'),
    path('api/tickets/book/', TicketBookAPIView.as_view(), name='api_ticket_book'),
    path('api/tickets/', TicketListAPIView.as_view(), name='api_ticket_list'),
    path('api/tickets/<str:pk>/', TicketDetailAPIView.as_view(), name='api_ticket_detail'),
    path('api/tickets/<str:pk>/qr/', TicketQRAPIView.as_view(), name='api_ticket_qr'),
    path('api/tickets/<str:pk>/live-journey/', TicketLiveJourneyAPIView.as_view(), name='api_ticket_live_journey'),
    path('api/payments/create/', PaymentCreateAPIView.as_view(), name='api_payment_create'),
    path('api/payments/confirm/', PaymentConfirmAPIView.as_view(), name='api_payment_confirm'),
    path('api/payments/wallet/', WalletDetailAPIView.as_view(), name='api_wallet_detail'),
    path('api/payments/wallet/topup/', WalletTopupAPIView.as_view(), name='api_wallet_topup'),
    path('api/payments/wallet/pay/', WalletPayTicketAPIView.as_view(), name='api_wallet_pay'),
    path('api/afc/entry/validate/', AFCEntryValidateAPIView.as_view(), name='api_afc_entry_validate'),
    path('api/afc/exit/validate/', AFCExitValidateAPIView.as_view(), name='api_afc_exit_validate'),
    path('api/afc/exit/resolve/', AFCExitResolveAPIView.as_view(), name='api_afc_exit_resolve'),
    path('api/afc/gates/', GateListAPIView.as_view(), name='api_gate_list'),
    path('api/afc/gates/<int:pk>/status/', GateStatusAPIView.as_view(), name='api_gate_status'),
    path('api/afc/gates/<int:pk>/commands/', GateCommandAPIView.as_view(), name='api_gate_commands'),
    path('api/reports/dashboard/', DashboardMetricsAPIView.as_view(), name='api_reports_dashboard'),
    path('api/reports/transactions/', TransactionReportAPIView.as_view(), name='api_reports_transactions'),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
