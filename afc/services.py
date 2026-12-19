"""AFC gate validation, simulator command, and exception resolution services."""

from datetime import timedelta
from decimal import Decimal
import secrets
import uuid
from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.utils import timezone
from afc.models import Gate, GateCommand, GateTransaction
from fares.services import FareCalculationError, calculate_fare
from journeys.models import Journey
from payments.models import Payment
from payments.services import generate_payment_reference
from reports.services import log_audit
from tickets.models import QRToken, Ticket
from tickets.services import extract_token_from_qr_payload, hash_qr_token


class RateLimitExceeded(Exception):
    """Raised when QR validation rate limit is exceeded."""


class GateCommandError(ValueError):
    """Raised when a gate command is invalid, duplicate, expired, or blocked."""


def generate_transaction_ref(prefix='TXN'):
    return f"{prefix}-{timezone.localdate():%Y%m%d}-{secrets.token_hex(4).upper()}"


def check_qr_rate_limit(key_suffix: str):
    limit = getattr(settings, 'QR_RATE_LIMIT_PER_MINUTE', 30)
    cache_key = f"qr_ratelimit:{key_suffix}"
    count = cache.get(cache_key, 0)
    if count >= limit:
        raise RateLimitExceeded('Too many QR validation attempts. Please wait a minute and try again.')
    if count == 0:
        cache.set(cache_key, 1, timeout=60)
    else:
        cache.incr(cache_key)


def expire_stale_commands(gate: Gate):
    now = timezone.now()
    GateCommand.objects.filter(
        gate=gate,
        status=GateCommand.Status.PENDING,
        expires_at__lt=now,
    ).update(status=GateCommand.Status.EXPIRED)


@transaction.atomic
def issue_gate_command(gate: Gate, command_type: str, issued_by, ticket=None, idempotency_key=None, notes='', ip_address=None):
    locked_gate = Gate.objects.select_for_update().select_related('station').get(pk=gate.pk)
    expire_stale_commands(locked_gate)

    if idempotency_key:
        existing = GateCommand.objects.filter(idempotency_key=idempotency_key).first()
        if existing:
            return existing, False
    else:
        idempotency_key = uuid.uuid4().hex

    now = timezone.now()
    expiry_secs = getattr(settings, 'GATE_COMMAND_EXPIRY_SECONDS', 30)
    expires_at = now + timedelta(seconds=expiry_secs)

    if command_type not in dict(GateCommand.CommandType.choices):
        raise GateCommandError('Unsupported gate command type.')

    # Guard locked / out-of-service gates against OPEN commands
    if command_type == GateCommand.CommandType.OPEN and locked_gate.status in (Gate.Status.LOCKED, Gate.Status.OUT_OF_SERVICE):
        cmd = GateCommand.objects.create(
            idempotency_key=idempotency_key,
            gate=locked_gate,
            command_type=command_type,
            issued_by=issued_by,
            ticket=ticket,
            status=GateCommand.Status.REJECTED,
            expires_at=expires_at,
            notes=f'Blocked because gate is {locked_gate.status}.',
        )
        raise GateCommandError(f'Gate {locked_gate.gate_code} is {locked_gate.get_status_display()} and cannot open.')

    # Apply simulated state transition
    if command_type == GateCommand.CommandType.OPEN:
        locked_gate.status = Gate.Status.OPEN
    elif command_type in (GateCommand.CommandType.CLOSE, GateCommand.CommandType.PASSAGE_SENSOR):
        if locked_gate.status not in (Gate.Status.LOCKED, Gate.Status.OUT_OF_SERVICE):
            locked_gate.status = Gate.Status.CLOSED
    elif command_type == GateCommand.CommandType.LOCK:
        locked_gate.status = Gate.Status.LOCKED
    elif command_type == GateCommand.CommandType.UNLOCK:
        if locked_gate.status == Gate.Status.LOCKED:
            locked_gate.status = Gate.Status.CLOSED
    elif command_type == GateCommand.CommandType.MAINTENANCE_ON:
        locked_gate.status = Gate.Status.OUT_OF_SERVICE
    elif command_type == GateCommand.CommandType.MAINTENANCE_OFF:
        if locked_gate.status == Gate.Status.OUT_OF_SERVICE:
            locked_gate.status = Gate.Status.CLOSED

    locked_gate.save(update_fields=['status', 'updated_at'])

    cmd = GateCommand.objects.create(
        idempotency_key=idempotency_key,
        gate=locked_gate,
        command_type=command_type,
        issued_by=issued_by,
        ticket=ticket,
        status=GateCommand.Status.ACKNOWLEDGED,
        expires_at=expires_at,
        executed_at=now,
        notes=notes,
    )
    log_audit(
        actor=issued_by,
        action=f'GATE_CMD_{command_type}',
        target_model='Gate',
        target_id=locked_gate.gate_code,
        station=locked_gate.station,
        details={'command_id': str(cmd.command_id), 'new_status': locked_gate.status, 'notes': notes},
        ip_address=ip_address,
    )
    return cmd, True


