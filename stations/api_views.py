"""REST API views for metro stations."""

from django.db.models import Q
from rest_framework import generics
from rest_framework.permissions import AllowAny
from stations.models import Station
from stations.serializers import StationSerializer


class StationListAPIView(generics.ListAPIView):
    permission_classes = [AllowAny]
    serializer_class = StationSerializer

    def get_queryset(self):
        qs = Station.objects.prefetch_related('route_memberships__route').order_by('station_name')
        active_only = self.request.query_params.get('active', 'true').lower()
        if active_only != 'false':
            qs = qs.filter(is_active=True)
        q = self.request.query_params.get('q', '').strip()
        if q:
            qs = qs.filter(
                Q(station_name__icontains=q)
                | Q(station_code__icontains=q)
                | Q(colony_name__icontains=q)
                | Q(taluka__icontains=q)
                | Q(district__icontains=q)
                | Q(location__icontains=q)
            )
        taluka = self.request.query_params.get('taluka', '').strip()
        if taluka:
            qs = qs.filter(taluka__iexact=taluka)
        district = self.request.query_params.get('district', '').strip()
        if district:
            qs = qs.filter(district__iexact=district)
        return qs


class StationDetailAPIView(generics.RetrieveAPIView):
    permission_classes = [AllowAny]
    serializer_class = StationSerializer
    queryset = Station.objects.prefetch_related('route_memberships__route')
    lookup_field = 'station_id'
