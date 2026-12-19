"""MetroRoute and RouteStation models for MetroFlow AFC."""

from django.core.exceptions import ValidationError
from django.db import models
from config.models import TimeStampedModel


class MetroRoute(TimeStampedModel):
    route_name = models.CharField(max_length=120, unique=True)
    route_code = models.CharField(max_length=20, unique=True, db_index=True)
    line_color = models.CharField(max_length=16, default='#F28C28')
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        ordering = ['route_name']

    def save(self, *args, **kwargs):
        self.route_code = (self.route_code or '').strip().upper()
        self.route_name = (self.route_name or '').strip()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.route_name} ({self.route_code})"


class RouteStation(TimeStampedModel):
    route = models.ForeignKey(
        MetroRoute,
        on_delete=models.CASCADE,
        related_name='route_stations',
    )
    station = models.ForeignKey(
        'stations.Station',
        on_delete=models.PROTECT,
        related_name='route_memberships',
    )
    sequence_number = models.PositiveIntegerField()
    distance_from_origin = models.DecimalField(
        max_digits=7,
        decimal_places=2,
        default=0,
        help_text='Cumulative distance in kilometers from the route origin station.',
    )

    class Meta:
        ordering = ['route', 'sequence_number']
        constraints = [
            models.UniqueConstraint(fields=['route', 'station'], name='uniq_route_station'),
            models.UniqueConstraint(fields=['route', 'sequence_number'], name='uniq_route_sequence'),
        ]
        indexes = [
            models.Index(fields=['route', 'sequence_number']),
        ]

    def clean(self):
        super().clean()
        if self.sequence_number is not None and self.sequence_number < 1:
            raise ValidationError({'sequence_number': 'Sequence number must be 1 or greater.'})
        if self.distance_from_origin is not None and self.distance_from_origin < 0:
            raise ValidationError({'distance_from_origin': 'Distance cannot be negative.'})

    def __str__(self):
        return f"{self.route.route_code} #{self.sequence_number}: {self.station.station_name}"