def _resolve_ticket_for_scan(qr_payload: str = None, ticket_reference: str = None):
    """Locate ticket via hashed QR token (primary) or manual ticket reference (operator demo lookup)."""
    if qr_payload and qr_payload.strip():
        raw_token = extract_token_from_qr_payload(qr_payload)
        if not raw_token:
            return None, 'Invalid or empty QR code payload.'
        token_hash = hash_qr_token(raw_token)
        qr_obj = (
            QRToken.objects.select_for_update()
            .select_related('ticket')
            .filter(token_hash=token_hash)
            .first()
        )
        if not qr_obj:
            return None, 'Unrecognized QR ticket token.'
        ticket = Ticket.objects.select_for_update().select_related(
            'source_station', 'destination_station', 'passenger'
        ).get(pk=qr_obj.ticket_id)
        return ticket, None

    if ticket_reference and ticket_reference.strip():
        ref = ticket_reference.strip().upper()
        ticket = (
            Ticket.objects.select_for_update()
            .select_related('source_station', 'destination_station', 'passenger')
            .filter(ticket_reference=ref)
            .first()
        )
        if not ticket:
            return None, f'No ticket found with reference {ref}.'
        return ticket, None

    return None, 'Please scan a QR code or enter a ticket reference.'


def _record_failed_scan(gate: Gate, station, operator, ticket, tx_type, reason: str, ip_address=None):
    now = timezone.now()
    GateTransaction.objects.create(
        transaction_ref=generate_transaction_ref('FAIL'),
        gate=gate,
        station=station,
        ticket=ticket,
        operator=operator,
        transaction_type=tx_type,
        result=GateTransaction.Result.FAILED,
        failure_reason=reason[:255],
        ip_address=ip_address,
    )
    gate.last_scanned_ticket = ticket
    gate.last_validation_result = Gate.ValidationResult.DENIED
    gate.last_validation_message = reason[:255]
    gate.last_transaction_at = now
    if gate.status == Gate.Status.OPEN:
        gate.status = Gate.Status.CLOSED
    gate.save(
        update_fields=[
            'last_scanned_ticket',
            'last_validation_result',
            'last_validation_message',
            'last_transaction_at',
            'status',
            'updated_at',
        ]
    )
    log_audit(
        actor=operator,
        action=f'AFC_{tx_type}_DENIED',
        target_model='Ticket',
        target_id=ticket.ticket_reference if ticket else 'UNKNOWN',
        station=station,
        details={'gate': gate.gate_code, 'reason': reason},
        ip_address=ip_address,
    )


