"""REST API views for Admin Dashboard metrics and transaction reports."""

from django.db.models import Q
from rest_framework import generics
from rest_framework.response import Response
from rest_framework.views import APIView
from afc.models import GateTransaction
from afc.serializers import GateTransactionSerializer
from config.permissions import IsAdminRole, IsOperatorOrAdmin, resolve_authorized_station, user_has_role
from reports.services import get_dashboard_metrics


class DashboardMetricsAPIView(APIView):
    permission_classes = [IsAdminRole]

    def get(self, request):
        days = int(request.query_params.get('days', 7))
        days = max(3, min(days, 30))
        return Response(get_dashboard_metrics(days=days))


class TransactionReportAPIView(generics.ListAPIView):
    permission_classes = [IsOperatorOrAdmin]
    serializer_class = GateTransactionSerializer

    def get_queryset(self):
        qs = GateTransaction.objects.select_related('gate', 'station', 'ticket', 'operator')
        if not user_has_role(self.request.user, 'ADMIN'):
            station = resolve_authorized_station(self.request.user)
            qs = qs.filter(station=station)
        else:
            station_id = self.request.query_params.get('station_id')
            if station_id:
                qs = qs.filter(station_id=station_id)

        tx_type = self.request.query_params.get('transaction_type', '').strip().upper()
        if tx_type:
            qs = qs.filter(transaction_type=tx_type)
        result = self.request.query_params.get('result', '').strip().upper()
        if result:
            qs = qs.filter(result=result)
        q = self.request.query_params.get('q', '').strip()
        if q:
            qs = qs.filter(
                Q(transaction_ref__icontains=q)
                | Q(ticket__ticket_reference__icontains=q)
                | Q(gate__gate_code__icontains=q)
            )
        return qs.order_by('-created_at')
