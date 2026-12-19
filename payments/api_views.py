"""REST API views for simulated payments."""

from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from config.permissions import user_has_role
from payments.models import Payment
from payments.serializers import PaymentConfirmSerializer, PaymentCreateSerializer, PaymentSerializer
from payments.services import (
    PaymentServiceError,
    confirm_demo_payment,
    create_demo_payment,
    get_or_create_wallet,
    pay_with_wallet,
    topup_wallet,
)
from reports.services import get_client_ip
from tickets.models import Ticket
from tickets.services import build_qr_payload_url


class PaymentCreateAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = PaymentCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        ticket = get_object_or_404(Ticket, pk=serializer.validated_data['ticket_id'])
        if ticket.passenger_id != request.user.pk and not user_has_role(request.user, 'ADMIN'):
            raise PermissionDenied('You cannot initiate payment for another passenger\'s ticket.')

        try:
            payment = create_demo_payment(
                ticket=ticket,
                passenger=ticket.passenger,
                payment_method=serializer.validated_data['payment_method'],
                ip_address=get_client_ip(request),
            )
        except PaymentServiceError as exc:
            return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        return Response(
            {
                'message': 'DEMO payment initiated (simulated gateway; no real money charged).',
                'payment': PaymentSerializer(payment).data,
            },
            status=status.HTTP_201_CREATED,
        )


class PaymentConfirmAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = PaymentConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        payment = get_object_or_404(Payment, pk=serializer.validated_data['payment_id'])
        if payment.passenger_id != request.user.pk and not user_has_role(request.user, 'ADMIN'):
            raise PermissionDenied('You cannot confirm another passenger\'s payment.')

        try:
            payment, ticket, raw_token = confirm_demo_payment(
                payment=payment,
                outcome=serializer.validated_data['outcome'],
                actor=request.user,
                ip_address=get_client_ip(request),
            )
        except PaymentServiceError as exc:
            return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        payload = {
            'message': payment.gateway_message,
            'payment': PaymentSerializer(payment).data,
            'ticket_status': ticket.status,
            'ticket_reference': ticket.ticket_reference,
            'qr_image_url': request.build_absolute_uri(ticket.qr_image.url) if ticket.qr_image else None,
        }
        if raw_token:
            payload['qr_payload'] = build_qr_payload_url(raw_token)
        return Response(payload)


class WalletDetailAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        wallet = get_or_create_wallet(request.user)
        txns = [
            {
                'reference': tx.reference,
                'tx_type': tx.tx_type,
                'amount': str(tx.amount),
                'balance_after': str(tx.balance_after),
                'description': tx.description,
                'created_at': tx.created_at,
            }
            for tx in wallet.transactions.all()[:20]
        ]
        return Response(
            {
                'card_number': wallet.card_number,
                'balance': str(wallet.balance),
                'transactions': txns,
            }
        )


class WalletTopupAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        amount = request.data.get('amount')
        try:
            wallet, wtx = topup_wallet(request.user, amount, ip_address=get_client_ip(request))
        except PaymentServiceError as exc:
            return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(
            {
                'message': f'Added ₹{wtx.amount} (DEMO) to Smart Wallet.',
                'balance': str(wallet.balance),
                'reference': wtx.reference,
            }
        )


class WalletPayTicketAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        ticket_id = request.data.get('ticket_id')
        ticket = get_object_or_404(Ticket, pk=ticket_id)
        if ticket.passenger_id != request.user.pk and not user_has_role(request.user, 'ADMIN'):
            raise PermissionDenied('You cannot pay for another passenger\'s ticket.')
        try:
            payment, updated_ticket, raw_token = pay_with_wallet(
                ticket=ticket, passenger=ticket.passenger, ip_address=get_client_ip(request)
            )
        except PaymentServiceError as exc:
            return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(
            {
                'message': payment.gateway_message,
                'payment': PaymentSerializer(payment).data,
                'ticket_status': updated_ticket.status,
                'ticket_reference': updated_ticket.ticket_reference,
                'qr_payload': build_qr_payload_url(raw_token) if raw_token else None,
            }
        )
