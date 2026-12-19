"""Configurable automatic fare calculation engine with Return & Promo support."""

from decimal import Decimal, ROUND_HALF_UP
from django.utils import timezone
from fares.models import FareRule, PromoCode
from routes.services import find_shortest_route


class FareCalculationError(ValueError):
    """Raised when fare cannot be calculated for the requested journey."""


def get_active_fare_rule():
    now = timezone.now()
    rule = (
        FareRule.objects.filter(is_active=True, effective_from__lte=now)
        .order_by('-effective_from', '-created_at')
        .first()
    )
    if not rule:
        rule = FareRule.objects.filter(is_active=True).order_by('-effective_from', '-created_at').first()
    return rule


def resolve_promo_code(code: str):
    cleaned = (code or '').strip().upper()
    if not cleaned:
        return None
    now = timezone.now()
    promo = PromoCode.objects.filter(code=cleaned, is_active=True).first()
    if not promo:
        raise FareCalculationError(f"Promo code '{cleaned}' is invalid or inactive.")
    if promo.valid_until and now > promo.valid_until:
        raise FareCalculationError(f"Promo code '{cleaned}' has expired.")
    return promo


def calculate_fare(source_station, destination_station, passenger_count=1, trip_type='SINGLE', promo_code=''):
    try:
        passenger_count = int(passenger_count)
    except (TypeError, ValueError) as exc:
        raise FareCalculationError('Passenger count must be a valid integer.') from exc

    if passenger_count < 1 or passenger_count > 10:
        raise FareCalculationError('Passenger count must be between 1 and 10.')

    trip_type = (trip_type or 'SINGLE').upper().strip()
    if trip_type not in ('SINGLE', 'RETURN'):
        raise FareCalculationError('Trip type must be SINGLE or RETURN.')

    route_result = find_shortest_route(source_station, destination_station)
    if not route_result.is_valid:
        raise FareCalculationError(route_result.error_message)

    rule = get_active_fare_rule()
    if not rule:
        raise FareCalculationError('No active fare rule is configured. Contact an administrator.')

    extra_hops = max(0, route_result.station_hops - 1)
    base_fare = Decimal(rule.minimum_fare)
    hop_charge = Decimal(extra_hops) * Decimal(rule.per_station_rate)
    distance_charge = (route_result.total_distance_km * Decimal(rule.distance_rate)).quantize(
        Decimal('0.01'), rounding=ROUND_HALF_UP
    )
    transfer_charge = Decimal(route_result.transfers_count) * Decimal(rule.transfer_surcharge)

    unit_fare = base_fare + hop_charge + distance_charge + transfer_charge
    if rule.maximum_fare is not None and unit_fare > Decimal(rule.maximum_fare):
        unit_fare = Decimal(rule.maximum_fare)

    unit_fare = unit_fare.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    leg_multiplier = Decimal('2') if trip_type == 'RETURN' else Decimal('1')
    gross_fare = (unit_fare * Decimal(passenger_count) * leg_multiplier).quantize(
        Decimal('0.01'), rounding=ROUND_HALF_UP
    )

    return_discount = Decimal('0.00')
    if trip_type == 'RETURN' and rule.return_discount_percent > 0:
        return_discount = (gross_fare * Decimal(rule.return_discount_percent) / Decimal('100')).quantize(
            Decimal('0.01'), rounding=ROUND_HALF_UP
        )

    after_return = gross_fare - return_discount
    promo_discount = Decimal('0.00')
    promo_obj = resolve_promo_code(promo_code)
    if promo_obj:
        raw_promo = (after_return * Decimal(promo_obj.discount_percent) / Decimal('100')).quantize(
            Decimal('0.01'), rounding=ROUND_HALF_UP
        )
        promo_discount = min(raw_promo, Decimal(promo_obj.max_discount_amount))

    discount_amount = (return_discount + promo_discount).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    total_fare = max(Decimal('1.00'), (gross_fare - discount_amount).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))

    wallet_discount_pct = Decimal(rule.wallet_discount_percent or 0)
    wallet_discount = (total_fare * wallet_discount_pct / Decimal('100')).quantize(
        Decimal('0.01'), rounding=ROUND_HALF_UP
    )
    wallet_payable = max(Decimal('1.00'), (total_fare - wallet_discount).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))

    # Realistic schedule estimates
    estimated_minutes = max(3, route_result.station_hops * 3 + route_result.transfers_count * 4)
    headway_mins = 6
    cur_min = timezone.localtime().minute
    next_train_mins = headway_mins - (cur_min % headway_mins) if (cur_min % headway_mins) != 0 else headway_mins

    return {
        'unit_fare': unit_fare,
        'gross_fare': gross_fare,
        'return_discount': return_discount,
        'promo_discount': promo_discount,
        'discount_amount': discount_amount,
        'promo_code': promo_obj.code if promo_obj else '',
        'total_fare': total_fare,
        'trip_type': trip_type,
        'passenger_count': passenger_count,
        'station_hops': route_result.station_hops,
        'transfers_count': route_result.transfers_count,
        'distance_km': route_result.total_distance_km,
        'route_summary': route_result.route_summary,
        'estimated_minutes': estimated_minutes,
        'next_train_mins': next_train_mins,
        'wallet_discount_percent': wallet_discount_pct,
        'wallet_payable': wallet_payable,
        'fare_rule': rule,
        'route_result': route_result,
        'breakdown': {
            'base_fare': base_fare,
            'extra_hops': extra_hops,
            'hop_charge': hop_charge,
            'distance_charge': distance_charge,
            'transfer_charge': transfer_charge,
            'max_capped': bool(
                rule.maximum_fare is not None
                and (base_fare + hop_charge + distance_charge + transfer_charge) > Decimal(rule.maximum_fare)
            ),
        },
    }
