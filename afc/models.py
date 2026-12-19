"""AFC Gate, GateCommand, and GateTransaction models."""

import uuid
from django.conf import settings
from django.db import models
from config.models import TimeStampedModel


class Gate(TimeStampedModel):
    class GateType(models.TextChoices):
        ENTRY = 'ENTRY', 'Entry Gate'
        EXIT = 'EXIT', 'Exit Gate'

    class Status(models.TextChoices):
        CLOSED = 'CLOSED', 'Closed'
        OPEN = 'OPEN', 'Open'
        LOCKED = 'LOCKED', 'Locked'
        OUT_OF_SERVICE = 'OUT_OF_SERVICE', 'Out of Service'

    class ValidationResult(models.TextChoices):
        NONE = 'NONE', 'None'
        GRANTED = 'GRANTED', 'Granted'
        DENIED = 'DENIED', 'Denied'

    gate_code = models.CharField(max_length=32, unique=True, db_index=True)
    station = models.ForeignKey(
        'stations.Station',
        on_delete=models.PROTECT,
        related_name='gates',
    )
    gate_type = models.CharField(max_length=10, choices=GateType.choices, db_index=True)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.CLOSED,
        db_index=True,
    )
    last_scanned_ticket = models.ForeignKey(
        'tickets.Ticket',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='last_scanned_at_gates',
    )
    last_validation_result = models.CharField(
        max_length=16,
        choices=ValidationResult.choices,
        default=ValidationResult.NONE,
    )
    last_validation_message = models.CharField(max_length=255, blank=True)
    last_transaction_at = models.DateTimeField(null=True, blank=True)
    entry_counter = models.PositiveIntegerField(default=0)
    exit_counter = models.PositiveIntegerField(default=0)
    # Future-ready controller interface for ESP32 / hardware integration
    hardware_node_id = models.CharField(
        max_length=64,
        blank=True,
        help_text='Optional future ESP32/MQTT controller node identifier (simulated in software).',
    )
    api_capabilities = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ['station__station_name', 'gate_type', 'gate_code']
        indexes = [
            models.Index(fields=['station', 'gate_type', 'status']),
        ]

    def __str__(self):
        return f"{self.gate_code} ({self.station.station_code} - {self.gate_type})"


class GateCommand(TimeStampedModel):
    class CommandType(models.TextChoices):
        OPEN = 'OPEN', 'Open Gate'
        CLOSE = 'CLOSE', 'Close Gate'
        LOCK = 'LOCK', 'Lock Gate'
        UNLOCK = 'UNLOCK', 'Unlock Gate'
        MAINTENANCE_ON = 'MAINTENANCE_ON', 'Enable Maintenance Mode'
        MAINTENANCE_OFF = 'MAINTENANCE_OFF', 'Exit Maintenance Mode'
        PASSAGE_SENSOR = 'PASSAGE_SENSOR', 'Passage Sensor Triggered'

    class Status(models.TextChoices):
        PENDING = 'PENDING', 'Pending'
        ACKNOWLEDGED = 'ACKNOWLEDGED', 'Acknowledged'
        EXPIRED = 'EXPIRED', 'Expired'
        REJECTED = 'REJECTED', 'Rejected'

    command_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    idempotency_key = models.CharField(max_length=64, unique=True, db_index=True)
    gate = models.ForeignKey(Gate, on_delete=models.PROTECT, related_name='commands')
    command_type = models.CharField(max_length=24, choices=CommandType.choices)
    issued_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='issued_gate_commands',
    )
    ticket = models.ForeignKey(
        'tickets.Ticket',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='gate_commands',
    )
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )
    expires_at = models.DateTimeField(db_index=True)
    executed_at = models.DateTimeField(null=True, blank=True)
    notes = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"Cmd({self.gate.gate_code}: {self.command_type} [{self.status}])"


class GateTransaction(TimeStampedModel):
    class TransactionType(models.TextChoices):
        ENTRY = 'ENTRY', 'Entry Scan'
        EXIT = 'EXIT', 'Exit Scan'
        EXCEPTION_RESOLUTION = 'EXCEPTION_RESOLUTION', 'Operator Exception Resolution'

    class Result(models.TextChoices):
        SUCCESS = 'SUCCESS', 'Success'
        FAILED = 'FAILED', 'Failed'

    transaction_ref = models.CharField(max_length=40, unique=True, db_index=True)
    gate = models.ForeignKey(Gate, on_delete=models.PROTECT, related_name='transactions')
    station = models.ForeignKey(
        'stations.Station',
        on_delete=models.PROTECT,
        related_name='gate_transactions',
    )
    ticket = models.ForeignKey(
        'tickets.Ticket',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='gate_transactions',
    )
    operator = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='operated_gate_transactions',
    )
    transaction_type = models.CharField(max_length=24, choices=TransactionType.choices, db_index=True)
    result = models.CharField(max_length=12, choices=Result.choices, db_index=True)
    failure_reason = models.CharField(max_length=255, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['station', 'transaction_type', 'result']),
            models.Index(fields=['created_at', 'result']),
        ]

    def __str__(self):
        return f"{self.transaction_ref} ({self.transaction_type} - {self.result})"
