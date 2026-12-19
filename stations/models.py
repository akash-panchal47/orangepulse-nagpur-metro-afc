"""Station models for MetroFlow AFC."""

from django.db import models
from config.models import TimeStampedModel


class Station(TimeStampedModel):
    station_id = models.BigAutoField(primary_key=True)
    station_name = models.CharField(max_length=120, unique=True)
    station_code = models.CharField(max_length=16, unique=True, db_index=True)
    colony_name = models.CharField(max_length=120, blank=True, default='')
    taluka = models.CharField(max_length=100, blank=True, default='', db_index=True)
    district = models.CharField(max_length=100, blank=True, default='Maharashtra', db_index=True)
    location = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True, db_index=True)
    is_popular = models.BooleanField(default=False)

    class Meta:
        ordering = ['station_name']
        indexes = [
            models.Index(fields=['is_active', 'station_name']),
        ]

    def save(self, *args, **kwargs):
        self.station_code = (self.station_code or '').strip().upper()
        self.station_name = (self.station_name or '').strip()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.station_name} ({self.station_code})"
