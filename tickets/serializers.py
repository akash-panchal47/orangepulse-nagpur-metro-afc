"""Serializers for tickets and journey summary."""

from django.utils import timezone
from rest_framework import serializers
from stations.models import Station
from tickets.models import Ticket


class TicketBookSerializer(serializers.Serializer):
    source_station_id = serializers.IntegerField()
    destination_station_id = serializers.IntegerField()
    journey_date = serializers.DateField(default=timezone.localdate)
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
        if attrs['journey_date'] < timezone.localdate():
            raise serializers.ValidationError({'journey_date': 'Journey date cannot be in the past.'})
        attrs['source_station'] = source
        attrs['destination_station'] = dest
        return attrs


class TicketSerializer(serializers.ModelSerializer):
    source_station_name = serializers.CharField(source='source_station.station_name', read_only=True)
    source_station_code = serializers.CharField(source='source_station.station_code', read_only=True)
    destination_station_name = serializers.CharField(source='destination_station.station_name', read_only=True)
    destination_station_code = serializers.CharField(source='destination_station.station_code', read_only=True)
    passenger_username = serializers.SerializerMethodField()
    passenger_display_name = serializers.CharField(read_only=True)
    journey_status = serializers.CharField(source='journey.status', read_only=True)
    qr_image_url = serializers.SerializerMethodField()

    def get_passenger_username(self, obj):
        return obj.passenger.username if obj.passenger else obj.passenger_display_name

    class Meta:
        model = Ticket
        fields = [
            'id',
            'ticket_reference',
            'passenger_username',
            'passenger_display_name',
            'booking_channel',
            'source_station',
            'source_station_name',
            'source_station_code',
            'destination_station',
            'destination_station_name',
            'destination_station_code',
            'route_summary',
            'station_hops',
            'distance_km',
            'journey_date',
            'trip_type',
            'total_legs',
            'completed_legs',
            'passenger_count',
            'unit_fare',
            'discount_amount',
            'promo_code',
            'total_fare',
            'status',
            'journey_status',
            'valid_from',
            'valid_until',
            'booked_at',
            'qr_image_url',
            'created_at',
        ]

    def get_qr_image_url(self, obj):
        if obj.qr_image:
            request = self.context.get('request')
            return request.build_absolute_uri(obj.qr_image.url) if request else obj.qr_image.url
        return None
