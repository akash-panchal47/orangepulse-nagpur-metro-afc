"""Route topology and shortest-path connectivity service."""

from dataclasses import dataclass
from decimal import Decimal
import heapq
from routes.models import MetroRoute, RouteStation


@dataclass
class RouteSearchResult:
    is_valid: bool
    path_stations: list
    segments: list
    primary_route: object
    station_hops: int
    transfers_count: int
    total_distance_km: Decimal
    route_summary: str
    error_message: str = ''


def find_shortest_route(source_station, destination_station):
    """
    Find optimal metro path using active MetroRoute & RouteStation topology.
    Minimizes (transfers_count, station_hops, distance).
    Transfers only occur at stations shared across multiple active routes.
    """
    if not source_station or not destination_station:
        return RouteSearchResult(False, [], [], None, 0, 0, Decimal('0.00'), '', 'Source and destination stations are required.')
    if not source_station.is_active or not destination_station.is_active:
        return RouteSearchResult(False, [], [], None, 0, 0, Decimal('0.00'), '', 'Selected station is currently inactive.')
    if source_station.pk == destination_station.pk:
        return RouteSearchResult(False, [], [], None, 0, 0, Decimal('0.00'), '', 'Source and destination stations cannot be the same.')

    active_routes = list(MetroRoute.objects.filter(is_active=True))
    if not active_routes:
        return RouteSearchResult(False, [], [], None, 0, 0, Decimal('0.00'), '', 'No active metro routes are configured.')

    route_map = {r.pk: r for r in active_routes}
    station_map = {source_station.pk: source_station, destination_station.pk: destination_station}

    # Build adjacency per route from consecutive active stations in sequence order
    adj = {}  # (station_id, route_id) -> list of (next_station_id, next_route_id, hop_cost, transfer_cost, dist)
    station_routes = {}  # station_id -> set of route_ids

    for route in active_routes:
        nodes = list(
            RouteStation.objects.filter(route=route, station__is_active=True)
            .select_related('station')
            .order_by('sequence_number')
        )
        for idx, rs in enumerate(nodes):
            station_map[rs.station_id] = rs.station
            station_routes.setdefault(rs.station_id, set()).add(route.pk)
            if idx + 1 < len(nodes):
                nxt = nodes[idx + 1]
                dist = abs(Decimal(nxt.distance_from_origin) - Decimal(rs.distance_from_origin))
                adj.setdefault((rs.station_id, route.pk), []).append((nxt.station_id, route.pk, 1, 0, dist))
                adj.setdefault((nxt.station_id, route.pk), []).append((rs.station_id, route.pk, 1, 0, dist))

    # Allow transfers between routes at shared stations
    for st_id, r_ids in station_routes.items():
        if len(r_ids) > 1:
            r_list = list(r_ids)
            for r1 in r_list:
                for r2 in r_list:
                    if r1 != r2:
                        adj.setdefault((st_id, r1), []).append((st_id, r2, 0, 1, Decimal('0.00')))

    start_routes = station_routes.get(source_station.pk, set())
    if not start_routes or destination_station.pk not in station_routes:
        return RouteSearchResult(
            False, [], [], None, 0, 0, Decimal('0.00'), '',
            'No active metro route connects the selected stations.'
        )

    # Dijkstra: cost = (transfers, hops, distance)
    pq = []
    dist_map = {}
    prev_map = {}

    for r_id in start_routes:
        state = (source_station.pk, r_id)
        cost = (0, 0, Decimal('0.00'))
        dist_map[state] = cost
        heapq.heappush(pq, (cost, state))

    goal_state = None
    while pq:
        cost, state = heapq.heappop(pq)
        if cost > dist_map.get(state, (999999, 999999, Decimal('999999'))):
            continue
        st_id, r_id = state
        if st_id == destination_station.pk:
            goal_state = state
            break

        for nxt_st, nxt_r, hop_c, trans_c, seg_dist in adj.get(state, []):
            nxt_state = (nxt_st, nxt_r)
            nxt_cost = (cost[0] + trans_c, cost[1] + hop_c, cost[2] + seg_dist)
            if nxt_cost < dist_map.get(nxt_state, (999999, 999999, Decimal('999999'))):
                dist_map[nxt_state] = nxt_cost
                prev_map[nxt_state] = state
                heapq.heappush(pq, (nxt_cost, nxt_state))

    if not goal_state:
        return RouteSearchResult(
            False, [], [], None, 0, 0, Decimal('0.00'), '',
            'Selected stations are not connected on active metro lines.'
        )

    # Reconstruct state path
    states = []
    cur = goal_state
    while cur is not None:
        states.append(cur)
        cur = prev_map.get(cur)
    states.reverse()

    path_stations = []
    segments = []
    for st_id, r_id in states:
        st_obj = station_map[st_id]
        r_obj = route_map[r_id]
        if not path_stations or path_stations[-1].pk != st_obj.pk:
            path_stations.append(st_obj)
        if not segments or segments[-1]['route'].pk != r_obj.pk:
            segments.append({'route': r_obj, 'stations': [st_obj]})
        else:
            if segments[-1]['stations'][-1].pk != st_obj.pk:
                segments[-1]['stations'].append(st_obj)

    transfers_count, station_hops, total_distance_km = dist_map[goal_state]
    primary_route = segments[0]['route'] if segments else None

    if len(segments) == 1:
        route_summary = f"{segments[0]['route'].route_name} ({station_hops} stops)"
    else:
        parts = []
        for idx, seg in enumerate(segments):
            if idx == 0:
                parts.append(seg['route'].route_name)
            else:
                interchange = seg['stations'][0].station_name
                parts.append(f"Transfer at {interchange} → {seg['route'].route_name}")
        route_summary = ' | '.join(parts)

    return RouteSearchResult(
        is_valid=True,
        path_stations=path_stations,
        segments=segments,
        primary_route=primary_route,
        station_hops=station_hops,
        transfers_count=transfers_count,
        total_distance_km=total_distance_km.quantize(Decimal('0.01')),
        route_summary=route_summary,
    )