@transaction.atomic
def validate_entry_scan(operator, station, gate: Gate, qr_payload=None, ticket_reference=None, ip_address=None):
    check_qr_rate_limit(f"op:{operator.pk}:entry")

    locked_gate = Gate.objects.select_for_update().select_related('station').get(pk=gate.pk)
    if locked_gate.station_id != station.pk or locked_gate.gate_type != Gate.GateType.ENTRY:
        return {'granted': False, 'code': 'INVALID_GATE', 'message': 'Selected gate is not an entry gate for this station.', 'gate': locked_gate}

    if locked_gate.status in (Gate.Status.LOCKED, Gate.Status.OUT_OF_SERVICE):
        return {'granted': False, 'code': 'GATE_UNAVAILABLE', 'message': f'Gate {locked_gate.gate_code} is {locked_gate.get_status_display()}.', 'gate': locked_gate}

    ticket, err = _resolve_ticket_for_scan(qr_payload, ticket_reference)
    if err or not ticket:
        reason = err or 'Invalid QR code.'
        _record_failed_scan(locked_gate, station, operator, None, GateTransaction.TransactionType.ENTRY, reason, ip_address)
        return {'granted': False, 'code': 'INVALID_QR', 'message': reason, 'gate': locked_gate}

    now = timezone.now()
    qr_obj = getattr(ticket, 'qr_token', None)

    # Check payment status
    has_paid = ticket.payments.filter(
        payment_type=Payment.PaymentType.TICKET_BOOKING,
        status=Payment.Status.SUCCESS,
    ).exists()
    if ticket.status == Ticket.Status.PENDING_PAYMENT or not has_paid:
        reason = 'Ticket payment is incomplete.'
        _record_failed_scan(locked_gate, station, operator, ticket, GateTransaction.TransactionType.ENTRY, reason, ip_address)
        return {'granted': False, 'code': 'UNPAID_TICKET', 'message': reason, 'ticket': ticket, 'gate': locked_gate}

    if ticket.status == Ticket.Status.CANCELLED:
        reason = 'Ticket has been cancelled.'
        _record_failed_scan(locked_gate, station, operator, ticket, GateTransaction.TransactionType.ENTRY, reason, ip_address)
        return {'granted': False, 'code': 'CANCELLED', 'message': reason, 'ticket': ticket, 'gate': locked_gate}

    if ticket.status == Ticket.Status.EXPIRED or now > ticket.valid_until:
        if ticket.status == Ticket.Status.BOOKED:
            ticket.status = Ticket.Status.EXPIRED
            ticket.save(update_fields=['status', 'updated_at'])
            QRToken.objects.filter(ticket=ticket).update(is_active=False)
        reason = 'Ticket has expired.'
        _record_failed_scan(locked_gate, station, operator, ticket, GateTransaction.TransactionType.ENTRY, reason, ip_address)
        return {'granted': False, 'code': 'EXPIRED', 'message': reason, 'ticket': ticket, 'gate': locked_gate}

    if now < ticket.valid_from:
        reason = f"Ticket is valid only on {ticket.journey_date:%d %b %Y}."
        _record_failed_scan(locked_gate, station, operator, ticket, GateTransaction.TransactionType.ENTRY, reason, ip_address)
        return {'granted': False, 'code': 'NOT_YET_VALID', 'message': reason, 'ticket': ticket, 'gate': locked_gate}

    if not qr_obj or not qr_obj.is_active:
        reason = 'QR token is inactive or already consumed.'
        _record_failed_scan(locked_gate, station, operator, ticket, GateTransaction.TransactionType.ENTRY, reason, ip_address)
        return {'granted': False, 'code': 'INACTIVE_QR', 'message': reason, 'ticket': ticket, 'gate': locked_gate}

    if ticket.status == Ticket.Status.IN_PROGRESS:
        reason = 'Duplicate entry scan rejected: ticket is already IN_PROGRESS.'
        _record_failed_scan(locked_gate, station, operator, ticket, GateTransaction.TransactionType.ENTRY, reason, ip_address)
        return {'granted': False, 'code': 'DUPLICATE_ENTRY', 'message': reason, 'ticket': ticket, 'gate': locked_gate}

    if ticket.status == Ticket.Status.COMPLETED:
        reason = 'Ticket has already completed its journey.'
        _record_failed_scan(locked_gate, station, operator, ticket, GateTransaction.TransactionType.ENTRY, reason, ip_address)
        return {'granted': False, 'code': 'ALREADY_USED', 'message': reason, 'ticket': ticket, 'gate': locked_gate}

    is_return_leg = (
        ticket.trip_type == Ticket.TripType.RETURN
        and ticket.status == Ticket.Status.READY_FOR_RETURN
        and ticket.completed_legs == 1
    )
    if ticket.status != Ticket.Status.BOOKED and not is_return_leg:
        reason = f'Ticket status {ticket.status} is not valid for entry.'
        _record_failed_scan(locked_gate, station, operator, ticket, GateTransaction.TransactionType.ENTRY, reason, ip_address)
        return {'granted': False, 'code': 'INVALID_STATUS', 'message': reason, 'ticket': ticket, 'gate': locked_gate}

    expected_entry_station = ticket.destination_station if is_return_leg else ticket.source_station
    if expected_entry_station.pk != station.pk:
        leg_label = 'Return leg (Aana)' if is_return_leg else 'Ticket'
        reason = f"Entry station mismatch. {leg_label} must enter at {expected_entry_station.station_name}, not {station.station_name}."
        _record_failed_scan(locked_gate, station, operator, ticket, GateTransaction.TransactionType.ENTRY, reason, ip_address)
        return {'granted': False, 'code': 'STATION_MISMATCH', 'message': reason, 'ticket': ticket, 'gate': locked_gate}

    journey = Journey.objects.select_for_update().get(ticket=ticket)
    expected_j_status = Journey.Status.READY_FOR_RETURN if is_return_leg else Journey.Status.NOT_STARTED
    if journey.status != expected_j_status:
        reason = f'Journey status ({journey.status}) is not eligible for entry.'
        _record_failed_scan(locked_gate, station, operator, ticket, GateTransaction.TransactionType.ENTRY, reason, ip_address)
        return {'granted': False, 'code': 'INVALID_JOURNEY', 'message': reason, 'ticket': ticket, 'gate': locked_gate}

    # Valid entry: update Ticket, Journey, Gate, GateTransaction, and issue OPEN command
    ticket.status = Ticket.Status.IN_PROGRESS
    ticket.save(update_fields=['status', 'updated_at'])

    if is_return_leg:
        journey.return_entry_station = station
        journey.return_entry_timestamp = now
        journey.status = Journey.Status.IN_PROGRESS
        journey.save(update_fields=['return_entry_station', 'return_entry_timestamp', 'status', 'updated_at'])
    else:
        journey.actual_entry_station = station
        journey.entry_timestamp = now
        journey.status = Journey.Status.IN_PROGRESS
        journey.save(update_fields=['actual_entry_station', 'entry_timestamp', 'status', 'updated_at'])

    txn = GateTransaction.objects.create(
        transaction_ref=generate_transaction_ref('ENT'),
        gate=locked_gate,
        station=station,
        ticket=ticket,
        operator=operator,
        transaction_type=GateTransaction.TransactionType.ENTRY,
        result=GateTransaction.Result.SUCCESS,
        ip_address=ip_address,
    )

    locked_gate.entry_counter += 1
    locked_gate.last_scanned_ticket = ticket
    locked_gate.last_validation_result = Gate.ValidationResult.GRANTED
    locked_gate.last_validation_message = f'Entry granted for {ticket.ticket_reference}'
    locked_gate.last_transaction_at = now
    locked_gate.save(
        update_fields=[
            'entry_counter',
            'last_scanned_ticket',
            'last_validation_result',
            'last_validation_message',
            'last_transaction_at',
            'updated_at',
        ]
    )

    cmd, _ = issue_gate_command(
        locked_gate,
        GateCommand.CommandType.OPEN,
        issued_by=operator,
        ticket=ticket,
        notes=f'Entry granted ({txn.transaction_ref})',
        ip_address=ip_address,
    )

    return {
        'granted': True,
        'code': 'ENTRY_GRANTED',
        'message': (
            f"Return leg (Aana) entry granted at {station.station_name}. Gate {locked_gate.gate_code} OPEN."
            if is_return_leg
            else f'Entry granted at {station.station_name}. Gate {locked_gate.gate_code} OPEN.'
        ),
        'ticket': ticket,
        'journey': journey,
        'transaction': txn,
        'command': cmd,
        'gate': locked_gate,
    }


