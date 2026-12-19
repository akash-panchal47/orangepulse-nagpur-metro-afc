"""Public Home view and Admin Dashboard / Management views."""

import csv
from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from accounts.models import CustomUser
from afc.models import Gate, GateTransaction
from config.permissions import role_required
from dashboard.forms import FareRuleForm, MetroRouteForm, PromoCodeForm, RouteStationForm, StationForm
from fares.models import FareRule, PromoCode
from reports.models import AuditLog
from reports.services import get_client_ip, get_dashboard_metrics, log_audit
from routes.models import MetroRoute, RouteStation
from routes.services import get_live_nagpur_trains, get_stations_with_lines_data
from stations.models import Station
from stations.services import ensure_default_gates_for_station
from tickets.models import Ticket
from tickets.services import TicketServiceError, cancel_ticket


def home_view(request):
    active_stations = Station.objects.filter(is_active=True).order_by('station_name')
    popular_stations = active_stations.filter(is_popular=True)[:12]
    if not popular_stations:
        popular_stations = active_stations[:12]
    active_routes = MetroRoute.objects.filter(is_active=True).prefetch_related('route_stations__station')
    districts = list(
        active_stations.exclude(district='').values_list('district', flat=True).distinct().order_by('district')
    )
    talukas = list(
        active_stations.exclude(taluka='').values_list('taluka', flat=True).distinct().order_by('taluka')
    )
    live_snapshot = get_live_nagpur_trains()
    return render(
        request,
        'passenger/home.html',
        {
            'active_stations': active_stations,
            'stations_line_data': get_stations_with_lines_data(),
            'popular_stations': popular_stations,
            'active_routes': active_routes,
            'districts': districts,
            'talukas': talukas,
            'live_snapshot': live_snapshot,
        },
    )


def live_screen_view(request):
    active_stations = Station.objects.filter(is_active=True).order_by('station_name')
    active_routes = MetroRoute.objects.filter(is_active=True).prefetch_related('route_stations__station')
    live_snapshot = get_live_nagpur_trains()
    return render(
        request,
        'passenger/live_screen.html',
        {
            'active_stations': active_stations,
            'active_routes': active_routes,
            'live_snapshot': live_snapshot,
        },
    )


@role_required('ADMIN')
def admin_home_view(request):
    metrics = get_dashboard_metrics(days=7)
    latest_bookings = Ticket.objects.select_related(
        'passenger', 'source_station', 'destination_station'
    ).exclude(status=Ticket.Status.PENDING_PAYMENT)[:8]
    latest_entries = GateTransaction.objects.filter(
        transaction_type=GateTransaction.TransactionType.ENTRY,
        result=GateTransaction.Result.SUCCESS,
    ).select_related('gate', 'station', 'ticket')[:8]
    latest_exits = GateTransaction.objects.filter(
        transaction_type__in=[
            GateTransaction.TransactionType.EXIT,
            GateTransaction.TransactionType.EXCEPTION_RESOLUTION,
        ],
        result=GateTransaction.Result.SUCCESS,
    ).select_related('gate', 'station', 'ticket')[:8]
    failed_scans = GateTransaction.objects.filter(
        result=GateTransaction.Result.FAILED
    ).select_related('gate', 'station', 'ticket')[:8]
    gate_audit_logs = AuditLog.objects.filter(
        action__startswith='GATE_CMD_'
    ).select_related('actor', 'station')[:8]
    live_snapshot = get_live_nagpur_trains()

    return render(
        request,
        'admin/dashboard.html',
        {
            'metrics': metrics,
            'latest_bookings': latest_bookings,
            'latest_entries': latest_entries,
            'latest_exits': latest_exits,
            'failed_scans': failed_scans,
            'gate_audit_logs': gate_audit_logs,
            'live_snapshot': live_snapshot,
        },
    )