HOP_SECONDS = 40
DWELL_SECONDS = 10


def _sitabuldi_platform_for(route_code, direction):
    if route_code == 'ORANGE':
        return 'Platform 2' if direction == 'DOWN' else 'Platform 1'
    if route_code == 'AQUA':
        return 'Platform 4' if direction == 'DOWN' else 'Platform 3'
    return 'Platform 1' if direction == 'DOWN' else 'Platform 2'


def _build_train_snapshot(route, nodes, direction, offset_seconds, now_ts, train_num):
    """Compute a deterministic real-time train position along ordered RouteStation nodes."""
    ordered = list(nodes) if direction == 'DOWN' else list(reversed(nodes))
    num_segments = len(ordered) - 1
    if num_segments < 1:
        return None

    cycle_seconds = num_segments * HOP_SECONDS
    pos_sec = (now_ts + offset_seconds) % cycle_seconds
    seg_idx = int(pos_sec // HOP_SECONDS)
    seg_elapsed = pos_sec % HOP_SECONDS

    from_node = ordered[seg_idx]
    to_node = ordered[seg_idx + 1]

    if seg_elapsed < DWELL_SECONDS:
        status = 'AT_PLATFORM'
        seg_pct = 0.0
        eta_sec = int(HOP_SECONDS - seg_elapsed)
    else:
        travel_elapsed = seg_elapsed - DWELL_SECONDS
        travel_span = max(1, HOP_SECONDS - DWELL_SECONDS)
        seg_pct = min(100.0, (travel_elapsed / travel_span) * 100.0)
        eta_sec = max(2, int(HOP_SECONDS - seg_elapsed))
        status = 'APPROACHING' if seg_pct >= 75.0 else 'IN_TRANSIT'

    if direction == 'DOWN':
        line_idx = seg_idx + (seg_pct / 100.0)
        overall_pct = (line_idx / num_segments) * 100.0
    else:
        line_idx = (num_segments - seg_idx) - (seg_pct / 100.0)
        overall_pct = (line_idx / num_segments) * 100.0

    prefix = 'ORG' if route.route_code == 'ORANGE' else ('AQU' if route.route_code == 'AQUA' else route.route_code[:3])

    # Precompute ETA in seconds to every upcoming station along this direction
    eta_by_station = {}
    upcoming = []
    for step_offset in range(0, len(ordered) - seg_idx):
        target_rs = ordered[seg_idx + step_offset]
        if step_offset == 0:
            secs_away = 0 if status == 'AT_PLATFORM' else (cycle_seconds - int(seg_elapsed))
        else:
            secs_away = int(((step_offset - 1) * HOP_SECONDS) + (HOP_SECONDS - seg_elapsed))
        eta_by_station[target_rs.station.station_code] = max(0, secs_away)
        if 1 <= step_offset <= 4:
            upcoming.append({
                'station_id': target_rs.station_id,
                'station_name': target_rs.station.station_name,
                'station_code': target_rs.station.station_code,
                'eta_seconds': max(3, secs_away),
                'eta_minutes': max(1, round(secs_away / 60)),
                'is_interchange': target_rs.station.station_code == 'SIT',
            })

    terminus = ordered[-1].station
    return {
        'train_id': f'{prefix}-{train_num}',
        'route_id': route.pk,
        'route_code': route.route_code,
        'route_name': route.route_name,
        'line_color': route.line_color,
        'direction': direction,
        'direction_label': f'Towards {terminus.station_name}',
        'sitabuldi_platform': _sitabuldi_platform_for(route.route_code, direction),
        'terminus_code': terminus.station_code,
        'terminus_name': terminus.station_name,
        'current_station': {
            'station_id': from_node.station_id,
            'station_name': from_node.station.station_name,
            'station_code': from_node.station.station_code,
            'colony_name': from_node.station.colony_name,
            'sequence_number': from_node.sequence_number,
        },
        'next_station': {
            'station_id': to_node.station_id,
            'station_name': to_node.station.station_name,
            'station_code': to_node.station.station_code,
            'colony_name': to_node.station.colony_name,
            'sequence_number': to_node.sequence_number,
        },
        'status': status,
        'status_label': {
            'AT_PLATFORM': 'Boarding at Platform',
            'IN_TRANSIT': 'In Transit',
            'APPROACHING': 'Approaching Station',
        }[status],
        'segment_progress_pct': round(seg_pct, 1),
        'overall_line_progress_pct': round(max(0.0, min(100.0, overall_pct)), 1),
        'eta_next_station_sec': eta_sec,
        'door_side': 'RIGHT' if to_node.station.station_code == 'SIT' else 'LEFT',
        'upcoming_stops': upcoming,
        '_eta_by_station': eta_by_station,
    }


def _strip_internal_train_fields(trains):
    return [{k: v for k, v in t.items() if not k.startswith('_')} for t in trains]


def get_live_nagpur_trains(include_internal=False):
    """Return live simulated trains + real AFC network telemetry for all active metro lines."""
    from django.db.models import Sum
    from django.utils import timezone
    from afc.models import Gate
    from stations.models import Station
    from tickets.models import Ticket

    now = timezone.now()
    now_ts = now.timestamp()

    active_routes = list(MetroRoute.objects.filter(is_active=True).order_by('route_name'))
    routes_payload = []
    trains = []

    for r_idx, route in enumerate(active_routes):
        nodes = list(
            RouteStation.objects.filter(route=route, station__is_active=True)
            .select_related('station')
            .order_by('sequence_number')
        )
        if len(nodes) < 2:
            continue

        routes_payload.append({
            'route_id': route.pk,
            'route_code': route.route_code,
            'route_name': route.route_name,
            'line_color': route.line_color,
            'description': route.description,
            'stations': [
                {
                    'station_id': rs.station_id,
                    'station_name': rs.station.station_name,
                    'station_code': rs.station.station_code,
                    'colony_name': rs.station.colony_name,
                    'sequence_number': rs.sequence_number,
                    'distance_km': float(rs.distance_from_origin),
                    'is_interchange': rs.station.station_code == 'SIT',
                }
                for rs in nodes
            ],
        })

        cycle_sec = (len(nodes) - 1) * HOP_SECONDS
        half_cycle = max(HOP_SECONDS, cycle_sec // 2)
        base_num = 100 if route.route_code == 'ORANGE' else (200 if route.route_code == 'AQUA' else (300 + r_idx * 100))
        base_offset = r_idx * 65

        specs = [
            ('DOWN', base_offset, base_num + 1),
            ('UP', base_offset + 25, base_num + 2),
            ('DOWN', base_offset + half_cycle, base_num + 3),
            ('UP', base_offset + half_cycle + 25, base_num + 4),
        ]
        for direction, offset_sec, num in specs:
            snap = _build_train_snapshot(route, nodes, direction, offset_sec, now_ts, num)
            if snap:
                trains.append(snap)

    in_transit_riders = (
        Ticket.objects.filter(status=Ticket.Status.IN_PROGRESS).aggregate(total=Sum('passenger_count'))['total'] or 0
    )
    active_stations_count = Station.objects.filter(is_active=True).count()
    active_gates_count = Gate.objects.exclude(status=Gate.Status.OUT_OF_SERVICE).count()

    return {
        'server_time': now.isoformat(),
        'server_time_display': timezone.localtime(now).strftime('%I:%M:%S %p'),
        'network': {
            'active_lines': len(routes_payload),
            'active_stations': active_stations_count,
            'active_trains': len(trains),
            'active_gates': active_gates_count,
            'in_transit_riders': in_transit_riders,
        },
        'routes': routes_payload,
        'trains': trains if include_internal else _strip_internal_train_fields(trains),
    }


def _format_eta_label(secs):
    if secs <= 15:
        return 'Arriving / At Platform'
    mins, rem = divmod(int(secs), 60)
    if mins == 0:
        return f'{rem}s'
    return f'{mins}m {rem:02d}s'


def get_station_arrivals(station, live_snapshot=None, route_code=None, direction=None):
    """Return upcoming trains arriving at `station` sorted by soonest ETA."""
    if live_snapshot is None:
        live_snapshot = get_live_nagpur_trains(include_internal=True)

    st_code = station.station_code if hasattr(station, 'station_code') else str(station).upper()
    arrivals = []
    for t in live_snapshot['trains']:
        if route_code and t['route_code'] != route_code:
            continue
        if direction and t['direction'] != direction:
            continue
        eta_map = t.get('_eta_by_station', {})
        if st_code not in eta_map:
            continue
        eta_sec = eta_map[st_code]
        arrivals.append({
            'train_id': t['train_id'],
            'route_code': t['route_code'],
            'route_name': t['route_name'],
            'line_color': t['line_color'],
            'direction': t['direction'],
            'direction_label': t['direction_label'],
            'platform': t['sitabuldi_platform'] if st_code == 'SIT' else ('Platform 1' if t['direction'] == 'DOWN' else 'Platform 2'),
            'eta_seconds': eta_sec,
            'eta_minutes': max(1, round(eta_sec / 60)) if eta_sec > 0 else 0,
            'eta_display': _format_eta_label(eta_sec),
            'current_station_name': t['current_station']['station_name'],
            'status': t['status'],
        })
    arrivals.sort(key=lambda a: a['eta_seconds'])
    return arrivals


def get_sitabuldi_interchange_status():
    """Return authentic 4-platform Sitabuldi Interchange board & active transfer riders."""
    from tickets.models import Ticket

    snapshot = get_live_nagpur_trains(include_internal=True)
    sit_arrivals = get_station_arrivals('SIT', live_snapshot=snapshot)

    platforms = [
        {'platform': 'Platform 1', 'line': 'Orange Line', 'line_code': 'ORANGE', 'color': '#F97316', 'towards': 'Automotive Square (AUT)', 'direction': 'UP', 'trains': []},
        {'platform': 'Platform 2', 'line': 'Orange Line', 'line_code': 'ORANGE', 'color': '#F97316', 'towards': 'Khapri / Airport (KHP)', 'direction': 'DOWN', 'trains': []},
        {'platform': 'Platform 3', 'line': 'Aqua Line', 'line_code': 'AQUA', 'color': '#06B6D4', 'towards': 'Prajapati Nagar (PRJ)', 'direction': 'UP', 'trains': []},
        {'platform': 'Platform 4', 'line': 'Aqua Line', 'line_code': 'AQUA', 'color': '#06B6D4', 'towards': 'Lokmanya Nagar (LOK)', 'direction': 'DOWN', 'trains': []},
    ]
    for p in platforms:
        p['trains'] = [
            a for a in sit_arrivals if a['route_code'] == p['line_code'] and a['direction'] == p['direction']
        ][:2]

    # Active IN_PROGRESS tickets requiring Sitabuldi interchange
    transfer_tickets = []
    in_prog = (
        Ticket.objects.filter(status=Ticket.Status.IN_PROGRESS)
        .select_related('source_station', 'destination_station', 'passenger')
        .order_by('-updated_at')[:20]
    )
    for t in in_prog:
        res = find_shortest_route(t.source_station, t.destination_station)
        if res.is_valid and res.transfers_count > 0:
            transfer_tickets.append({
                'ticket_reference': t.ticket_reference,
                'passenger': t.passenger_display_name,
                'from_code': t.source_station.station_code,
                'to_code': t.destination_station.station_code,
                'route_summary': t.route_summary,
                'pax': t.passenger_count,
            })

    return {
        'server_time_display': snapshot['server_time_display'],
        'platforms': platforms,
        'transfer_riders': transfer_tickets,
        'transfer_count': sum(x['pax'] for x in transfer_tickets),
    }


def get_stations_with_lines_data():
    """Return active stations enriched with route line codes & colors for the line-aware picker."""
    from stations.models import Station

    stations = (
        Station.objects.filter(is_active=True)
        .prefetch_related('route_memberships__route')
        .order_by('station_name')
    )
    items = []
    for st in stations:
        lines = []
        for rm in st.route_memberships.all():
            if rm.route.is_active:
                lines.append({
                    'code': rm.route.route_code,
                    'name': rm.route.route_name,
                    'color': rm.route.line_color,
                    'seq': rm.sequence_number,
                })
        items.append({
            'id': st.station_id,
            'name': st.station_name,
            'code': st.station_code,
            'colony': st.colony_name,
            'is_interchange': len(lines) > 1 or st.station_code == 'SIT',
            'lines': lines,
        })
    return items


def _direction_for_segment(route, first_station, second_station):
    nodes = list(RouteStation.objects.filter(route=route).order_by('sequence_number').values_list('station_id', flat=True))
    try:
        i1 = nodes.index(first_station.pk)
        i2 = nodes.index(second_station.pk)
        return 'DOWN' if i2 > i1 else 'UP'
    except ValueError:
        return None


def _platform_number_for(station, route, direction):
    if station.station_code == 'SIT':
        return _sitabuldi_platform_for(route.route_code, direction)
    return 'Platform 1' if direction == 'DOWN' else 'Platform 2'


def _terminus_label_for(route, direction):
    nodes = list(RouteStation.objects.filter(route=route, station__is_active=True).select_related('station').order_by('sequence_number'))
    if not nodes:
        return route.route_name
    terminus = nodes[-1].station if direction == 'DOWN' else nodes[0].station
    return f'Towards {terminus.station_name}'


def get_ticket_platform_info(ticket):
    """Compute exact boarding platform, direction, line color & Sitabuldi transfer platform for a ticket."""
    is_return_leg = ticket.trip_type == 'RETURN' and ticket.completed_legs == 1
    leg_origin = ticket.destination_station if is_return_leg else ticket.source_station
    leg_dest = ticket.source_station if is_return_leg else ticket.destination_station
    route_res = find_shortest_route(leg_origin, leg_dest)

    info = {
        'boarding_station_code': leg_origin.station_code,
        'boarding_platform': 'Platform 1',
        'boarding_line': ticket.route.route_name if ticket.route else 'Nagpur Metro',
        'boarding_line_code': ticket.route.route_code if ticket.route else 'ORANGE',
        'boarding_color': ticket.route.line_color if ticket.route else '#F97316',
        'boarding_direction': f'Towards {leg_dest.station_name}',
        'exit_platform': 'Platform 1',
        'has_transfer': False,
        'transfer_station': None,
        'transfer_platform': None,
        'transfer_line': None,
        'transfer_color': None,
        'transfer_direction': None,
    }
    if not route_res.is_valid or not route_res.segments:
        return info

    seg0 = route_res.segments[0]
    r0 = seg0['route']
    dir0 = 'DOWN'
    if len(seg0['stations']) >= 2:
        dir0 = _direction_for_segment(r0, seg0['stations'][0], seg0['stations'][1]) or 'DOWN'

    info['boarding_platform'] = _platform_number_for(leg_origin, r0, dir0)
    info['boarding_line'] = r0.route_name
    info['boarding_line_code'] = r0.route_code
    info['boarding_color'] = r0.line_color
    info['boarding_direction'] = _terminus_label_for(r0, dir0)

    last_seg = route_res.segments[-1]
    r_last = last_seg['route']
    dir_last = dir0
    if len(last_seg['stations']) >= 2:
        dir_last = _direction_for_segment(r_last, last_seg['stations'][0], last_seg['stations'][1]) or 'DOWN'
    info['exit_platform'] = _platform_number_for(leg_dest, r_last, dir_last)

    if len(route_res.segments) > 1 and route_res.segments[1]['stations']:
        seg1 = route_res.segments[1]
        r1 = seg1['route']
        inter_st = seg1['stations'][0]
        dir1 = 'DOWN'
        if len(seg1['stations']) >= 2:
            dir1 = _direction_for_segment(r1, seg1['stations'][0], seg1['stations'][1]) or 'DOWN'
        info['has_transfer'] = True
        info['transfer_station'] = inter_st.station_name
        info['transfer_platform'] = _platform_number_for(inter_st, r1, dir1)
        info['transfer_line'] = r1.route_name
        info['transfer_color'] = r1.line_color
        info['transfer_direction'] = _terminus_label_for(r1, dir1)

    return info


def get_ticket_live_journey(ticket):
    """Build passenger-centric live route progress, next trains & Sitabuldi transfer telemetry."""
    from django.utils import timezone

    is_return_leg = ticket.trip_type == 'RETURN' and ticket.completed_legs == 1
    leg_origin = ticket.destination_station if is_return_leg else ticket.source_station
    leg_dest = ticket.source_station if is_return_leg else ticket.destination_station

    route_res = find_shortest_route(leg_origin, leg_dest)
    journey = getattr(ticket, 'journey', None)
    now = timezone.now()

    stops = []
    interchange_station = None
    first_leg_dir = None
    second_leg_dir = None
    first_route = route_res.primary_route if route_res.is_valid else None
    second_route = None

    if route_res.is_valid:
        if route_res.segments and len(route_res.segments[0]['stations']) >= 2:
            first_leg_dir = _direction_for_segment(
                route_res.segments[0]['route'],
                route_res.segments[0]['stations'][0],
                route_res.segments[0]['stations'][1],
            )
        if len(route_res.segments) > 1:
            second_route = route_res.segments[1]['route']
            if len(route_res.segments[1]['stations']) >= 2:
                second_leg_dir = _direction_for_segment(
                    second_route,
                    route_res.segments[1]['stations'][0],
                    route_res.segments[1]['stations'][1],
                )

        seg_lookup = {}
        for seg_idx, seg in enumerate(route_res.segments):
            if seg_idx > 0 and seg['stations']:
                interchange_station = {
                    'station_name': seg['stations'][0].station_name,
                    'station_code': seg['stations'][0].station_code,
                    'from_route': route_res.segments[0]['route'].route_name,
                    'from_color': route_res.segments[0]['route'].line_color,
                    'to_route': seg['route'].route_name,
                    'to_route_code': seg['route'].route_code,
                    'to_color': seg['route'].line_color,
                    'to_platform': _sitabuldi_platform_for(seg['route'].route_code, second_leg_dir or 'DOWN'),
                    'walk_minutes': 2,
                }
            for st in seg['stations']:
                seg_lookup.setdefault(st.pk, seg['route'])

        total_stops = len(route_res.path_stations)
        if ticket.status == 'COMPLETED':
            progress_pct = 100.0
            current_idx = total_stops - 1
        elif ticket.status == 'IN_PROGRESS':
            entry_ts = (
                journey.return_entry_timestamp
                if (is_return_leg and journey and journey.return_entry_timestamp)
                else (journey.entry_timestamp if journey and journey.entry_timestamp else now)
            )
            elapsed_sec = max(5, (now - entry_ts).total_seconds())
            expected_sec = max(60, (total_stops - 1) * HOP_SECONDS)
            ratio = min(0.92, elapsed_sec / expected_sec)
            progress_pct = round(max(8.0, ratio * 100.0), 1)
            current_idx = min(total_stops - 2, max(0, int(ratio * (total_stops - 1))))
        else:
            progress_pct = 0.0
            current_idx = 0

        for idx, st in enumerate(route_res.path_stations):
            r_obj = seg_lookup.get(st.pk) or route_res.primary_route
            if ticket.status == 'COMPLETED':
                st_state = 'done'
            elif ticket.status == 'IN_PROGRESS':
                if idx < current_idx:
                    st_state = 'done'
                elif idx == current_idx:
                    st_state = 'current'
                else:
                    st_state = 'upcoming'
            else:
                st_state = 'current' if idx == 0 else 'upcoming'

            stops.append({
                'index': idx,
                'station_id': st.pk,
                'station_name': st.station_name,
                'station_code': st.station_code,
                'colony_name': st.colony_name,
                'route_code': r_obj.route_code if r_obj else '',
                'route_name': r_obj.route_name if r_obj else '',
                'line_color': r_obj.line_color if r_obj else '#F97316',
                'is_interchange': bool(interchange_station and st.station_code == interchange_station['station_code']),
                'state': st_state,
            })
    else:
        progress_pct = 100.0 if ticket.status == 'COMPLETED' else 0.0
        current_idx = 0

    current_stop = stops[current_idx] if stops else None
    next_stop = stops[current_idx + 1] if stops and (current_idx + 1) < len(stops) else None
    stops_remaining = max(0, (len(stops) - 1) - current_idx) if stops else ticket.station_hops

    live_snapshot = get_live_nagpur_trains(include_internal=True)
    boarding_arrivals = get_station_arrivals(
        leg_origin,
        live_snapshot=live_snapshot,
        route_code=first_route.route_code if first_route else None,
        direction=first_leg_dir,
    )[:2]

    eta_interchange_min = None
    if interchange_station and stops:
        inter_idx = next((s['index'] for s in stops if s['station_code'] == interchange_station['station_code']), None)
        if inter_idx is not None and inter_idx >= current_idx:
            inter_hops = inter_idx - current_idx
            eta_interchange_min = max(1, round((inter_hops * HOP_SECONDS) / 60)) if inter_hops > 0 else 0
        if second_route:
            conn_trains = get_station_arrivals(
                interchange_station['station_code'],
                live_snapshot=live_snapshot,
                route_code=second_route.route_code,
                direction=second_leg_dir,
            )[:2]
            interchange_station['connecting_trains'] = conn_trains

    if ticket.status == 'BOOKED':
        next_tr_text = f"Next train in {boarding_arrivals[0]['eta_display']}" if boarding_arrivals else "Trains running every ~10 min"
        headline = f'Ready to Board at {leg_origin.station_name} ({leg_origin.station_code})'
        subtext = f'{next_tr_text} • Towards {leg_dest.station_name} ({ticket.station_hops} stops)'
    elif ticket.status == 'READY_FOR_RETURN':
        headline = f'Ready for Return Leg (Aana) from {leg_origin.station_name}'
        subtext = f'Scan QR at {leg_origin.station_code} Entry Gate to return to {leg_dest.station_name}'
    elif ticket.status == 'IN_PROGRESS':
        headline = f'In Transit → {leg_dest.station_name} ({leg_dest.station_code})'
        if interchange_station and eta_interchange_min is not None and eta_interchange_min > 0:
            subtext = f'Near {current_stop["station_name"]} • Sitabuldi Interchange in ~{eta_interchange_min} min (Change to {interchange_station["to_platform"]})'
        elif next_stop:
            subtext = f'Near {current_stop["station_name"]} • Next: {next_stop["station_name"]} • {stops_remaining} stop(s) left'
        else:
            subtext = f'Approaching destination {leg_dest.station_name}'
    elif ticket.status == 'COMPLETED':
        headline = f'Journey Completed at {leg_dest.station_name}'
        subtext = 'Thank you for riding Nagpur Metro with OrangePulse AFC'
    else:
        headline = f'Ticket Status: {ticket.get_status_display()}'
        subtext = f'{leg_origin.station_name} → {leg_dest.station_name}'

    primary_route_code = first_route.route_code if first_route else None
    matching_trains = _strip_internal_train_fields(
        [t for t in live_snapshot['trains'] if t['route_code'] == primary_route_code]
        if primary_route_code
        else live_snapshot['trains'][:2]
    )

    return {
        'ticket_reference': ticket.ticket_reference,
        'status': ticket.status,
        'status_display': ticket.get_status_display(),
        'trip_type': ticket.trip_type,
        'completed_legs': ticket.completed_legs,
        'total_legs': ticket.total_legs,
        'origin': {
            'station_name': leg_origin.station_name,
            'station_code': leg_origin.station_code,
            'colony_name': leg_origin.colony_name,
        },
        'destination': {
            'station_name': leg_dest.station_name,
            'station_code': leg_dest.station_code,
            'colony_name': leg_dest.colony_name,
        },
        'interchange': interchange_station,
        'platform_info': get_ticket_platform_info(ticket),
        'eta_interchange_min': eta_interchange_min,
        'boarding_arrivals': boarding_arrivals,
        'progress_pct': progress_pct,
        'current_stop_index': current_idx,
        'current_station': current_stop,
        'next_station': next_stop,
        'stops_remaining': stops_remaining,
        'eta_destination_min': max(1, round((stops_remaining * HOP_SECONDS) / 60)) if stops_remaining else 0,
        'headline': headline,
        'subtext': subtext,
        'stops': stops,
        'matching_trains': matching_trains,
        'server_time_display': live_snapshot['server_time_display'],
    }
