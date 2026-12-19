"""Web views for AFC Operator Console, Entry Gate, Exit Gate, and Gate Simulator."""

from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from afc.models import Gate, GateCommand, GateTransaction
from afc.services import (
    resolve_journey_exception,
    validate_entry_scan,
    validate_exit_scan,
)
from config.permissions import resolve_authorized_station, role_required, user_has_role
from fares.services import FareCalculationError
from journeys.models import Journey
from payments.models import Payment
from payments.services import PaymentServiceError, issue_counter_ticket_and_pay
from reports.services import get_client_ip
from routes.services import get_sitabuldi_interchange_status, get_station_arrivals, get_stations_with_lines_data
from stations.models import Station
from tickets.models import Ticket
from tickets.services import TicketServiceError


@role_required('AFC_OPERATOR', 'ADMIN')
def operator_console_view(request):
    station = resolve_authorized_station(request.user, request.GET.get('station_id'))
    gates = Gate.objects.filter(station=station).select_related('station', 'last_scanned_ticket')
    recent_txns = GateTransaction.objects.filter(station=station).select_related('gate', 'ticket', 'operator')[:12]
    unresolved_journeys = Journey.objects.filter(
        status__in=[Journey.Status.MISMATCH_HOLD, Journey.Status.IN_PROGRESS, Journey.Status.ABANDONED]
    ).select_related('ticket', 'booked_source', 'booked_destination', 'actual_entry_station')[:12]

    stations = Station.objects.filter(is_active=True).order_by('station_name') if user_has_role(request.user, 'ADMIN') else [station]
    station_arrivals = get_station_arrivals(station)[:4]
    sitabuldi_status = get_sitabuldi_interchange_status() if station.station_code == 'SIT' else None
    return render(
        request,
        'afc/operator_console.html',
        {
            'station': station,
            'stations': stations,
            'gates': gates,
            'recent_txns': recent_txns,
            'unresolved_journeys': unresolved_journeys,
            'station_arrivals': station_arrivals,
            'sitabuldi_status': sitabuldi_status,
        },
    )


@role_required('AFC_OPERATOR', 'ADMIN')
def counter_ticket_view(request):
    """Issue instant walk-in counter QR tickets without requiring passenger registration."""
    station = resolve_authorized_station(request.user, request.GET.get('station_id') or request.POST.get('station_id'))
    is_admin = user_has_role(request.user, 'ADMIN')
    stations = Station.objects.filter(is_active=True).order_by('station_name')
    issued_ticket = None
    issued_payment = None

    if request.method == 'POST':
        src_id = request.POST.get('source_station') if is_admin else str(station.pk)
        dst_id = request.POST.get('destination_station')
        src_station = get_object_or_404(Station, pk=src_id, is_active=True) if src_id else station
        dst_station = Station.objects.filter(pk=dst_id, is_active=True).first()
        trip_type = request.POST.get('trip_type', 'SINGLE')
        pax_count = int(request.POST.get('passenger_count') or 1)
        guest_name = request.POST.get('guest_name', '')
        guest_phone = request.POST.get('guest_phone', '')
        promo_code = request.POST.get('promo_code', '')
        pay_method = request.POST.get('payment_method', Payment.Method.COUNTER_CASH)

        if not dst_station or dst_station.pk == src_station.pk:
            messages.error(request, 'Please select a valid destination station different from origin.')
        else:
            try:
                issued_ticket, issued_payment, _ = issue_counter_ticket_and_pay(
                    staff_user=request.user,
                    source_station=src_station,
                    destination_station=dst_station,
                    journey_date=timezone.localdate(),
                    passenger_count=pax_count,
                    trip_type=trip_type,
                    promo_code=promo_code,
                    guest_name=guest_name,
                    guest_phone=guest_phone,
                    payment_method=pay_method,
                    ip_address=get_client_ip(request),
                )
                messages.success(
                    request,
                    f'Counter QR Ticket {issued_ticket.ticket_reference} issued for ₹{issued_ticket.total_fare} ({issued_payment.get_payment_method_display()}).',
                )
            except (TicketServiceError, FareCalculationError, PaymentServiceError) as exc:
                messages.error(request, str(exc))

    recent_counter = (
        Ticket.objects.filter(booking_channel=Ticket.BookingChannel.STATION_COUNTER)
        .select_related('source_station', 'destination_station', 'issued_by')
        .order_by('-created_at')[:10]
    )
    return render(
        request,
        'afc/counter_ticket.html',
        {
            'station': station,
            'stations': stations,
            'stations_line_data': get_stations_with_lines_data(),
            'is_admin': is_admin,
            'issued_ticket': issued_ticket,
            'issued_payment': issued_payment,
            'recent_counter': recent_counter,
        },
    )