@role_required('ADMIN')
def admin_stations_view(request):
    if request.method == 'POST':
        edit_id = request.POST.get('edit_id')
        instance = get_object_or_404(Station, pk=edit_id) if edit_id else None
        form = StationForm(request.POST, instance=instance)
        if form.is_valid():
            station = form.save()
            ensure_default_gates_for_station(station)
            log_audit(
                actor=request.user,
                action='STATION_UPDATED' if instance else 'STATION_CREATED',
                target_model='Station',
                target_id=station.pk,
                station=station,
                details={'station_code': station.station_code, 'is_active': station.is_active},
                ip_address=get_client_ip(request),
            )
            messages.success(request, f"Station {station.station_name} saved successfully.")
            return redirect('dashboard:stations')
    else:
        form = StationForm()

    qs = Station.objects.prefetch_related('route_memberships__route').order_by('station_name')
    q = request.GET.get('q', '').strip()
    if q:
        qs = qs.filter(
            Q(station_name__icontains=q)
            | Q(station_code__icontains=q)
            | Q(colony_name__icontains=q)
            | Q(taluka__icontains=q)
            | Q(district__icontains=q)
            | Q(location__icontains=q)
        )
    status_filter = request.GET.get('status', '')
    if status_filter == 'active':
        qs = qs.filter(is_active=True)
    elif status_filter == 'inactive':
        qs = qs.filter(is_active=False)
    line_filter = request.GET.get('line', '').strip().upper()
    if line_filter:
        qs = qs.filter(route_memberships__route__route_code=line_filter).distinct()

    paginator = Paginator(qs, 20)
    page_obj = paginator.get_page(request.GET.get('page'))
    active_routes = MetroRoute.objects.filter(is_active=True).order_by('route_name')
    return render(
        request,
        'admin/stations.html',
        {
            'page_obj': page_obj,
            'form': form,
            'q': q,
            'status_filter': status_filter,
            'line_filter': line_filter,
            'active_routes': active_routes,
        },
    )


@role_required('ADMIN')
def admin_station_toggle_view(request, station_id):
    if request.method == 'POST':
        station = get_object_or_404(Station, pk=station_id)
        station.is_active = not station.is_active
        station.save(update_fields=['is_active', 'updated_at'])
        log_audit(
            actor=request.user,
            action='STATION_TOGGLED',
            target_model='Station',
            target_id=station.pk,
            station=station,
            details={'is_active': station.is_active},
            ip_address=get_client_ip(request),
        )
        messages.info(request, f"{station.station_name} is now {'Active' if station.is_active else 'Inactive'}.")
    return redirect('dashboard:stations')


@role_required('ADMIN')
def admin_routes_view(request):
    if request.method == 'POST':
        edit_id = request.POST.get('edit_id')
        instance = get_object_or_404(MetroRoute, pk=edit_id) if edit_id else None
        form = MetroRouteForm(request.POST, instance=instance)
        if form.is_valid():
            route = form.save()
            log_audit(
                actor=request.user,
                action='ROUTE_UPDATED' if instance else 'ROUTE_CREATED',
                target_model='MetroRoute',
                target_id=route.pk,
                details={'route_code': route.route_code},
                ip_address=get_client_ip(request),
            )
            messages.success(request, f"Route {route.route_name} saved.")
            return redirect('dashboard:routes')
    else:
        form = MetroRouteForm()

    routes = MetroRoute.objects.prefetch_related('route_stations__station').order_by('route_name')
    return render(request, 'admin/routes.html', {'routes': routes, 'form': form})