@transaction.atomic
def validate_exit_scan(operator, station, gate: Gate, qr_payload=None, ticket_reference=None, ip_address=None):
    check_qr_rate_limit(f"op:{operator.pk}:exit")

    locked_gate = Gate.objects.select_for_update().select_related('station').get(pk=gate.pk)
    if locked_gate.station_id != station.pk or locked_gate.gate_type != Gate.GateType.EXIT:
        return {'granted': False, 'code': 'INVALID_GATE', 'message': 'Selected gate is not an exit gate for this station.', 'gate': locked_gate}

    if locked_gate.status in (Gate.Status.LOCKED, Gate.Status.OUT_OF_SERVICE):
        return {'granted': False, 'code': 'GATE_UNAVAILABLE', 'message': f'Gate {locked_gate.gate_code} is {locked_gate.get_status_display()}.', 'gate': locked_gate}

    ticket, err = _resolve_ticket_for_scan(qr_payload, ticket_reference)
    if err or not ticket:
        reason = err or 'Invalid QR code.'
        _record_failed_scan(locked_gate, station, operator, None, GateTransaction.TransactionType.EXIT, reason, ip_address)
        return {'granted': False, 'code': 'INVALID_QR', 'message': reason, 'gate': locked_gate}

    now = timezone.now()
    qr_obj = getattr(ticket, 'qr_token', None)

    if ticket.status == Ticket.Status.COMPLETED:
        reason = 'Duplicate exit scan rejected: journey is already COMPLETED.'
        _record_failed_scan(locked_gate, station, operator, ticket, GateTransaction.TransactionType.EXIT, reason, ip_address)
        return {'granted': False, 'code': 'DUPLICATE_EXIT', 'message': reason, 'ticket': ticket, 'gate': locked_gate}

    if ticket.status == Ticket.Status.BOOKED:
        reason = 'Exit rejected: ticket has not recorded an entry scan yet.'
        _record_failed_scan(locked_gate, station, operator, ticket, GateTransaction.TransactionType.EXIT, reason, ip_address)
        return {'granted': False, 'code': 'NO_ENTRY_SCAN', 'message': reason, 'ticket': ticket, 'gate': locked_gate}

    if ticket.status != Ticket.Status.IN_PROGRESS:
        reason = f'Exit rejected: ticket status is {ticket.get_status_display()}.'
        _record_failed_scan(locked_gate, station, operator, ticket, GateTransaction.TransactionType.EXIT, reason, ip_address)
        return {'granted': False, 'code': 'INVALID_STATUS', 'message': reason, 'ticket': ticket, 'gate': locked_gate}

    if not qr_obj or not qr_obj.is_active:
        reason = 'QR token is inactive or already consumed.'
        _record_failed_scan(locked_gate, station, operator, ticket, GateTransaction.TransactionType.EXIT, reason, ip_address)
        return {'granted': False, 'code': 'INACTIVE_QR', 'message': reason, 'ticket': ticket, 'gate': locked_gate}

    journey = Journey.objects.select_for_update().get(ticket=ticket)
    is_return_leg = (ticket.trip_type == Ticket.TripType.RETURN and ticket.completed_legs == 1)
    entry_station_obj = journey.return_entry_station if is_return_leg else journey.actual_entry_station
    entry_ts = journey.return_entry_timestamp if is_return_leg else journey.entry_timestamp
    expected_dest = ticket.source_station if is_return_leg else ticket.destination_station

    if not entry_station_obj or not entry_ts:
        reason = 'Actual entry record is missing for this journey.'
        _record_failed_scan(locked_gate, station, operator, ticket, GateTransaction.TransactionType.EXIT, reason, ip_address)
        return {'granted': False, 'code': 'NO_ENTRY_RECORD', 'message': reason, 'ticket': ticket, 'gate': locked_gate}

    # Check destination match
    if station.pk != expected_dest.pk:
        excess_due = Decimal('0.00')
        paid_leg_fare = (ticket.unit_fare * Decimal(ticket.passenger_count)).quantize(Decimal('0.01'))
        actual_fare = paid_leg_fare
        if station.pk != entry_station_obj.pk:
            try:
                calc = calculate_fare(entry_station_obj, station, ticket.passenger_count)
                actual_fare = calc['total_fare']
                if actual_fare > paid_leg_fare:
                    excess_due = (actual_fare - paid_leg_fare).quantize(Decimal('0.01'))
            except FareCalculationError:
                excess_due = Decimal('0.00')

        journey.status = Journey.Status.MISMATCH_HOLD
        if is_return_leg:
            journey.return_exit_station = station
        else:
            journey.actual_exit_station = station
        journey.excess_fare_due = excess_due
        journey.save()

        reason = (
            f"Destination mismatch: booked for {expected_dest.station_name}, "
            f"scanned at {station.station_name}. Operator resolution required."
        )
        _record_failed_scan(locked_gate, station, operator, ticket, GateTransaction.TransactionType.EXIT, reason, ip_address)
        return {
            'granted': False,
            'requires_resolution': True,
            'code': 'DESTINATION_MISMATCH',
            'message': reason,
            'ticket': ticket,
            'journey': journey,
            'excess_fare_due': excess_due,
            'actual_fare': actual_fare,
            'gate': locked_gate,
        }

    # Check Paid-Area Overstay Limit
    duration_seconds = max(0, int((now - entry_ts).total_seconds()))
    duration_minutes = duration_seconds // 60
    max_mins = ticket.fare_rule.max_journey_minutes if ticket.fare_rule else 180
    if duration_minutes > max_mins:
        overstay_mins = duration_minutes - max_mins
        extra_hours = (overstay_mins + 59) // 60
        penalty_rate = Decimal(ticket.fare_rule.overstay_penalty_per_hour) if ticket.fare_rule else Decimal('10.00')
        excess_due = (Decimal(extra_hours) * penalty_rate * Decimal(ticket.passenger_count)).quantize(Decimal('0.01'))
        journey.status = Journey.Status.OVERSTAY_HOLD
        journey.overstay_minutes = overstay_mins
        journey.excess_fare_due = excess_due
        journey.save(update_fields=['status', 'overstay_minutes', 'excess_fare_due', 'updated_at'])

        reason = (
            f"Overstay limit exceeded ({duration_minutes}m > {max_mins}m allowed). "
            f"Overstay penalty ₹{excess_due} due. Operator resolution required."
        )
        _record_failed_scan(locked_gate, station, operator, ticket, GateTransaction.TransactionType.EXIT, reason, ip_address)
        return {
            'granted': False,
            'requires_resolution': True,
            'code': 'OVERSTAY_HOLD',
            'message': reason,
            'ticket': ticket,
            'journey': journey,
            'excess_fare_due': excess_due,
            'gate': locked_gate,
        }

    # Valid exit: either complete Outbound leg (RETURN -> READY_FOR_RETURN) or finish entire ticket (COMPLETED)
    if ticket.trip_type == Ticket.TripType.RETURN and not is_return_leg:
        journey.actual_exit_station = station
        journey.exit_timestamp = now
        journey.duration_seconds = duration_seconds
        journey.status = Journey.Status.READY_FOR_RETURN
        journey.save(update_fields=['actual_exit_station', 'exit_timestamp', 'duration_seconds', 'status', 'updated_at'])

        ticket.completed_legs = 1
        ticket.status = Ticket.Status.READY_FOR_RETURN
        ticket.save(update_fields=['completed_legs', 'status', 'updated_at'])
        exit_msg = (
            f"Outbound (Jana) exit granted at {station.station_name} ({journey.duration_display}). "
            f"QR pass is now READY FOR RETURN ({station.station_code} → {ticket.source_station.station_code})."
        )
    else:
        if is_return_leg:
            journey.return_exit_station = station
            journey.return_exit_timestamp = now
            journey.return_duration_seconds = duration_seconds
            journey.status = Journey.Status.COMPLETED
            journey.save(update_fields=['return_exit_station', 'return_exit_timestamp', 'return_duration_seconds', 'status', 'updated_at'])
        else:
            journey.actual_exit_station = station
            journey.exit_timestamp = now
            journey.duration_seconds = duration_seconds
            journey.status = Journey.Status.COMPLETED
            journey.save(update_fields=['actual_exit_station', 'exit_timestamp', 'duration_seconds', 'status', 'updated_at'])

        ticket.completed_legs = ticket.total_legs
        ticket.status = Ticket.Status.COMPLETED
        ticket.save(update_fields=['completed_legs', 'status', 'updated_at'])

        qr_obj.is_active = False
        qr_obj.used_at = now
        qr_obj.save(update_fields=['is_active', 'used_at', 'updated_at'])
        exit_msg = f'Exit granted at {station.station_name}. Journey COMPLETED ({journey.duration_display}).'

    txn = GateTransaction.objects.create(
        transaction_ref=generate_transaction_ref('EXT'),
        gate=locked_gate,
        station=station,
        ticket=ticket,
        operator=operator,
        transaction_type=GateTransaction.TransactionType.EXIT,
        result=GateTransaction.Result.SUCCESS,
        ip_address=ip_address,
    )

    locked_gate.exit_counter += 1
    locked_gate.last_scanned_ticket = ticket
    locked_gate.last_validation_result = Gate.ValidationResult.GRANTED
    locked_gate.last_validation_message = f'Exit granted for {ticket.ticket_reference}'
    locked_gate.last_transaction_at = now
    locked_gate.save(
        update_fields=[
            'exit_counter',
            'last_scanned_ticket',
            'last_validation_result',
            'last_validation_message',
            'last_transaction_at',
            'updated_at',
        ]
    )

    cmd, _ = issue_gate_command(
        locked_gate,
        GateCommand.CommandType.OPEN,
        issued_by=operator,
        ticket=ticket,
        notes=f'Exit granted ({txn.transaction_ref})',
        ip_address=ip_address,
    )

    return {
        'granted': True,
        'code': 'EXIT_GRANTED',
        'message': exit_msg,
        'ticket': ticket,
        'journey': journey,
        'transaction': txn,
        'command': cmd,
        'gate': locked_gate,
    }


