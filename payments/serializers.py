"""Serializers for simulated payment gateway APIs."""

from rest_framework import serializers
from payments.models import Payment


class PaymentCreateSerializer(serializers.Serializer):
    ticket_id = serializers.IntegerField()
    payment_method = serializers.ChoiceField(
        choices=[
            Payment.Method.DEMO_UPI,
            Payment.Method.DEMO_CARD,
            Payment.Method.DEMO_WALLET,
        ],
        default=Payment.Method.DEMO_UPI,
    )


class PaymentConfirmSerializer(serializers.Serializer):
    payment_id = serializers.IntegerField()
    outcome = serializers.ChoiceField(
        choices=[
            Payment.Status.SUCCESS,
            Payment.Status.FAILED,
            Payment.Status.CANCELLED,
        ]
    )


class PaymentSerializer(serializers.ModelSerializer):
    ticket_reference = serializers.CharField(source='ticket.ticket_reference', read_only=True)

    class Meta:
        model = Payment
        fields = [
            'id',
            'payment_reference',
            'ticket',
            'ticket_reference',
            'amount',
            'payment_method',
            'payment_type',
            'status',
            'is_demo',
            'gateway_message',
            'confirmed_at',
            'created_at',
        ]
