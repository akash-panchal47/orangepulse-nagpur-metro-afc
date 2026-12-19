"""Simulated payment gateway and MetroFlow Smart Wallet services (DEMO ONLY)."""

from decimal import Decimal, ROUND_HALF_UP
import secrets
from django.db import transaction
from django.utils import timezone
from payments.models import MetroWallet, Payment, WalletTransaction
from reports.services import log_audit
from tickets.models import Ticket
from tickets.services import issue_qr_for_ticket


class PaymentServiceError(ValueError):
    """Raised on invalid simulated payment or wallet operations."""


def generate_payment_reference():
    return f"DEMO-PAY-{timezone.localdate():%Y%m%d}-{secrets.token_hex(3).upper()}"


def generate_wallet_tx_ref(prefix='WLT'):
    return f"{prefix}-{timezone.localdate():%Y%m%d}-{secrets.token_hex(3).upper()}"


def get_or_create_wallet(user):
    wallet = MetroWallet.objects.filter(user=user).first()
    if wallet:
        return wallet
    card_num = f"MF-NCMC-{secrets.token_hex(2).upper()}-{secrets.token_hex(2).upper()}"
    while MetroWallet.objects.filter(card_number=card_num).exists():
        card_num = f"MF-NCMC-{secrets.token_hex(2).upper()}-{secrets.token_hex(2).upper()}"
    return MetroWallet.objects.create(user=user, card_number=card_num, balance=Decimal('0.00'))


