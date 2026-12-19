"""Ticket and QRToken models for MetroFlow AFC."""

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from config.models import TimeStampedModel


class Ticket(TimeStampedModel):
    class Status(models.TextChoices):
        PENDING_PAYMENT = 'PENDING_PAYMENT', 'Pending Payment'
        BOOKED = 'BOOKED', 'Booked'
        IN_PROGRESS = 'IN_PROGRESS', 'In Progress'
        READY_FOR_RETURN = 'READY_FOR_RETURN', 'Ready for Return (Aana)'
        COMPLETED = 'COMPLETED', 'Completed'
        EXPIRED = 'EXPIRED', 'Expired'
        CANCELLED = 'CANCELLED', 'Cancelled'

    class TripType(models.TextChoices):
        SINGLE = 'SINGLE', 'One-Way (Jana)'
        RETURN = 'RETURN', 'Round Trip (Jana + Aana)'

    class BookingChannel(models.TextChoices):
        ONLINE_USER = 'ONLINE_USER', 'Online Account'
        ONLINE_GUEST = 'ONLINE_GUEST', 'Online Guest (No Login)'
        STATION_COUNTER = 'STATION_COUNTER', 'Station Ticket Counter'

    ticket_reference = models.CharField(max_length=32, unique=True, db_index=True)
    passenger = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='tickets',
    )
    guest_name = models.CharField(max_length=120, blank=True, default='')
    guest_phone = models.CharField(max_length=20, blank=True, default='', db_index=True)
    booking_channel = models.CharField(
        max_length=20,
        choices=BookingChannel.choices,
        default=BookingChannel.ONLINE_USER,
        db_index=True,
    )
    issued_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='counter_issued_tickets',
    )
    source_station = models.ForeignKey(
        'stations.Station',
        on_delete=models.PROTECT,
        related_name='tickets_from',
    )
    destination_station = models.ForeignKey(
        'stations.Station',
        on_delete=models.PROTECT,
        related_name='tickets_to',
    )
    route = models.ForeignKey(
        'routes.MetroRoute',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='tickets',
    )
    route_summary = models.CharField(max_length=255, blank=True)
    station_hops = models.PositiveIntegerField(default=1)
    distance_km = models.DecimalField(max_digits=7, decimal_places=2, default=0)
    journey_date = models.DateField(db_index=True)
    trip_type = models.CharField(
        max_length=12,
        choices=TripType.choices,
        default=TripType.SINGLE,
        db_index=True,
    )
    total_legs = models.PositiveSmallIntegerField(default=1)
    completed_legs = models.PositiveSmallIntegerField(default=0)
    passenger_count = models.PositiveSmallIntegerField(default=1)
    unit_fare = models.DecimalField(max_digits=8, decimal_places=2)
    discount_amount = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    promo_code = models.CharField(max_length=24, blank=True, default='')
    total_fare = models.DecimalField(max_digits=10, decimal_places=2)
    fare_rule = models.ForeignKey(
        'fares.FareRule',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='tickets',
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING_PAYMENT,
        db_index=True,
    )
    valid_from = models.DateTimeField()
    valid_until = models.DateTimeField(db_index=True)
    booked_at = models.DateTimeField(null=True, blank=True)
    qr_image = models.ImageField(upload_to='qr_tickets/', null=True, blank=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['passenger', 'status']),
            models.Index(fields=['journey_date', 'status']),
        ]

    def clean(self):
        super().clean()
        if self.source_station_id and self.destination_station_id:
            if self.source_station_id == self.destination_station_id:
                raise ValidationError('Source and destination stations cannot be the same.')
        if self.passenger_count is not None and (self.passenger_count < 1 or self.passenger_count > 10):
            raise ValidationError({'passenger_count': 'Passenger count must be between 1 and 10.'})

    @property
    def passenger_display_name(self):
        if self.passenger:
            return self.passenger.get_full_name() or self.passenger.username
        if self.guest_name:
            return self.guest_name
        if self.guest_phone:
            return f'Guest ({self.guest_phone})'
        return 'Walk-In / Guest Commuter'

    def __str__(self):
        return f"{self.ticket_reference} ({self.source_station.station_code} → {self.destination_station.station_code})"


class QRToken(TimeStampedModel):
    ticket = models.OneToOneField(
        Ticket,
        on_delete=models.CASCADE,
        related_name='qr_token',
    )
    token_hash = models.CharField(max_length=64, unique=True, db_index=True)
    token_prefix = models.CharField(max_length=12)
    is_active = models.BooleanField(default=True, db_index=True)
    used_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(db_index=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"QRToken({self.ticket.ticket_reference}, active={self.is_active})"
