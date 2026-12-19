"""FareRule models for MetroFlow AFC."""

from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone
from config.models import TimeStampedModel


class FareRule(TimeStampedModel):
    name = models.CharField(max_length=120, default='Standard Metro Fare')
    minimum_fare = models.DecimalField(max_digits=8, decimal_places=2)
    per_station_rate = models.DecimalField(max_digits=8, decimal_places=2)
    distance_rate = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        default=0,
        help_text='Optional additional rate per km when distance pricing is enabled.',
    )
    maximum_fare = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True)
    transfer_surcharge = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    return_discount_percent = models.DecimalField(max_digits=5, decimal_places=2, default=10)
    wallet_discount_percent = models.DecimalField(max_digits=5, decimal_places=2, default=10)
    max_journey_minutes = models.PositiveIntegerField(default=180)
    overstay_penalty_per_hour = models.DecimalField(max_digits=8, decimal_places=2, default=10)
    effective_from = models.DateTimeField(default=timezone.now, db_index=True)
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        ordering = ['-effective_from', '-created_at']
        indexes = [
            models.Index(fields=['is_active', 'effective_from']),
        ]

    def clean(self):
        super().clean()
        if self.minimum_fare is not None and self.minimum_fare <= 0:
            raise ValidationError({'minimum_fare': 'Minimum fare must be greater than zero.'})
        if self.per_station_rate is not None and self.per_station_rate < 0:
            raise ValidationError({'per_station_rate': 'Per-station rate cannot be negative.'})
        if self.distance_rate is not None and self.distance_rate < 0:
            raise ValidationError({'distance_rate': 'Distance rate cannot be negative.'})
        if self.maximum_fare is not None and self.minimum_fare is not None:
            if self.maximum_fare < self.minimum_fare:
                raise ValidationError({'maximum_fare': 'Maximum fare cannot be less than minimum fare.'})

    def __str__(self):
        return f"{self.name} (Min ₹{self.minimum_fare}, +₹{self.per_station_rate}/hop)"


class PromoCode(TimeStampedModel):
    code = models.CharField(max_length=24, unique=True, db_index=True)
    description = models.CharField(max_length=180, blank=True)
    discount_percent = models.DecimalField(max_digits=5, decimal_places=2, default=10)
    max_discount_amount = models.DecimalField(max_digits=8, decimal_places=2, default=50)
    is_active = models.BooleanField(default=True, db_index=True)
    valid_until = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['code']

    def save(self, *args, **kwargs):
        self.code = (self.code or '').strip().upper()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.code} ({self.discount_percent}% off, max ₹{self.max_discount_amount})"