@transaction.atomic
def resolve_journey_exception(operator, station, ticket: Ticket, gate: Gate = None, collect_excess_fare=True, notes='', ip_address=None):
    locked_ticket = Ticket.objects.select_for_update().get(pk=ticket.pk)
    locked_journey = Journey.objects.select_for_update().get(ticket=locked_ticket)

    if locked_ticket.status not in (Ticket.Status.IN_PROGRESS,) and locked_journey.status not in (
        Journey.Status.MISMATCH_HOLD,
        Journey.Status.OVERSTAY_HOLD,
        Journey.Status.IN_PROGRESS,
        Journey.Status.ABANDONED,
    ):
        raise GateCommandError('This ticket/journey does not have an open exception to resolve.')

    now = timezone.now()
    excess_paid = Decimal('0.00')
    if collect_excess_fare and locked_journey.excess_fare_due > 0:
        excess_paid = locked_journey.excess_fare_due
        Payment.objects.create(
            payment_reference=generate_payment_reference(),
            ticket=locked_ticket,
            passenger=locked_ticket.passenger,
            amount=excess_paid,
            payment_method=Payment.Method.DEMO_EXCESS_FARE,
            payment_type=Payment.PaymentType.EXCESS_FARE,
            status=Payment.Status.SUCCESS,
            is_demo=True,
            gateway_message='Simulated DEMO excess fare collected by AFC operator.',
            confirmed_at=now,
        )

    duration_seconds = 0
    if locked_journey.entry_timestamp:
        duration_seconds = max(0, int((now - locked_journey.entry_timestamp).total_seconds()))

    locked_journey.actual_exit_station = station
    locked_journey.exit_timestamp = now
    locked_journey.duration_seconds = duration_seconds
    locked_journey.status = Journey.Status.RESOLVED_BY_OPERATOR
    locked_journey.excess_fare_paid = excess_paid
    locked_journey.resolved_by = operator
    locked_journey.resolution_notes = notes or 'Resolved via authorized AFC operator exception workflow.'
    locked_journey.save()

    locked_ticket.completed_legs = locked_ticket.total_legs
    locked_ticket.status = Ticket.Status.COMPLETED
    locked_ticket.save(update_fields=['completed_legs', 'status', 'updated_at'])
    QRToken.objects.filter(ticket=locked_ticket).update(is_active=False, used_at=now)

    cmd = None
    if gate is not None:
        locked_gate = Gate.objects.select_for_update().get(pk=gate.pk)
        GateTransaction.objects.create(
            transaction_ref=generate_transaction_ref('EXC'),
            gate=locked_gate,
            station=station,
            ticket=locked_ticket,
            operator=operator,
            transaction_type=GateTransaction.TransactionType.EXCEPTION_RESOLUTION,
            result=GateTransaction.Result.SUCCESS,
            ip_address=ip_address,
        )
        locked_gate.exit_counter += 1
        locked_gate.last_scanned_ticket = locked_ticket
        locked_gate.last_validation_result = Gate.ValidationResult.GRANTED
        locked_gate.last_validation_message = f'Exception resolved for {locked_ticket.ticket_reference}'
        locked_gate.last_transaction_at = now
        locked_gate.save()

        if locked_gate.status not in (Gate.Status.LOCKED, Gate.Status.OUT_OF_SERVICE):
            cmd, _ = issue_gate_command(
                locked_gate,
                GateCommand.CommandType.OPEN,
                issued_by=operator,
                ticket=locked_ticket,
                notes='Operator exception exit release',
                ip_address=ip_address,
            )

    log_audit(
        actor=operator,
        action='AFC_EXCEPTION_RESOLVED',
        target_model='Journey',
        target_id=locked_ticket.ticket_reference,
        station=station,
        details={
            'excess_fare_paid': str(excess_paid),
            'notes': locked_journey.resolution_notes,
        },
        ip_address=ip_address,
    )
    return locked_ticket, locked_journey, cmd