@role_required('AFC_OPERATOR', 'ADMIN')
def quick_gate_action_view(request):
    """1-Click Admin/Operator AFC Entry & Exit Gate simulator (no QR image upload required)."""
    if request.method != 'POST':
        return redirect('dashboard:tickets')

    ticket_ref = request.POST.get('ticket_reference', '').strip().upper()
    action = request.POST.get('action', '').strip().upper()
    next_url = request.POST.get('next') or request.META.get('HTTP_REFERER') or '/admin-panel/tickets/'
    ticket = get_object_or_404(
        Ticket.objects.select_related('source_station', 'destination_station'),
        ticket_reference=ticket_ref,
    )
    is_admin = user_has_role(request.user, 'ADMIN')
    requested_station_id = request.POST.get('gate_station_id')

    if action == 'ENTRY':
        default_st = ticket.destination_station if ticket.status == Ticket.Status.READY_FOR_RETURN else ticket.source_station
        target_st = (
            Station.objects.filter(pk=requested_station_id, is_active=True).first()
            if (is_admin and requested_station_id)
            else resolve_authorized_station(request.user, str(default_st.pk) if is_admin else None)
        ) or default_st
        gate = Gate.objects.filter(station=target_st, gate_type=Gate.GateType.ENTRY).first()
        if not gate:
            messages.error(request, f'No Entry gate configured for {target_st.station_name}.')
            return redirect(next_url)
        res = validate_entry_scan(
            operator=request.user,
            station=target_st,
            gate=gate,
            ticket_reference=ticket.ticket_reference,
            ip_address=get_client_ip(request),
        )
        if res.get('granted'):
            messages.success(request, f"Entry Gate {gate.gate_code} OPENED! {ticket.ticket_reference} entered at {target_st.station_name}.")
        else:
            messages.error(request, f"Entry Gate {gate.gate_code} DENIED: {res.get('message')}")
    elif action == 'EXIT':
        is_return_leg = ticket.trip_type == Ticket.TripType.RETURN and ticket.completed_legs == 1
        default_st = ticket.source_station if is_return_leg else ticket.destination_station
        target_st = (
            Station.objects.filter(pk=requested_station_id, is_active=True).first()
            if (is_admin and requested_station_id)
            else resolve_authorized_station(request.user, str(default_st.pk) if is_admin else None)
        ) or default_st
        gate = Gate.objects.filter(station=target_st, gate_type=Gate.GateType.EXIT).first()
        if not gate:
            messages.error(request, f'No Exit gate configured for {target_st.station_name}.')
            return redirect(next_url)

        auto_resolve = request.POST.get('auto_resolve') == '1'
        res = validate_exit_scan(
            operator=request.user,
            station=target_st,
            gate=gate,
            ticket_reference=ticket.ticket_reference,
            ip_address=get_client_ip(request),
        )
        if res.get('granted'):
            messages.success(request, f"Exit Gate {gate.gate_code} OPENED! {ticket.ticket_reference} exited at {target_st.station_name}.")
        elif res.get('requires_resolution') and auto_resolve:
            resolved = resolve_journey_exception(
                operator=request.user,
                station=target_st,
                ticket=ticket,
                gate=gate,
                collect_excess_fare=True,
                notes='Resolved via 1-Click Admin AFC Gate',
                ip_address=get_client_ip(request),
            )
            messages.success(request, f"Excess fare settled & Exit Gate {gate.gate_code} OPENED for {ticket.ticket_reference}.")
        else:
            messages.warning(request, f"Exit Gate {gate.gate_code}: {res.get('message')}")
    else:
        messages.error(request, 'Invalid gate action requested.')

    return redirect(next_url)


@role_required('AFC_OPERATOR', 'ADMIN')
def entry_gate_view(request):
    station = resolve_authorized_station(request.user, request.GET.get('station_id'))
    entry_gates = Gate.objects.filter(station=station, gate_type=Gate.GateType.ENTRY).select_related('station', 'last_scanned_ticket')
    recent_txns = GateTransaction.objects.filter(
        station=station,
        transaction_type=GateTransaction.TransactionType.ENTRY,
    ).select_related('gate', 'ticket', 'operator')[:15]
    ready_tickets = Ticket.objects.filter(
        Q(source_station=station, status=Ticket.Status.BOOKED)
        | Q(destination_station=station, trip_type=Ticket.TripType.RETURN, status=Ticket.Status.READY_FOR_RETURN)
    ).select_related('passenger', 'source_station', 'destination_station').order_by('-created_at')[:8]
    stations = Station.objects.filter(is_active=True).order_by('station_name') if user_has_role(request.user, 'ADMIN') else [station]
    return render(
        request,
        'afc/entry_gate.html',
        {
            'station': station,
            'stations': stations,
            'gates': entry_gates,
            'ready_tickets': ready_tickets,
            'recent_txns': recent_txns,
        },
    )


