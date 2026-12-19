"""Journey tracking models for MetroFlow AFC."""

from django.conf import settings
from django.db import models
from config.models import TimeStampedModel


class Journey(TimeStampedModel):
    class Status(models.TextChoices):
        NOT_STARTED = 'NOT_STARTED', 'Not Started'
        IN_PROGRESS = 'IN_PROGRESS', 'In Progress'
        READY_FOR_RETURN = 'READY_FOR_RETURN', 'Ready for Return'
        COMPLETED = 'COMPLETED', 'Completed'
        MISMATCH_HOLD = 'MISMATCH_HOLD', 'Destination Mismatch Hold'
        OVERSTAY_HOLD = 'OVERSTAY_HOLD', 'Overstay Limit Exceeded'
        RESOLVED_BY_OPERATOR = 'RESOLVED_BY_OPERATOR', 'Resolved by Operator'
        ABANDONED = 'ABANDONED', 'Abandoned / Unresolved'

    ticket = models.OneToOneField(
        'tickets.Ticket',
        on_delete=models.PROTECT,
        related_name='journey',
    )
    booked_source = models.ForeignKey(
        'stations.Station',
        on_delete=models.PROTECT,
        related_name='booked_source_journeys',
    )
    booked_destination = models.ForeignKey(
        'stations.Station',
        on_delete=models.PROTECT,
        related_name='booked_destination_journeys',
    )
    actual_entry_station = models.ForeignKey(
        'stations.Station',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='actual_entry_journeys',
    )
    actual_exit_station = models.ForeignKey(
        'stations.Station',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='actual_exit_journeys',
    )
    entry_timestamp = models.DateTimeField(null=True, blank=True, db_index=True)
    exit_timestamp = models.DateTimeField(null=True, blank=True, db_index=True)
    duration_seconds = models.PositiveIntegerField(null=True, blank=True)
    return_entry_station = models.ForeignKey(
        'stations.Station',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='return_entry_journeys',
    )
    return_exit_station = models.ForeignKey(
        'stations.Station',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='return_exit_journeys',
    )
    return_entry_timestamp = models.DateTimeField(null=True, blank=True)
    return_exit_timestamp = models.DateTimeField(null=True, blank=True)
    return_duration_seconds = models.PositiveIntegerField(null=True, blank=True)
    overstay_minutes = models.PositiveIntegerField(default=0)
    status = models.CharField(
        max_length=24,
        choices=Status.choices,
        default=Status.NOT_STARTED,
        db_index=True,
    )
    excess_fare_due = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    excess_fare_paid = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    resolution_notes = models.TextField(blank=True)
    resolved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='resolved_journeys',
    )

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['status', 'created_at']),
        ]

    @property
    def duration_display(self):
        if self.duration_seconds is None:
            return '-'
        mins, secs = divmod(self.duration_seconds, 60)
        hours, mins = divmod(mins, 60)
        if hours:
            return f"{hours}h {mins}m {secs}s"
        return f"{mins}m {secs}s"

    def __str__(self):
        return f"Journey({self.ticket.ticket_reference} - {self.status})"
