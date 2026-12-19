"""Web views for passenger & guest ticket booking, QR ticket viewing, and ticket lookup."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import FileResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from config.permissions import user_has_role
from fares.services import FareCalculationError
from reports.services import get_client_ip
from routes.services import get_stations_with_lines_data, get_ticket_platform_info
from stations.models import Station
from tickets.forms import TicketBookingForm
from tickets.models import Ticket
from tickets.services import (
    TicketServiceError,
    book_ticket,
    can_access_ticket,
    cancel_ticket,
    grant_guest_ticket_access,
    sync_ticket_expiration,
)


def book_ticket_view(request):
    """Book a metro ticket — works for both signed-in passengers AND guest commuters (no login required)."""
    initial = {}
    if request.GET.get('source'):
        initial['source_station'] = request.GET.get('source')
    if request.GET.get('destination'):
        initial['destination_station'] = request.GET.get('destination')
    if request.GET.get('trip_type') in ('SINGLE', 'RETURN'):
        initial['trip_type'] = request.GET.get('trip_type')

    is_auth = request.user.is_authenticated
    if request.method == 'POST':
        form = TicketBookingForm(request.POST)
        if form.is_valid():
            cd = form.cleaned_data
            try:
                ticket, _ = book_ticket(
                    passenger=request.user if is_auth else None,
                    source_station=cd['source_station'],
                    destination_station=cd['destination_station'],
                    journey_date=cd['journey_date'],
                    passenger_count=cd['passenger_count'],
                    trip_type=cd.get('trip_type', 'SINGLE'),
                    promo_code=cd.get('promo_code', ''),
                    guest_name=cd.get('guest_name', ''),
                    guest_phone=cd.get('guest_phone', ''),
                    booking_channel=(
                        Ticket.BookingChannel.ONLINE_USER
                        if is_auth
                        else Ticket.BookingChannel.ONLINE_GUEST
                    ),
                    ip_address=get_client_ip(request),
                )
                if not is_auth:
                    grant_guest_ticket_access(request, ticket.ticket_reference)
                return redirect('payments:checkout', ticket_reference=ticket.ticket_reference)
            except (TicketServiceError, FareCalculationError) as exc:
                form.add_error(None, str(exc))
    else:
        form = TicketBookingForm(initial=initial)

    active_stations = Station.objects.filter(is_active=True).order_by('station_name')
    recent_routes = []
    if is_auth:
        recent_routes = (
            Ticket.objects.filter(passenger=request.user)
            .exclude(status=Ticket.Status.PENDING_PAYMENT)
            .select_related('source_station', 'destination_station')
            .order_by('-created_at')[:5]
        )
    elif request.session.get('guest_tickets'):
        recent_routes = (
            Ticket.objects.filter(ticket_reference__in=request.session['guest_tickets'])
            .exclude(status=Ticket.Status.PENDING_PAYMENT)
            .select_related('source_station', 'destination_station')
            .order_by('-created_at')[:5]
        )

    return render(
        request,
        'passenger/book_ticket.html',
        {
            'form': form,
            'active_stations': active_stations,
            'stations_line_data': get_stations_with_lines_data(),
            'recent_routes': recent_routes,
            'today_iso': timezone.localdate().isoformat(),
        },
    )


def find_ticket_view(request):
    """Retrieve a guest or counter-issued QR ticket using Ticket Reference or Mobile Number."""
    session_refs = request.session.get('guest_tickets', [])
    session_tickets = (
        Ticket.objects.filter(ticket_reference__in=session_refs)
        .select_related('source_station', 'destination_station')
        .order_by('-created_at')[:8]
        if session_refs
        else []
    )
    found_tickets = None
    ref_query = ''
    phone_query = ''

    if request.method == 'POST':
        ref_query = request.POST.get('ticket_reference', '').strip().upper()
        phone_query = request.POST.get('guest_phone', '').strip()
        if ref_query:
            t = Ticket.objects.filter(ticket_reference=ref_query).first()
            if not t:
                messages.error(request, f'No ticket found with ID {ref_query}.')
            elif t.guest_phone and phone_query and t.guest_phone[-6:] != phone_query[-6:]:
                messages.error(request, 'Mobile number does not match this ticket.')
            elif t.passenger and not (request.user.is_authenticated and (request.user.pk == t.passenger_id or user_has_role(request.user, 'ADMIN', 'AFC_OPERATOR'))):
                messages.info(request, 'This ticket belongs to a registered account. Please sign in to view it.')
                return redirect('accounts:login')
            else:
                grant_guest_ticket_access(request, t.ticket_reference)
                return redirect('tickets:detail', ticket_reference=t.ticket_reference)
        elif phone_query and len(phone_query) >= 6:
            qs = Ticket.objects.filter(guest_phone__endswith=phone_query[-10:]).select_related(
                'source_station', 'destination_station'
            ).order_by('-created_at')[:10]
            found_tickets = list(qs)
            for t in found_tickets:
                grant_guest_ticket_access(request, t.ticket_reference)
            if not found_tickets:
                messages.warning(request, 'No guest/counter tickets found for that mobile number.')
        else:
            messages.warning(request, 'Enter a Ticket Reference (e.g. MF-...) or at least 6 digits of your mobile number.')

    return render(
        request,
        'passenger/find_ticket.html',
        {
            'session_tickets': session_tickets,
            'found_tickets': found_tickets,
            'ref_query': ref_query,
            'phone_query': phone_query,
        },
    )


@login_required
def my_tickets_view(request):
    today = timezone.localdate()
    for t in Ticket.objects.filter(passenger=request.user, status=Ticket.Status.BOOKED, valid_until__lt=timezone.now()):
        sync_ticket_expiration(t)

    qs = Ticket.objects.filter(passenger=request.user).select_related(
        'source_station', 'destination_station', 'journey'
    )
    tab = request.GET.get('tab', 'all').lower()
    if tab == 'upcoming':
        qs = qs.filter(status=Ticket.Status.BOOKED, journey_date__gt=today)
    elif tab == 'active':
        qs = qs.filter(
            status__in=[Ticket.Status.BOOKED, Ticket.Status.IN_PROGRESS, Ticket.Status.READY_FOR_RETURN],
            journey_date__lte=today,
        )
    elif tab == 'completed':
        qs = qs.filter(status=Ticket.Status.COMPLETED)
    elif tab == 'expired':
        qs = qs.filter(status=Ticket.Status.EXPIRED)
    elif tab == 'cancelled':
        qs = qs.filter(status=Ticket.Status.CANCELLED)
    elif tab == 'pending':
        qs = qs.filter(status=Ticket.Status.PENDING_PAYMENT)

    q = request.GET.get('q', '').strip()
    if q:
        qs = qs.filter(
            Q(ticket_reference__icontains=q)
            | Q(source_station__station_name__icontains=q)
            | Q(destination_station__station_name__icontains=q)
        )

    paginator = Paginator(qs.order_by('-created_at'), 10)
    page_obj = paginator.get_page(request.GET.get('page'))

    counts = {
        'all': Ticket.objects.filter(passenger=request.user).count(),
        'upcoming': Ticket.objects.filter(passenger=request.user, status=Ticket.Status.BOOKED, journey_date__gt=today).count(),
        'active': Ticket.objects.filter(
            passenger=request.user,
            status__in=[Ticket.Status.BOOKED, Ticket.Status.IN_PROGRESS, Ticket.Status.READY_FOR_RETURN],
            journey_date__lte=today,
        ).count(),
        'completed': Ticket.objects.filter(passenger=request.user, status=Ticket.Status.COMPLETED).count(),
        'expired': Ticket.objects.filter(passenger=request.user, status=Ticket.Status.EXPIRED).count(),
        'cancelled': Ticket.objects.filter(passenger=request.user, status=Ticket.Status.CANCELLED).count(),
        'pending': Ticket.objects.filter(passenger=request.user, status=Ticket.Status.PENDING_PAYMENT).count(),
    }

    return render(
        request,
        'passenger/my_tickets.html',
        {
            'page_obj': page_obj,
            'tab': tab,
            'q': q,
            'counts': counts,
        },
    )


def ticket_detail_view(request, ticket_reference):
    ticket = get_object_or_404(
        Ticket.objects.select_related('source_station', 'destination_station', 'passenger', 'journey', 'route'),
        ticket_reference=ticket_reference.upper(),
    )
    if not can_access_ticket(request, ticket):
        if not request.user.is_authenticated:
            return redirect('accounts:login')
        raise PermissionDenied('You do not have permission to view this ticket.')
    ticket = sync_ticket_expiration(ticket)
    payments = ticket.payments.order_by('-created_at')
    is_staff = request.user.is_authenticated and user_has_role(request.user, 'ADMIN', 'AFC_OPERATOR')
    return render(
        request,
        'passenger/qr_ticket.html',
        {
            'ticket': ticket,
            'payments': payments,
            'platform_info': get_ticket_platform_info(ticket),
            'is_staff': is_staff,
            'active_stations': Station.objects.filter(is_active=True).order_by('station_name') if is_staff else [],
        },
    )


def download_qr_view(request, ticket_reference):
    ticket = get_object_or_404(Ticket, ticket_reference=ticket_reference.upper())
    if not can_access_ticket(request, ticket):
        if not request.user.is_authenticated:
            return redirect('accounts:login')
        raise PermissionDenied('You do not have permission to download this QR ticket.')
    if not ticket.qr_image:
        messages.error(request, 'QR ticket has not been generated yet.')
        return redirect('tickets:detail', ticket_reference=ticket.ticket_reference)
    return FileResponse(
        ticket.qr_image.open('rb'),
        content_type='image/png',
        as_attachment=True,
        filename=f'{ticket.ticket_reference}.png',
    )


def cancel_ticket_view(request, ticket_reference):
    if request.method != 'POST':
        return redirect('tickets:detail', ticket_reference=ticket_reference)
    ticket = get_object_or_404(Ticket, ticket_reference=ticket_reference.upper())
    is_owner_or_admin = request.user.is_authenticated and (
        ticket.passenger_id == request.user.pk or user_has_role(request.user, 'ADMIN')
    )
    is_guest_owner = (ticket.passenger_id is None) and (ticket.ticket_reference in request.session.get('guest_tickets', []))
    if not (is_owner_or_admin or is_guest_owner):
        if not request.user.is_authenticated:
            return redirect('accounts:login')
        raise PermissionDenied('You cannot cancel another passenger\'s ticket.')
    try:
        actor = request.user if request.user.is_authenticated else None
        cancel_ticket(ticket, actor, ip_address=get_client_ip(request))
        messages.success(request, f'Ticket {ticket.ticket_reference} has been cancelled.')
    except TicketServiceError as exc:
        messages.error(request, str(exc))
    return redirect('tickets:detail', ticket_reference=ticket.ticket_reference)
