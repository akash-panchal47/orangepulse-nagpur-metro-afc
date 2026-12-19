"""Serializers for fare calculation API."""

from rest_framework import serializers
from stations.models import Station


class FareCalculateRequestSerializer(serializers.Serializer):
    source_station_id = serializers.IntegerField()
    destination_station_id = serializers.IntegerField()
    passenger_count = serializers.IntegerField(min_value=1, max_value=10, default=1)
    trip_type = serializers.ChoiceField(choices=['SINGLE', 'RETURN'], default='SINGLE')
    promo_code = serializers.CharField(max_length=24, required=False, allow_blank=True, default='')

    def validate(self, attrs):
        if attrs['source_station_id'] == attrs['destination_station_id']:
            raise serializers.ValidationError('Source and destination stations cannot be the same.')
        source = Station.objects.filter(pk=attrs['source_station_id'], is_active=True).first()
        dest = Station.objects.filter(pk=attrs['destination_station_id'], is_active=True).first()
        if not source:
            raise serializers.ValidationError({'source_station_id': 'Invalid or inactive source station.'})
        if not dest:
            raise serializers.ValidationError({'destination_station_id': 'Invalid or inactive destination station.'})
        attrs['source_station'] = source
        attrs['destination_station'] = dest
        return attrs