@role_required('ADMIN')
def admin_route_detail_view(request, route_id):
    route = get_object_or_404(MetroRoute, pk=route_id)
    if request.method == 'POST':
        action = request.POST.get('action', 'add')
        if action == 'remove':
            rs_id = request.POST.get('route_station_id')
            rs = get_object_or_404(RouteStation, pk=rs_id, route=route)
            st_name = rs.station.station_name
            rs.delete()
            log_audit(
                actor=request.user,
                action='ROUTE_STATION_REMOVED',
                target_model='MetroRoute',
                target_id=route.pk,
                details={'station': st_name},
                ip_address=get_client_ip(request),
            )
            messages.info(request, f'Removed {st_name} from {route.route_name}.')
            return redirect('dashboard:route_detail', route_id=route.pk)

        form = RouteStationForm(request.POST, route=route)
        if form.is_valid():
            rs = form.save(commit=False)
            rs.route = route
            rs.save()
            log_audit(
                actor=request.user,
                action='ROUTE_STATION_ADDED',
                target_model='MetroRoute',
                target_id=route.pk,
                station=rs.station,
                details={'sequence': rs.sequence_number, 'distance': str(rs.distance_from_origin)},
                ip_address=get_client_ip(request),
            )
            messages.success(request, f'Added {rs.station.station_name} at sequence #{rs.sequence_number}.')
            return redirect('dashboard:route_detail', route_id=route.pk)
    else:
        next_seq = (route.route_stations.order_by('-sequence_number').values_list('sequence_number', flat=True).first() or 0) + 1
        form = RouteStationForm(route=route, initial={'sequence_number': next_seq})

    route_stations = route.route_stations.select_related('station').order_by('sequence_number')
    return render(
        request,
        'admin/route_detail.html',
        {'route': route, 'route_stations': route_stations, 'form': form},
    )


@role_required('ADMIN')
def admin_fares_view(request):
    form = FareRuleForm()
    promo_form = PromoCodeForm()
    if request.method == 'POST':
        if request.POST.get('form_type') == 'promo':
            promo_form = PromoCodeForm(request.POST)
            if promo_form.is_valid():
                promo = promo_form.save()
                log_audit(
                    actor=request.user,
                    action='PROMO_CODE_SAVED',
                    target_model='PromoCode',
                    target_id=promo.code,
                    ip_address=get_client_ip(request),
                )
                messages.success(request, f"Promo code '{promo.code}' created.")
                return redirect('dashboard:fares')
        else:
            edit_id = request.POST.get('edit_id')
            instance = get_object_or_404(FareRule, pk=edit_id) if edit_id else None
            form = FareRuleForm(request.POST, instance=instance)
            if form.is_valid():
                rule = form.save()
                log_audit(
                    actor=request.user,
                    action='FARE_RULE_SAVED',
                    target_model='FareRule',
                    target_id=rule.pk,
                    details={'minimum_fare': str(rule.minimum_fare), 'per_station_rate': str(rule.per_station_rate)},
                    ip_address=get_client_ip(request),
                )
                messages.success(request, f"Fare rule '{rule.name}' saved.")
                return redirect('dashboard:fares')

    rules = FareRule.objects.order_by('-is_active', '-effective_from')
    promos = PromoCode.objects.order_by('-is_active', 'code')
    return render(request, 'admin/fares.html', {'rules': rules, 'promos': promos, 'form': form, 'promo_form': promo_form})


@role_required('ADMIN')
def admin_passengers_view(request):
    qs = CustomUser.objects.filter(role=CustomUser.Role.PASSENGER).select_related('passenger_profile').annotate(
        ticket_count=Count('tickets')
    )
    q = request.GET.get('q', '').strip()
    if q:
        qs = qs.filter(
            Q(username__icontains=q)
            | Q(email__icontains=q)
            | Q(first_name__icontains=q)
            | Q(last_name__icontains=q)
            | Q(phone__icontains=q)
        )
    paginator = Paginator(qs.order_by('-created_at'), 15)
    page_obj = paginator.get_page(request.GET.get('page'))
    return render(request, 'admin/passengers.html', {'page_obj': page_obj, 'q': q})


