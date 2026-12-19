"""User and PassengerProfile models for MetroFlow AFC."""

from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.core.exceptions import ValidationError
from django.db import models
from config.models import TimeStampedModel


class CustomUser(AbstractUser, TimeStampedModel):
    class Role(models.TextChoices):
        PASSENGER = 'PASSENGER', 'Passenger'
        ADMIN = 'ADMIN', 'Admin'
        AFC_OPERATOR = 'AFC_OPERATOR', 'AFC Operator'

    email = models.EmailField(unique=True)
    role = models.CharField(
        max_length=20,
        choices=Role.choices,
        default=Role.PASSENGER,
        db_index=True,
    )
    phone = models.CharField(max_length=20, blank=True)
    assigned_station = models.ForeignKey(
        'stations.Station',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='assigned_operators',
    )

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['role', 'is_active']),
        ]

    def clean(self):
        super().clean()
        if self.role == self.Role.AFC_OPERATOR and not self.assigned_station:
            raise ValidationError({'assigned_station': 'AFC Operators must be assigned to a metro station.'})

    @property
    def is_passenger(self):
        return self.role == self.Role.PASSENGER

    @property
    def is_admin_role(self):
        return self.role == self.Role.ADMIN or self.is_superuser

    @property
    def is_afc_operator(self):
        return self.role == self.Role.AFC_OPERATOR

    def __str__(self):
        return f"{self.username} ({self.get_role_display()})"


class PassengerProfile(TimeStampedModel):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='passenger_profile',
    )
    full_name = models.CharField(max_length=150)
    phone = models.CharField(max_length=20, blank=True)
    date_of_birth = models.DateField(null=True, blank=True)
    address = models.TextField(blank=True)
    emergency_contact = models.CharField(max_length=20, blank=True)

    class Meta:
        ordering = ['full_name']

    def __str__(self):
        return f"{self.full_name} (@{self.user.username})"
