"""Web views for Simulated Checkout, MetroFlow Smart Wallet, and Printable Receipts."""

from decimal import Decimal, ROUND_HALF_UP
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from config.permissions import user_has_role
from fares.services import FareCalculationError, resolve_promo_code
from payments.models import Payment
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
from tickets.services import can_access_ticket


def checkout_view(request, ticket_reference):
    ticket = get_object_or_404(
        Ticket.objects.select_related('source_station', 'destination_station', 'passenger', 'fare_rule'),
        ticket_reference=ticket_reference.upper(),
    )
    if not can_access_ticket(request, ticket):
        if not request.user.is_authenticated:
            return redirect('accounts:login')
        raise PermissionDenied('You cannot pay for another passenger\'s ticket.')

    if ticket.status in (Ticket.Status.BOOKED, Ticket.Status.READY_FOR_RETURN, Ticket.Status.IN_PROGRESS, Ticket.Status.COMPLETED):
        return redirect('tickets:detail', ticket_reference=ticket.ticket_reference)

    if ticket.status != Ticket.Status.PENDING_PAYMENT:
        messages.warning(request, f'Ticket is currently {ticket.get_status_display()} and cannot be paid.')
        return redirect('tickets:detail', ticket_reference=ticket.ticket_reference)

    if timezone.now() > ticket.valid_until:
        ticket.status = Ticket.Status.EXPIRED
        ticket.save(update_fields=['status', 'updated_at'])
        messages.warning(request, 'This ticket reservation expired before payment. Please book a new ticket.')
        return redirect('tickets:detail', ticket_reference=ticket.ticket_reference)

    wallet = get_or_create_wallet(ticket.passenger) if ticket.passenger else None
    discount_pct = Decimal(ticket.fare_rule.wallet_discount_percent) if ticket.fare_rule else Decimal('0.00')
    wallet_discount = (ticket.total_fare * discount_pct / Decimal('100')).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    wallet_payable = max(Decimal('1.00'), (ticket.total_fare - wallet_discount).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))

    if request.method == 'POST':
        action = request.POST.get('action', 'gateway_pay')
        if action == 'wallet_pay':
            if not ticket.passenger:
                messages.error(request, 'Smart Wallet requires a signed-in passenger account. Use Demo UPI or Card.')
            else:
                try:
                    payment, updated_ticket, _ = pay_with_wallet(
                        ticket=ticket,
                        passenger=ticket.passenger,
                        ip_address=get_client_ip(request),
                    )
                    messages.success(
                        request,
                        f'Paid ₹{payment.amount} via OrangePulse Smart Wallet! Your QR E-Ticket is active.',
                    )
                    return redirect('tickets:detail', ticket_reference=updated_ticket.ticket_reference)
                except PaymentServiceError as exc:
                    messages.error(request, str(exc))
        elif action == 'apply_promo':
            promo_input = request.POST.get('promo_code', '').strip().upper()
            if ticket.promo_code:
                messages.info(request, f'Promo code {ticket.promo_code} is already applied to this booking.')
            else:
                try:
                    promo_obj = resolve_promo_code(promo_input)
                    if not promo_obj:
                        raise FareCalculationError('Enter a promo code first.')
                    disc = min(
                        Decimal(promo_obj.max_discount_amount),
                        (ticket.total_fare * Decimal(promo_obj.discount_percent) / Decimal('100')).quantize(
                            Decimal('0.01'), rounding=ROUND_HALF_UP
                        ),
                    )
                    ticket.promo_code = promo_obj.code
                    ticket.discount_amount = (ticket.discount_amount + disc).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
                    ticket.total_fare = max(Decimal('1.00'), ticket.total_fare - disc)
                    ticket.save(update_fields=['promo_code', 'discount_amount', 'total_fare', 'updated_at'])
                    messages.success(request, f'Promo {promo_obj.code} applied! Saved ₹{disc}.')
                    return redirect('payments:checkout', ticket_reference=ticket.ticket_reference)
                except FareCalculationError as exc:
                    messages.error(request, str(exc))
        else:
            payment_method = request.POST.get('payment_method', Payment.Method.DEMO_UPI)
            outcome = request.POST.get('outcome', Payment.Status.SUCCESS).upper()
            actor = request.user if request.user.is_authenticated else None
            try:
                payment = create_demo_payment(
                    ticket=ticket,
                    passenger=ticket.passenger,
                    payment_method=payment_method,
                    ip_address=get_client_ip(request),
                )
                payment, updated_ticket, _ = confirm_demo_payment(
                    payment=payment,
                    outcome=outcome,
                    actor=actor,
                    ip_address=get_client_ip(request),
                )
                if outcome == Payment.Status.SUCCESS:
                    messages.success(request, 'DEMO payment succeeded! Your QR Metro E-Ticket is now active.')
                    return redirect('tickets:detail', ticket_reference=updated_ticket.ticket_reference)
                elif outcome == Payment.Status.FAILED:
                    messages.error(request, 'Simulated DEMO payment failed. No ticket was issued. You can retry below.')
                else:
                    messages.warning(request, 'Simulated DEMO payment was cancelled. No ticket was issued.')
            except PaymentServiceError as exc:
                messages.error(request, str(exc))

    past_attempts = ticket.payments.order_by('-created_at')
    return render(
        request,
        'passenger/payment.html',
        {
            'ticket': ticket,
            'wallet': wallet,
            'wallet_discount_pct': discount_pct,
            'wallet_discount': wallet_discount,
            'wallet_payable': wallet_payable,
            'past_attempts': past_attempts,
            'methods': [
                (Payment.Method.DEMO_UPI, 'Simulated UPI (DEMO)'),
                (Payment.Method.DEMO_CARD, 'Simulated Debit/Credit Card (DEMO)'),
                (Payment.Method.DEMO_WALLET, 'Simulated Third-Party Wallet (DEMO)'),
            ],
        },
    )


@login_required
def wallet_view(request):
    wallet = get_or_create_wallet(request.user)
    if request.method == 'POST':
        amount = request.POST.get('amount', '0')
        try:
            wallet, wtx = topup_wallet(request.user, amount, ip_address=get_client_ip(request))
            messages.success(request, f'Added ₹{wtx.amount} (DEMO) to your Smart Wallet. New balance: ₹{wallet.balance}.')
            return redirect('payments:wallet')
        except PaymentServiceError as exc:
            messages.error(request, str(exc))

    txns = wallet.transactions.select_related('ticket')[:25]
    return render(request, 'passenger/wallet.html', {'wallet': wallet, 'transactions': txns})


def receipt_view(request, payment_reference):
    payment = get_object_or_404(
        Payment.objects.select_related('ticket', 'ticket__source_station', 'ticket__destination_station', 'passenger'),
        payment_reference=payment_reference.upper(),
    )
    if not can_access_ticket(request, payment.ticket):
        if not request.user.is_authenticated:
            return redirect('accounts:login')
        raise PermissionDenied('You do not have permission to view this receipt.')
    return render(request, 'passenger/receipt.html', {'payment': payment})