@transaction.atomic
def topup_wallet(user, amount, ip_address=None):
    try:
        amount = Decimal(str(amount)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    except Exception as exc:
        raise PaymentServiceError('Enter a valid top-up amount.') from exc
    if amount <= 0 or amount > Decimal('5000.00'):
        raise PaymentServiceError('Top-up amount must be between ₹1 and ₹5,000 (DEMO).')

    wallet = get_or_create_wallet(user)
    locked_wallet = MetroWallet.objects.select_for_update().get(pk=wallet.pk)
    locked_wallet.balance = (locked_wallet.balance + amount).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    locked_wallet.save(update_fields=['balance', 'updated_at'])

    wtx = WalletTransaction.objects.create(
        wallet=locked_wallet,
        reference=generate_wallet_tx_ref('TOP'),
        tx_type=WalletTransaction.TxType.TOPUP,
        amount=amount,
        balance_after=locked_wallet.balance,
        description='Simulated DEMO wallet recharge',
    )
    log_audit(
        actor=user,
        action='DEMO_WALLET_TOPUP',
        target_model='MetroWallet',
        target_id=locked_wallet.card_number,
        details={'amount': str(amount), 'balance_after': str(locked_wallet.balance)},
        ip_address=ip_address,
    )
    return locked_wallet, wtx


def refund_ticket_to_wallet(ticket: Ticket, actor, ip_address=None):
    """Credit paid booking amount back to passenger's MetroWallet on ticket cancellation."""
    success_pay = ticket.payments.filter(
        payment_type=Payment.PaymentType.TICKET_BOOKING,
        status=Payment.Status.SUCCESS,
    ).first()
    if not success_pay:
        return None
    if not ticket.passenger:
        success_pay.status = Payment.Status.REFUNDED
        success_pay.gateway_message = 'Counter / Guest ticket cancelled (simulated refund).'
        success_pay.save(update_fields=['status', 'gateway_message', 'updated_at'])
        log_audit(
            actor=actor,
            action='GUEST_OR_COUNTER_TICKET_REFUNDED',
            target_model='Payment',
            target_id=success_pay.payment_reference,
            details={'ticket_reference': ticket.ticket_reference, 'amount': str(success_pay.amount)},
            ip_address=ip_address,
        )
        return None
    wallet = get_or_create_wallet(ticket.passenger)
    locked_wallet = MetroWallet.objects.select_for_update().get(pk=wallet.pk)
    locked_wallet.balance = (locked_wallet.balance + success_pay.amount).quantize(
        Decimal('0.01'), rounding=ROUND_HALF_UP
    )
    locked_wallet.save(update_fields=['balance', 'updated_at'])
    success_pay.status = Payment.Status.REFUNDED
    success_pay.gateway_message = 'Refunded to MetroFlow Smart Wallet (DEMO) upon cancellation.'
    success_pay.save(update_fields=['status', 'gateway_message', 'updated_at'])

    wtx = WalletTransaction.objects.create(
        wallet=locked_wallet,
        reference=generate_wallet_tx_ref('RFD'),
        tx_type=WalletTransaction.TxType.REFUND,
        amount=success_pay.amount,
        balance_after=locked_wallet.balance,
        description=f'Cancellation refund for {ticket.ticket_reference}',
        ticket=ticket,
    )
    log_audit(
        actor=actor,
        action='TICKET_REFUNDED_TO_WALLET',
        target_model='MetroWallet',
        target_id=locked_wallet.card_number,
        details={'ticket_reference': ticket.ticket_reference, 'amount': str(success_pay.amount)},
        ip_address=ip_address,
    )
    return wtx


def pay_with_wallet(ticket: Ticket, passenger, ip_address=None):
    """Pay instantly using MetroFlow Smart Wallet with configured Smart Card discount."""
    expired = False
    payment = None
    raw_token = None
    wallet = get_or_create_wallet(passenger)

    with transaction.atomic():
        locked_ticket = Ticket.objects.select_for_update().select_related('fare_rule').get(pk=ticket.pk)
        locked_wallet = MetroWallet.objects.select_for_update().get(pk=wallet.pk)

        if locked_ticket.status != Ticket.Status.PENDING_PAYMENT:
            raise PaymentServiceError('Only pending tickets can be paid with MetroWallet.')

        now = timezone.now()
        if now > locked_ticket.valid_until:
            locked_ticket.status = Ticket.Status.EXPIRED
            locked_ticket.save(update_fields=['status', 'updated_at'])
            expired = True
        else:
            discount_pct = Decimal(locked_ticket.fare_rule.wallet_discount_percent) if locked_ticket.fare_rule else Decimal('0.00')
            wallet_discount = (locked_ticket.total_fare * discount_pct / Decimal('100')).quantize(
                Decimal('0.01'), rounding=ROUND_HALF_UP
            )
            payable = max(Decimal('1.00'), (locked_ticket.total_fare - wallet_discount).quantize(
                Decimal('0.01'), rounding=ROUND_HALF_UP
            ))
            if locked_wallet.balance < payable:
                raise PaymentServiceError(
                    f'Insufficient MetroWallet balance (₹{locked_wallet.balance}). Required: ₹{payable}. Top up your wallet first.'
                )

            locked_wallet.balance = (locked_wallet.balance - payable).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
            locked_wallet.save(update_fields=['balance', 'updated_at'])

            locked_ticket.discount_amount = (locked_ticket.discount_amount + wallet_discount).quantize(
                Decimal('0.01'), rounding=ROUND_HALF_UP
            )
            locked_ticket.total_fare = payable
            locked_ticket.status = Ticket.Status.BOOKED
            locked_ticket.booked_at = now
            locked_ticket.save(update_fields=['discount_amount', 'total_fare', 'status', 'booked_at', 'updated_at'])

            payment = Payment.objects.create(
                payment_reference=generate_payment_reference(),
                ticket=locked_ticket,
                passenger=passenger,
                amount=payable,
                payment_method=Payment.Method.METRO_WALLET,
                payment_type=Payment.PaymentType.TICKET_BOOKING,
                status=Payment.Status.SUCCESS,
                is_demo=True,
                gateway_message=f'Paid via MetroFlow Smart Wallet (saved ₹{wallet_discount} Smart Card discount).',
                confirmed_at=now,
            )
            WalletTransaction.objects.create(
                wallet=locked_wallet,
                reference=generate_wallet_tx_ref('PAY'),
                tx_type=WalletTransaction.TxType.DEBIT,
                amount=payable,
                balance_after=locked_wallet.balance,
                description=f'Ticket {locked_ticket.ticket_reference} ({discount_pct}% Smart Card discount applied)',
                ticket=locked_ticket,
            )
            _, raw_token = issue_qr_for_ticket(locked_ticket)
            log_audit(
                actor=passenger,
                action='METRO_WALLET_PAYMENT_SUCCESS',
                target_model='Ticket',
                target_id=locked_ticket.ticket_reference,
                station=locked_ticket.source_station,
                details={
                    'payment_reference': payment.payment_reference,
                    'amount': str(payable),
                    'wallet_discount': str(wallet_discount),
                },
                ip_address=ip_address,
            )

    if expired:
        raise PaymentServiceError('This ticket booking window has expired. Please create a new booking.')
    return payment, locked_ticket, raw_token


def create_demo_payment(ticket: Ticket, passenger, payment_method=Payment.Method.DEMO_UPI, ip_address=None):
    expired = False
    payment = None
    with transaction.atomic():
        locked_ticket = Ticket.objects.select_for_update().get(pk=ticket.pk)
        if locked_ticket.status != Ticket.Status.PENDING_PAYMENT:
            raise PaymentServiceError('Payment can only be initiated for tickets pending payment.')
        if timezone.now() > locked_ticket.valid_until:
            locked_ticket.status = Ticket.Status.EXPIRED
            locked_ticket.save(update_fields=['status', 'updated_at'])
            expired = True
        else:
            ref = generate_payment_reference()
            while Payment.objects.filter(payment_reference=ref).exists():
                ref = generate_payment_reference()

            payment = Payment.objects.create(
                payment_reference=ref,
                ticket=locked_ticket,
                passenger=passenger,
                amount=locked_ticket.total_fare,
                payment_method=payment_method,
                payment_type=Payment.PaymentType.TICKET_BOOKING,
                status=Payment.Status.INITIATED,
                is_demo=True,
                gateway_message='Simulated DEMO payment initiated.',
            )
            log_audit(
                actor=passenger,
                action='DEMO_PAYMENT_INITIATED',
                target_model='Payment',
                target_id=payment.payment_reference,
                details={'ticket_reference': locked_ticket.ticket_reference, 'amount': str(payment.amount)},
                ip_address=ip_address,
            )
    if expired:
        raise PaymentServiceError('This ticket booking window has expired. Please create a new booking.')
    return payment


def confirm_demo_payment(payment: Payment, outcome: str, actor, ip_address=None):
    expired = False
    raw_token = None
    with transaction.atomic():
        locked_payment = Payment.objects.select_for_update().select_related('ticket').get(pk=payment.pk)
        locked_ticket = Ticket.objects.select_for_update().get(pk=locked_payment.ticket_id)

        if locked_payment.status != Payment.Status.INITIATED:
            raise PaymentServiceError(f'Payment is already finalized as {locked_payment.status}.')
        if locked_ticket.status != Ticket.Status.PENDING_PAYMENT:
            raise PaymentServiceError('Ticket is no longer pending payment.')

        outcome = (outcome or '').upper().strip()
        if outcome not in (Payment.Status.SUCCESS, Payment.Status.FAILED, Payment.Status.CANCELLED):
            raise PaymentServiceError('Invalid simulated payment outcome.')

        now = timezone.now()
        if outcome == Payment.Status.SUCCESS and now > locked_ticket.valid_until:
            locked_payment.status = Payment.Status.FAILED
            locked_payment.confirmed_at = now
            locked_payment.gateway_message = 'Booking validity window expired before payment confirmation.'
            locked_payment.save(update_fields=['status', 'gateway_message', 'confirmed_at', 'updated_at'])
            locked_ticket.status = Ticket.Status.EXPIRED
            locked_ticket.save(update_fields=['status', 'updated_at'])
            expired = True
        else:
            locked_payment.confirmed_at = now
            locked_payment.status = outcome

            if outcome == Payment.Status.SUCCESS:
                locked_payment.gateway_message = 'DEMO payment succeeded. No real money was transferred.'
                locked_payment.save(update_fields=['status', 'gateway_message', 'confirmed_at', 'updated_at'])

                locked_ticket.status = Ticket.Status.BOOKED
                locked_ticket.booked_at = now
                locked_ticket.save(update_fields=['status', 'booked_at', 'updated_at'])
                _, raw_token = issue_qr_for_ticket(locked_ticket)

                log_audit(
                    actor=actor,
                    action='DEMO_PAYMENT_SUCCESS_TICKET_ISSUED',
                    target_model='Ticket',
                    target_id=locked_ticket.ticket_reference,
                    station=locked_ticket.source_station,
                    details={'payment_reference': locked_payment.payment_reference, 'amount': str(locked_payment.amount)},
                    ip_address=ip_address,
                )
            elif outcome == Payment.Status.FAILED:
                locked_payment.gateway_message = 'DEMO payment failed (simulated decline). Ticket not issued.'
                locked_payment.save(update_fields=['status', 'gateway_message', 'confirmed_at', 'updated_at'])
                log_audit(
                    actor=actor,
                    action='DEMO_PAYMENT_FAILED',
                    target_model='Payment',
                    target_id=locked_payment.payment_reference,
                    details={'ticket_reference': locked_ticket.ticket_reference},
                    ip_address=ip_address,
                )
            else:
                locked_payment.gateway_message = 'DEMO payment cancelled by user. Ticket not issued.'
                locked_payment.save(update_fields=['status', 'gateway_message', 'confirmed_at', 'updated_at'])
                log_audit(
                    actor=actor,
                    action='DEMO_PAYMENT_CANCELLED',
                    target_model='Payment',
                    target_id=locked_payment.payment_reference,
                    details={'ticket_reference': locked_ticket.ticket_reference},
                    ip_address=ip_address,
                )

    if expired:
        raise PaymentServiceError('This ticket validity window has expired. Please book a new ticket.')

    return locked_payment, locked_ticket, raw_token


@transaction.atomic
def issue_counter_ticket_and_pay(
    staff_user,
    source_station,
    destination_station,
    journey_date,
    passenger_count=1,
    trip_type='SINGLE',
    promo_code='',
    guest_name='',
    guest_phone='',
    payment_method=Payment.Method.COUNTER_CASH,
    ip_address=None,
):
    """Issue an instant paid QR ticket at a station counter for a walk-in passenger."""
    from tickets.services import book_ticket

    ticket, _ = book_ticket(
        passenger=None,
        source_station=source_station,
        destination_station=destination_station,
        journey_date=journey_date,
        passenger_count=passenger_count,
        trip_type=trip_type,
        promo_code=promo_code,
        ip_address=ip_address,
        guest_name=guest_name,
        guest_phone=guest_phone,
        booking_channel=Ticket.BookingChannel.STATION_COUNTER,
        issued_by=staff_user,
    )
    payment = create_demo_payment(
        ticket=ticket,
        passenger=None,
        payment_method=payment_method,
        ip_address=ip_address,
    )
    payment, ticket, raw_token = confirm_demo_payment(
        payment=payment,
        outcome=Payment.Status.SUCCESS,
        actor=staff_user,
        ip_address=ip_address,
    )
    return ticket, payment, raw_token
