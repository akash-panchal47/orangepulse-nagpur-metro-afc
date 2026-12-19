"""Ticket booking, cryptographic QR generation, and ticket lifecycle services."""

from datetime import datetime, time
import hashlib
import io
import secrets
from urllib.parse import parse_qs, urlparse
import qrcode
from PIL import Image, ImageDraw
from django.conf import settings
from django.core.files.base import ContentFile
from django.db import transaction
from django.utils import timezone
from fares.services import calculate_fare
from journeys.models import Journey
from reports.services import log_audit
from tickets.models import QRToken, Ticket


class TicketServiceError(ValueError):
    """Raised on invalid ticket booking or lifecycle operation."""


def grant_guest_ticket_access(request, ticket_reference: str):
    refs = list(request.session.get('guest_tickets', []))
    ref = ticket_reference.upper()
    if ref not in refs:
        refs.append(ref)
        request.session['guest_tickets'] = refs[-25:]
        request.session.modified = True


def can_access_ticket(request, ticket: Ticket) -> bool:
    from config.permissions import user_has_role

    user = getattr(request, 'user', None)
    if user and user.is_authenticated:
        if ticket.passenger_id == user.pk or user_has_role(user, 'ADMIN', 'AFC_OPERATOR'):
            return True
    guest_refs = request.session.get('guest_tickets', [])
    return ticket.ticket_reference in guest_refs


def generate_ticket_reference():
    date_part = timezone.localdate().strftime('%Y%m%d')
    rand_part = secrets.token_hex(3).upper()
    return f"MF-{date_part}-{rand_part}"


def hash_qr_token(raw_token: str) -> str:
    pepper = settings.QR_TOKEN_PEPPER or 'metroflow-afc-dev-pepper'
    salted = f"{pepper}:{raw_token.strip()}".encode('utf-8')
    return hashlib.sha256(salted).hexdigest()


def extract_token_from_qr_payload(payload: str) -> str:
    """Extract opaque token from either a MetroFlow validation URL or raw token string."""
    if not payload or not isinstance(payload, str):
        return ''
    text = payload.strip()
    if text.startswith('http://') or text.startswith('https://') or text.startswith('metroflow://'):
        parsed = urlparse(text)
        qs = parse_qs(parsed.query)
        if 't' in qs and qs['t']:
            return qs['t'][0].strip()
        if 'token' in qs and qs['token']:
            return qs['token'][0].strip()
    if text.startswith('MFQR:'):
        return text[5:].strip()
    return text


def build_qr_payload_url(raw_token: str) -> str:
    """QR contains only an opaque cryptographic token inside an app validation URL."""
    return f"metroflow://afc/validate?t={raw_token}"


def generate_qr_image_file(ticket_reference: str, qr_payload: str) -> ContentFile:
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=10,
        border=4,
    )
    qr.add_data(qr_payload)
    qr.make(fit=True)
    qr_img = qr.make_image(fill_color='#17202B', back_color='#FFFFFF').convert('RGB')

    # Frame the QR code in a crisp MetroFlow navy & orange pass card while keeping quiet zone intact
    qr_w, qr_h = qr_img.size
    pad_x, header_h, footer_h = 24, 46, 38
    card = Image.new('RGB', (qr_w + pad_x * 2, qr_h + header_h + footer_h), '#FFFFFF')
    draw = ImageDraw.Draw(card)
    draw.rectangle([(0, 0), (card.width, header_h - 4)], fill='#17202B')
    draw.rectangle([(0, header_h - 4), (card.width, header_h)], fill='#F28C28')
    draw.text((16, 14), 'ORANGEPULSE AFC  |  NAGPUR METRO QR', fill='#FFFFFF')
    card.paste(qr_img, (pad_x, header_h + 6))
    draw.rectangle([(0, card.height - footer_h), (card.width, card.height)], fill='#F5F6F8')
    draw.rectangle([(0, 0), (card.width - 1, card.height - 1)], outline='#CBD5E1', width=2)
    draw.text((16, card.height - footer_h + 12), f'ID: {ticket_reference}', fill='#17202B')

    buffer = io.BytesIO()
    card.save(buffer, format='PNG')
    buffer.seek(0)
    return ContentFile(buffer.read(), name=f"{ticket_reference}.png")


