"""Audit logging and analytics aggregation services."""

from datetime import datetime, time, timedelta
from decimal import Decimal
from django.db.models import Count, Sum
from django.utils import timezone
from accounts.models import CustomUser
from afc.models import Gate, GateTransaction
from journeys.models import Journey
from payments.models import Payment
from reports.models import AuditLog
from stations.models import Station
from tickets.models import Ticket


def get_client_ip(request):
    if not request:
        return None
    xff = request.META.get('HTTP_X_FORWARDED_FOR')
    if xff:
        return xff.split(',')[0].strip()
    return request.META.get('REMOTE_ADDR')


def log_audit(actor, action, target_model='', target_id='', station=None, details=None, ip_address=None):
    return AuditLog.objects.create(
        actor=actor if (actor and getattr(actor, 'is_authenticated', False)) else None,
        action=action,
        target_model=target_model,
        target_id=str(target_id or ''),
        station=station,
        details=details or {},
        ip_address=ip_address,
    )


def _local_day_bounds(local_date):
    tz = timezone.get_current_timezone()
    start = timezone.make_aware(datetime.combine(local_date, time.min), tz)
    end = start + timedelta(days=1)
    return start, end


def get_dashboard_metrics(days=7):
    now = timezone.now()
    today = timezone.localdate()
    start_date = today - timedelta(days=days - 1)

    today_start, today_end = _local_day_bounds(today)
    range_start, _ = _local_day_bounds(start_date)

    total_passengers = CustomUser.objects.filter(role=CustomUser.Role.PASSENGER).count()
    total_tickets = Ticket.objects.exclude(status=Ticket.Status.PENDING_PAYMENT).count()
    active_journeys = Journey.objects.filter(
        status__in=[Journey.Status.IN_PROGRESS, Journey.Status.MISMATCH_HOLD, Journey.Status.OVERSTAY_HOLD]
    ).count()
    in_transit_passengers = (
        Ticket.objects.filter(status=Ticket.Status.IN_PROGRESS).aggregate(total=Sum('passenger_count'))['total'] or 0
    )
    completed_journeys = Journey.objects.filter(
        status__in=[Journey.Status.COMPLETED, Journey.Status.RESOLVED_BY_OPERATOR]
    ).count()

    # Use explicit UTC-converted range bounds so Windows MySQL without tzinfo tables works accurately
    todays_revenue = (
        Payment.objects.filter(
            status=Payment.Status.SUCCESS,
            confirmed_at__gte=today_start,
            confirmed_at__lt=today_end,
        ).aggregate(total=Sum('amount'))['total']
        or Decimal('0.00')
    )
    total_revenue = (
        Payment.objects.filter(status=Payment.Status.SUCCESS).aggregate(total=Sum('amount'))['total']
        or Decimal('0.00')
    )

    total_stations = Station.objects.filter(is_active=True).count()
    active_gates = Gate.objects.exclude(status=Gate.Status.OUT_OF_SERVICE).count()
    failed_qr_scans = GateTransaction.objects.filter(result=GateTransaction.Result.FAILED).count()

    # Daily bookings & revenue series for Chart.js (bucketed in local timezone in Python)
    labels = [(start_date + timedelta(days=i)) for i in range(days)]
    bookings_by_day = {}
    for dt in (
        Ticket.objects.filter(booked_at__gte=range_start)
        .exclude(status=Ticket.Status.PENDING_PAYMENT)
        .values_list('booked_at', flat=True)
    ):
        if dt:
            d = timezone.localtime(dt).date()
            bookings_by_day[d] = bookings_by_day.get(d, 0) + 1

    revenue_by_day = {}
    for dt, amt in (
        Payment.objects.filter(status=Payment.Status.SUCCESS, confirmed_at__gte=range_start)
        .values_list('confirmed_at', 'amount')
    ):
        if dt and amt is not None:
            d = timezone.localtime(dt).date()
            revenue_by_day[d] = revenue_by_day.get(d, 0.0) + float(amt)

    entry_by_day = {}
    for dt in (
        GateTransaction.objects.filter(
            transaction_type=GateTransaction.TransactionType.ENTRY,
            result=GateTransaction.Result.SUCCESS,
            created_at__gte=range_start,
        ).values_list('created_at', flat=True)
    ):
        if dt:
            d = timezone.localtime(dt).date()
            entry_by_day[d] = entry_by_day.get(d, 0) + 1

    exit_by_day = {}
    for dt in (
        GateTransaction.objects.filter(
            transaction_type__in=[
                GateTransaction.TransactionType.EXIT,
                GateTransaction.TransactionType.EXCEPTION_RESOLUTION,
            ],
            result=GateTransaction.Result.SUCCESS,
            created_at__gte=range_start,
        ).values_list('created_at', flat=True)
    ):
        if dt:
            d = timezone.localtime(dt).date()
            exit_by_day[d] = exit_by_day.get(d, 0) + 1

    ticket_status_counts = list(
        Ticket.objects.values('status').annotate(count=Count('id')).order_by('status')
    )

    station_traffic = list(
        Station.objects.filter(is_active=True)
        .annotate(
            entries=Count('actual_entry_journeys'),
            exits=Count('actual_exit_journeys'),
        )
        .values('station_name', 'station_code', 'entries', 'exits')
        .order_by('-entries', 'station_name')[:9]
    )

    station_crowd = list(
        Ticket.objects.filter(status=Ticket.Status.IN_PROGRESS)
        .values('source_station__station_name', 'source_station__station_code')
        .annotate(riders=Sum('passenger_count'))
        .order_by('-riders')[:6]
    )

    return {
        'cards': {
            'total_passengers': total_passengers,
            'total_tickets': total_tickets,
            'active_journeys': active_journeys,
            'in_transit_passengers': in_transit_passengers,
            'completed_journeys': completed_journeys,
            'todays_revenue': float(todays_revenue),
            'total_revenue': float(total_revenue),
            'total_stations': total_stations,
            'active_gates': active_gates,
            'failed_qr_scans': failed_qr_scans,
        },
        'station_crowd': station_crowd,
        'charts': {
            'labels': [d.strftime('%d %b') for d in labels],
            'daily_bookings': [bookings_by_day.get(d, 0) for d in labels],
            'daily_revenue': [revenue_by_day.get(d, 0.0) for d in labels],
            'daily_entries': [entry_by_day.get(d, 0) for d in labels],
            'daily_exits': [exit_by_day.get(d, 0) for d in labels],
            'ticket_status_labels': [item['status'] for item in ticket_status_counts],
            'ticket_status_values': [item['count'] for item in ticket_status_counts],
            'station_labels': [s['station_code'] for s in station_traffic],
            'station_traffic': [s['entries'] + s['exits'] for s in station_traffic],
        },
        'generated_at': now.isoformat(),
    }
