"""Serializers for metro stations."""

from rest_framework import serializers
from stations.models import Station


class StationSerializer(serializers.ModelSerializer):
    routes = serializers.SerializerMethodField()

    class Meta:
        model = Station
        fields = [
            'station_id',
            'station_name',
            'station_code',
            'colony_name',
            'taluka',
            'district',
            'location',
            'description',
            'is_active',
            'is_popular',
            'routes',
        ]

    def get_routes(self, obj):
        return [
            {
                'route_id': rs.route_id,
                'route_name': rs.route.route_name,
                'route_code': rs.route.route_code,
                'line_color': rs.route.line_color,
                'sequence_number': rs.sequence_number,
            }
            for rs in obj.route_memberships.filter(route__is_active=True).select_related('route').order_by('route__route_name')
        ]
