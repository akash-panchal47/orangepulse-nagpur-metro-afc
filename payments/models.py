"""Payment models for MetroFlow AFC (Simulated Demo Gateway)."""

from django.conf import settings
from django.db import models
from config.models import TimeStampedModel


class Payment(TimeStampedModel):
    class Status(models.TextChoices):
        INITIATED = 'INITIATED', 'Initiated'
        SUCCESS = 'SUCCESS', 'Success (DEMO)'
        FAILED = 'FAILED', 'Failed (DEMO)'
        CANCELLED = 'CANCELLED', 'Cancelled (DEMO)'
        REFUNDED = 'REFUNDED', 'Refunded to Wallet (DEMO)'

    class Method(models.TextChoices):
        METRO_WALLET = 'METRO_WALLET', 'OrangePulse Smart Wallet (DEMO)'
        DEMO_UPI = 'DEMO_UPI', 'Simulated UPI (DEMO)'
        DEMO_CARD = 'DEMO_CARD', 'Simulated Card (DEMO)'
        DEMO_WALLET = 'DEMO_WALLET', 'Simulated Metro Wallet (DEMO)'
        COUNTER_CASH = 'COUNTER_CASH', 'Station Counter Cash (DEMO)'
        COUNTER_UPI = 'COUNTER_UPI', 'Station Counter UPI (DEMO)'
        DEMO_EXCESS_FARE = 'DEMO_EXCESS_FARE', 'Simulated Excess Fare (DEMO)'

    class PaymentType(models.TextChoices):
        TICKET_BOOKING = 'TICKET_BOOKING', 'Ticket Booking'
        EXCESS_FARE = 'EXCESS_FARE', 'Excess Fare Adjustment'

    payment_reference = models.CharField(max_length=40, unique=True, db_index=True)
    ticket = models.ForeignKey(
        'tickets.Ticket',
        on_delete=models.PROTECT,
        related_name='payments',
    )
    passenger = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='payments',
    )
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    payment_method = models.CharField(
        max_length=24,
        choices=Method.choices,
        default=Method.DEMO_UPI,
    )
    payment_type = models.CharField(
        max_length=24,
        choices=PaymentType.choices,
        default=PaymentType.TICKET_BOOKING,
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.INITIATED,
        db_index=True,
    )
    is_demo = models.BooleanField(default=True)
    gateway_message = models.CharField(max_length=255, blank=True)
    confirmed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['status', 'created_at']),
            models.Index(fields=['passenger', 'status']),
        ]

    def __str__(self):
        return f"{self.payment_reference} - ₹{self.amount} [{self.status}]"


class MetroWallet(TimeStampedModel):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='metro_wallet',
    )
    card_number = models.CharField(max_length=24, unique=True, db_index=True)
    balance = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return f"{self.card_number} ({self.user.username}: ₹{self.balance})"


class WalletTransaction(TimeStampedModel):
    class TxType(models.TextChoices):
        TOPUP = 'TOPUP', 'Demo Top-Up'
        DEBIT = 'DEBIT', 'Ticket Payment'
        REFUND = 'REFUND', 'Cancellation Refund'
        CASHBACK = 'CASHBACK', 'Smart Card Discount'

    wallet = models.ForeignKey(MetroWallet, on_delete=models.PROTECT, related_name='transactions')
    reference = models.CharField(max_length=40, unique=True, db_index=True)
    tx_type = models.CharField(max_length=16, choices=TxType.choices, db_index=True)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    balance_after = models.DecimalField(max_digits=10, decimal_places=2)
    description = models.CharField(max_length=255, blank=True)
    ticket = models.ForeignKey(
        'tickets.Ticket',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='wallet_transactions',
    )

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.reference} ({self.tx_type}: ₹{self.amount})"