@transaction.atomic
def book_ticket(
    passenger,
    source_station,
    destination_station,
    journey_date,
    passenger_count=1,
    trip_type='SINGLE',
    promo_code='',
    ip_address=None,
    guest_name='',
    guest_phone='',
    booking_channel=None,
    issued_by=None,
):
    today = timezone.localdate()
    if journey_date < today:
        raise TicketServiceError('Journey date cannot be in the past.')

    fare_data = calculate_fare(
        source_station,
        destination_station,
        passenger_count,
        trip_type=trip_type,
        promo_code=promo_code,
    )
    tz = timezone.get_current_timezone()
    now = timezone.now()

    if journey_date == today:
        valid_from = now
    else:
        valid_from = timezone.make_aware(datetime.combine(journey_date, time.min), tz)
    valid_until = timezone.make_aware(datetime.combine(journey_date, time(23, 59, 59)), tz)

    reference = generate_ticket_reference()
    while Ticket.objects.filter(ticket_reference=reference).exists():
        reference = generate_ticket_reference()

    channel = booking_channel or (
        Ticket.BookingChannel.ONLINE_USER if passenger else Ticket.BookingChannel.ONLINE_GUEST
    )

    route_res = fare_data['route_result']
    is_return = fare_data['trip_type'] == Ticket.TripType.RETURN
    ticket = Ticket.objects.create(
        ticket_reference=reference,
        passenger=passenger,
        guest_name=(guest_name or '').strip(),
        guest_phone=(guest_phone or '').strip(),
        booking_channel=channel,
        issued_by=issued_by,
        source_station=source_station,
        destination_station=destination_station,
        route=route_res.primary_route,
        route_summary=fare_data['route_summary'],
        station_hops=fare_data['station_hops'],
        distance_km=fare_data['distance_km'],
        journey_date=journey_date,
        trip_type=fare_data['trip_type'],
        total_legs=2 if is_return else 1,
        completed_legs=0,
        passenger_count=passenger_count,
        unit_fare=fare_data['unit_fare'],
        discount_amount=fare_data['discount_amount'],
        promo_code=fare_data['promo_code'],
        total_fare=fare_data['total_fare'],
        fare_rule=fare_data['fare_rule'],
        status=Ticket.Status.PENDING_PAYMENT,
        valid_from=valid_from,
        valid_until=valid_until,
    )
    Journey.objects.create(
        ticket=ticket,
        booked_source=source_station,
        booked_destination=destination_station,
        status=Journey.Status.NOT_STARTED,
    )
    log_audit(
        actor=issued_by or passenger,
        action='TICKET_CREATED',
        target_model='Ticket',
        target_id=ticket.ticket_reference,
        station=source_station,
        details={
            'source': source_station.station_code,
            'destination': destination_station.station_code,
            'trip_type': ticket.trip_type,
            'booking_channel': channel,
            'passenger_count': passenger_count,
            'total_fare': str(ticket.total_fare),
        },
        ip_address=ip_address,
    )
    return ticket, fare_data


@transaction.atomic
def issue_qr_for_ticket(ticket: Ticket):
    """Generate unique cryptographic token, store ONLY its hash, and create QR image."""
    if hasattr(ticket, 'qr_token'):
        ticket.qr_token.delete()

    raw_token = secrets.token_urlsafe(32)
    token_hash = hash_qr_token(raw_token)
    while QRToken.objects.filter(token_hash=token_hash).exists():
        raw_token = secrets.token_urlsafe(32)
        token_hash = hash_qr_token(raw_token)

    qr_obj = QRToken.objects.create(
        ticket=ticket,
        token_hash=token_hash,
        token_prefix=token_hash[:10],
        is_active=True,
        expires_at=ticket.valid_until,
    )
    payload = build_qr_payload_url(raw_token)
    img_file = generate_qr_image_file(ticket.ticket_reference, payload)
    ticket.qr_image.save(img_file.name, img_file, save=True)
    return qr_obj, raw_token


@transaction.atomic
def sync_ticket_expiration(ticket: Ticket) -> Ticket:
    if ticket.status == Ticket.Status.BOOKED and timezone.now() > ticket.valid_until:
        ticket.status = Ticket.Status.EXPIRED
        ticket.save(update_fields=['status', 'updated_at'])
        QRToken.objects.filter(ticket=ticket, is_active=True).update(is_active=False)
    return ticket


@transaction.atomic
def cancel_ticket(ticket: Ticket, actor, ip_address=None):
    from payments.services import refund_ticket_to_wallet

    locked_ticket = Ticket.objects.select_for_update().get(pk=ticket.pk)
    if locked_ticket.status not in (Ticket.Status.PENDING_PAYMENT, Ticket.Status.BOOKED):
        raise TicketServiceError(f'Cannot cancel ticket in status {locked_ticket.get_status_display()}.')
    refund_tx = None
    if locked_ticket.status == Ticket.Status.BOOKED:
        refund_tx = refund_ticket_to_wallet(locked_ticket, actor, ip_address=ip_address)
    locked_ticket.status = Ticket.Status.CANCELLED
    locked_ticket.save(update_fields=['status', 'updated_at'])
    QRToken.objects.filter(ticket=locked_ticket, is_active=True).update(is_active=False)
    log_audit(
        actor=actor,
        action='TICKET_CANCELLED',
        target_model='Ticket',
        target_id=locked_ticket.ticket_reference,
        station=locked_ticket.source_station,
        details={'refund_reference': refund_tx.reference if refund_tx else ''},
        ip_address=ip_address,
    )
    return locked_ticket