@role_required('AFC_OPERATOR', 'ADMIN')
def exit_gate_view(request):
    station = resolve_authorized_station(request.user, request.GET.get('station_id'))
    exit_gates = Gate.objects.filter(station=station, gate_type=Gate.GateType.EXIT).select_related('station', 'last_scanned_ticket')
    recent_txns = GateTransaction.objects.filter(
        station=station,
        transaction_type__in=[GateTransaction.TransactionType.EXIT, GateTransaction.TransactionType.EXCEPTION_RESOLUTION],
    ).select_related('gate', 'ticket', 'operator')[:15]
    in_progress_tickets = Ticket.objects.filter(
        status=Ticket.Status.IN_PROGRESS
    ).filter(
        Q(destination_station=station, completed_legs=0)
        | Q(source_station=station, trip_type=Ticket.TripType.RETURN, completed_legs=1)
    ).select_related('passenger', 'source_station', 'destination_station').order_by('-updated_at')[:8]
    unresolved_journeys = Journey.objects.filter(
        status__in=[
            Journey.Status.MISMATCH_HOLD,
            Journey.Status.OVERSTAY_HOLD,
            Journey.Status.IN_PROGRESS,
            Journey.Status.ABANDONED,
        ]
    ).select_related('ticket', 'booked_source', 'booked_destination', 'actual_entry_station')[:10]
    stations = Station.objects.filter(is_active=True).order_by('station_name') if user_has_role(request.user, 'ADMIN') else [station]
    return render(
        request,
        'afc/exit_gate.html',
        {
            'station': station,
            'stations': stations,
            'gates': exit_gates,
            'in_progress_tickets': in_progress_tickets,
            'recent_txns': recent_txns,
            'unresolved_journeys': unresolved_journeys,
        },
    )


@role_required('AFC_OPERATOR', 'ADMIN')
def kiosk_simulator_view(request):
    """Unified Entry & Exit Turnstile Kiosk view for seamless local testing."""
    station = resolve_authorized_station(request.user, request.GET.get('station_id'))
    entry_gates = Gate.objects.filter(station=station, gate_type=Gate.GateType.ENTRY)
    exit_gates = Gate.objects.filter(station=station, gate_type=Gate.GateType.EXIT)
    stations = Station.objects.filter(is_active=True).order_by('district', 'station_name') if user_has_role(request.user, 'ADMIN') else [station]
    active_tickets = Ticket.objects.filter(
        status__in=[Ticket.Status.BOOKED, Ticket.Status.IN_PROGRESS, Ticket.Status.READY_FOR_RETURN]
    ).select_related('source_station', 'destination_station', 'passenger').order_by('-updated_at')[:12]
    return render(
        request,
        'afc/kiosk.html',
        {
            'station': station,
            'stations': stations,
            'entry_gates': entry_gates,
            'exit_gates': exit_gates,
            'active_tickets': active_tickets,
        },
    )


@role_required('AFC_OPERATOR', 'ADMIN')
def gate_monitor_view(request):
    is_admin = user_has_role(request.user, 'ADMIN')
    if is_admin:
        station_id = request.GET.get('station_id')
        gates_qs = Gate.objects.select_related('station', 'last_scanned_ticket')
        if station_id:
            gates_qs = gates_qs.filter(station_id=station_id)
        stations = Station.objects.filter(is_active=True).order_by('station_name')
        selected_station_id = int(station_id) if station_id and station_id.isdigit() else None
        commands_qs = GateCommand.objects.select_related('gate', 'gate__station', 'issued_by', 'ticket')
        if selected_station_id:
            commands_qs = commands_qs.filter(gate__station_id=selected_station_id)
    else:
        station = resolve_authorized_station(request.user)
        gates_qs = Gate.objects.filter(station=station).select_related('station', 'last_scanned_ticket')
        stations = [station]
        selected_station_id = station.pk
        commands_qs = GateCommand.objects.filter(gate__station=station).select_related('gate', 'gate__station', 'issued_by', 'ticket')

    return render(
        request,
        'afc/gate_monitor.html',
        {
            'gates': gates_qs,
            'stations': stations,
            'selected_station_id': selected_station_id,
            'is_admin': is_admin,
            'recent_commands': commands_qs[:20],
        },
    )


@role_required('AFC_OPERATOR', 'ADMIN')
def station_transactions_view(request):
    is_admin = user_has_role(request.user, 'ADMIN')
    if is_admin:
        qs = GateTransaction.objects.select_related('gate', 'station', 'ticket', 'operator')
        station_id = request.GET.get('station_id')
        if station_id and station_id.isdigit():
            qs = qs.filter(station_id=int(station_id))
        stations = Station.objects.filter(is_active=True).order_by('station_name')
    else:
        station = resolve_authorized_station(request.user)
        qs = GateTransaction.objects.filter(station=station).select_related('gate', 'station', 'ticket', 'operator')
        stations = [station]

    result = request.GET.get('result', '').upper()
    if result:
        qs = qs.filter(result=result)
    tx_type = request.GET.get('type', '').upper()
    if tx_type:
        qs = qs.filter(transaction_type=tx_type)

    paginator = Paginator(qs.order_by('-created_at'), 20)
    page_obj = paginator.get_page(request.GET.get('page'))
    return render(
        request,
        'afc/station_transactions.html',
        {
            'page_obj': page_obj,
            'stations': stations,
            'is_admin': is_admin,
            'result_filter': result,
            'type_filter': tx_type,
        },
    )
