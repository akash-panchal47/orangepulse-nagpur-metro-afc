"""REST API views for live Nagpur Metro train positions, station arrivals, and interchange telemetry."""

from django.shortcuts import get_object_or_404
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from routes.services import get_live_nagpur_trains, get_sitabuldi_interchange_status, get_station_arrivals
from stations.models import Station


class LiveTrainTelemetryAPIView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        return Response(get_live_nagpur_trains())


class StationArrivalsAPIView(APIView):
    permission_classes = [AllowAny]

    def get(self, request, station_code):
        station = get_object_or_404(Station, station_code=station_code.upper(), is_active=True)
        arrivals = get_station_arrivals(station)
        return Response({
            'station': {
                'station_id': station.station_id,
                'station_name': station.station_name,
                'station_code': station.station_code,
                'colony_name': station.colony_name,
            },
            'arrivals': arrivals[:6],
        })


class SitabuldiInterchangeAPIView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        return Response(get_sitabuldi_interchange_status())
