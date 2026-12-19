"""Web views for passenger journey history."""

from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import render
from journeys.models import Journey


@login_required
def journey_history_view(request):
    qs = (
        Journey.objects.filter(ticket__passenger=request.user)
        .select_related(
            'ticket',
            'booked_source',
            'booked_destination',
            'actual_entry_station',
            'actual_exit_station',
        )
        .order_by('-created_at')
    )
    status_filter = request.GET.get('status', '').strip().upper()
    if status_filter:
        qs = qs.filter(status=status_filter)
    q = request.GET.get('q', '').strip()
    if q:
        qs = qs.filter(
            Q(ticket__ticket_reference__icontains=q)
            | Q(booked_source__station_name__icontains=q)
            | Q(booked_destination__station_name__icontains=q)
        )

    paginator = Paginator(qs, 12)
    page_obj = paginator.get_page(request.GET.get('page'))
    return render(
        request,
        'passenger/journey_history.html',
        {
            'page_obj': page_obj,
            'status_filter': status_filter,
            'q': q,
            'status_choices': Journey.Status.choices,
        },
    )