@role_required('ADMIN')
def admin_tickets_view(request):
    if request.method == 'POST' and request.POST.get('cancel_ref'):
        t = get_object_or_404(Ticket, ticket_reference=request.POST.get('cancel_ref'))
        try:
            cancel_ticket(t, request.user, ip_address=get_client_ip(request))
            messages.success(request, f'Ticket {t.ticket_reference} cancelled by administrator.')
        except TicketServiceError as exc:
            messages.error(request, str(exc))
        return redirect('dashboard:tickets')

    qs = Ticket.objects.select_related('passenger', 'source_station', 'destination_station', 'journey')
    status_filter = request.GET.get('status', '').upper()
    if status_filter:
        qs = qs.filter(status=status_filter)
    q = request.GET.get('q', '').strip()
    if q:
        qs = qs.filter(
            Q(ticket_reference__icontains=q)
            | Q(passenger__username__icontains=q)
            | Q(source_station__station_name__icontains=q)
            | Q(destination_station__station_name__icontains=q)
        )
    paginator = Paginator(qs.order_by('-created_at'), 20)
    page_obj = paginator.get_page(request.GET.get('page'))
    active_stations = Station.objects.filter(is_active=True).order_by('station_name')
    return render(
        request,
        'admin/tickets.html',
        {
            'page_obj': page_obj,
            'status_filter': status_filter,
            'q': q,
            'status_choices': Ticket.Status.choices,
            'active_stations': active_stations,
        },
    )


@role_required('ADMIN')
def admin_transactions_view(request):
    qs = GateTransaction.objects.select_related('gate', 'station', 'ticket', 'operator')
    station_id = request.GET.get('station_id', '')
    if station_id.isdigit():
        qs = qs.filter(station_id=int(station_id))
    result_filter = request.GET.get('result', '').upper()
    if result_filter:
        qs = qs.filter(result=result_filter)
    tx_type = request.GET.get('type', '').upper()
    if tx_type:
        qs = qs.filter(transaction_type=tx_type)
    q = request.GET.get('q', '').strip()
    if q:
        qs = qs.filter(
            Q(transaction_ref__icontains=q)
            | Q(ticket__ticket_reference__icontains=q)
            | Q(gate__gate_code__icontains=q)
        )

    if request.GET.get('export') == 'csv':
        response = HttpResponse(content_type='text/csv')
        response['Content-Disposition'] = 'attachment; filename="metroflow_transactions.csv"'
        writer = csv.writer(response)
        writer.writerow(['Ref', 'Time', 'Station', 'Gate', 'Type', 'Result', 'Ticket', 'Operator', 'Reason'])
        for tx in qs.order_by('-created_at')[:1000]:
            writer.writerow([
                tx.transaction_ref,
                tx.created_at.isoformat(),
                tx.station.station_name,
                tx.gate.gate_code,
                tx.transaction_type,
                tx.result,
                tx.ticket.ticket_reference if tx.ticket else '',
                tx.operator.username if tx.operator else '',
                tx.failure_reason,
            ])
        return response

    paginator = Paginator(qs.order_by('-created_at'), 20)
    page_obj = paginator.get_page(request.GET.get('page'))
    stations = Station.objects.order_by('station_name')
    return render(
        request,
        'admin/transactions.html',
        {
            'page_obj': page_obj,
            'stations': stations,
            'station_id': station_id,
            'result_filter': result_filter,
            'type_filter': tx_type,
            'q': q,
        },
    )


@role_required('ADMIN')
def admin_audit_logs_view(request):
    qs = AuditLog.objects.select_related('actor', 'station')
    q = request.GET.get('q', '').strip()
    if q:
        qs = qs.filter(Q(action__icontains=q) | Q(target_id__icontains=q) | Q(actor__username__icontains=q))
    paginator = Paginator(qs.order_by('-created_at'), 25)
    page_obj = paginator.get_page(request.GET.get('page'))
    return render(request, 'admin/audit_logs.html', {'page_obj': page_obj, 'q': q})
