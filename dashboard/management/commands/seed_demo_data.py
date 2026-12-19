"""Management command to seed authentic Nagpur Metro (Maha Metro) network data."""

from datetime import timedelta
from decimal import Decimal
import os
from django.core.management.base import BaseCommand
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from accounts.models import CustomUser, PassengerProfile
from afc.models import Gate, GateCommand, GateTransaction
from afc.services import issue_gate_command, validate_entry_scan, validate_exit_scan
from fares.models import FareRule, PromoCode
from journeys.models import Journey
from payments.models import Payment
from payments.services import confirm_demo_payment, create_demo_payment, get_or_create_wallet, topup_wallet
from routes.models import MetroRoute, RouteStation
from stations.models import Station
from stations.services import ensure_default_gates_for_station
from tickets.models import QRToken, Ticket
from tickets.services import book_ticket


ORANGE_STATIONS = [
    ('Automotive Square', 'AUT', 'Kamptee Road / Automotive Chowk', 'Nagpur Urban', 'Nagpur', 'Kamptee Road, North Nagpur, Maharashtra', True, Decimal('0.00'), 'Northern terminal of Nagpur Metro Orange Line serving Kamptee Road.'),
    ('Nari Road', 'NAR', 'Nari Village / Jaripatka', 'Nagpur Urban', 'Nagpur', 'Nari Road, Jaripatka, Nagpur, Maharashtra', False, Decimal('1.15'), 'Elevated station serving Nari Road and Jaripatka residential zones.'),
    ('Indora Square', 'IND', 'Indora / Bezonbagh', 'Nagpur Urban', 'Nagpur', 'Indora Square, Kamptee Road, Nagpur, Maharashtra', False, Decimal('2.30'), 'Busy commercial crossing in North Nagpur.'),
    ('Kadbi Square', 'KAD', 'Kadbi Chowk / Gaddigodam North', 'Nagpur Urban', 'Nagpur', 'Kadbi Square, Kamptee Road, Nagpur, Maharashtra', False, Decimal('3.45'), 'Connects Kadbi Chowk markets and Sadar northern approaches.'),
    ('Gaddi Godam Square', 'GAD', 'Gaddi Godam / Sadar East', 'Nagpur Urban', 'Nagpur', 'Gaddi Godam Square, Sadar, Nagpur, Maharashtra', False, Decimal('4.60'), 'Sadar & Mohan Nagar transit access node.'),
    ('Kasturchand Park', 'KPK', 'Mohan Nagar & KP Ground', 'Nagpur Urban', 'Nagpur', 'Kasturchand Park, Civil Lines, Nagpur, Maharashtra', True, Decimal('5.75'), 'Heritage parade ground and Civil Lines eastern gateway.'),
    ('Zero Mile Freedom Park', 'ZML', 'Civil Lines / Zero Mile', 'Nagpur Urban', 'Nagpur', 'Zero Mile Freedom Park, Civil Lines, Nagpur, Maharashtra', True, Decimal('6.80'), 'Iconic geographic center of India and Freedom Park plaza.'),
    ('Sitabuldi', 'SIT', 'Sitabuldi Central Interchange', 'Nagpur Urban', 'Nagpur', 'Sitabuldi Main Market, Central Nagpur, Maharashtra', True, Decimal('7.95'), 'Primary multi-level interchange connecting Orange Line & Aqua Line.'),
    ('Congress Nagar', 'CNG', 'Dhantoli / Congress Nagar', 'Nagpur Urban', 'Nagpur', 'Congress Nagar, Dhantoli, Nagpur, Maharashtra', False, Decimal('9.10'), 'Medical hub and Ajni railway foot-over-bridge connector.'),
    ('Rahate Colony', 'RHT', 'Rahate Colony / Wardha Road', 'Nagpur Urban', 'Nagpur', 'Rahate Colony, Wardha Road, Nagpur, Maharashtra', False, Decimal('10.25'), 'Residential & institutional zone along Wardha Road.'),
    ('Ajni Square', 'AJN', 'Ajni / Laxmi Nagar East', 'Nagpur Urban', 'Nagpur', 'Ajni Square, Wardha Road, Nagpur, Maharashtra', True, Decimal('11.40'), 'Major Wardha Road junction serving Laxmi Nagar and Ajni.'),
    ('Chhatrapati Square', 'CHS', 'Chhatrapati Nagar / Pratap Nagar', 'Nagpur Urban', 'Nagpur', 'Chhatrapati Square, Ring Road, Nagpur, Maharashtra', False, Decimal('12.60'), 'Ring Road & Wardha Road interchange hub.'),
    ('Jaiprakash Nagar', 'JPN', 'Somalwada / Khamla', 'Nagpur Urban', 'Nagpur', 'Jaiprakash Nagar, Wardha Road, Nagpur, Maharashtra', False, Decimal('13.75'), 'Serves Khamla, Somalwada, and Vivekanand Nagar.'),
    ('Ujjwal Nagar', 'UJN', 'Sonegaon / Ujjwal Nagar', 'Nagpur Urban', 'Nagpur', 'Ujjwal Nagar, Wardha Road, Nagpur, Maharashtra', False, Decimal('14.90'), 'Southern residential stretch approaching Nagpur Airport.'),
    ('Airport', 'AIR', 'Dr. Babasaheb Ambedkar Airport', 'Nagpur Rural', 'Nagpur', 'Sonegaon Airport Road, Nagpur, Maharashtra', True, Decimal('16.10'), 'Direct rapid transit link to Nagpur International Airport.'),
    ('Airport South', 'APS', 'MIHAN Wardha Road Enclave', 'Nagpur Rural', 'Nagpur', 'Airport South, Wardha Road, Nagpur, Maharashtra', False, Decimal('17.25'), 'Serves southern airport logistics & MIHAN entry.'),
    ('New Airport', 'NAP', 'MIHAN SEZ Gateway', 'Hingna', 'Nagpur', 'New Airport Station, MIHAN, Nagpur, Maharashtra', False, Decimal('18.45'), 'Connects MIHAN SEZ corporate campuses and AIIMS corridor.'),
    ('Khapri', 'KHP', 'Khapri / MIHAN Terminal', 'Hingna', 'Nagpur', 'Khapri Metro Terminal, Wardha Road, Nagpur, Maharashtra', True, Decimal('19.65'), 'Southern terminal with multi-modal Indian Railways & MIHAN access.'),
]

AQUA_STATIONS = [
    ('Prajapati Nagar', 'PRJ', 'Pardi / East Nagpur Terminal', 'Nagpur Urban', 'Nagpur', 'Prajapati Nagar, Bhandara Road, Nagpur, Maharashtra', True, Decimal('0.00'), 'Eastern terminal of Nagpur Metro Aqua Line serving Pardi.'),
    ('Vaishno Devi Square', 'VSD', 'Bhandara Road / Kalamna', 'Nagpur Urban', 'Nagpur', 'Vaishno Devi Square, Bhandara Road, Nagpur, Maharashtra', False, Decimal('1.10'), 'Serves Kalamna market and East Nagpur colonies.'),
    ('Ambedkar Square', 'AMB', 'Lakadganj / Central Ave East', 'Nagpur Urban', 'Nagpur', 'Ambedkar Square, Central Avenue, Nagpur, Maharashtra', False, Decimal('2.15'), 'Lakadganj commercial & timber market corridor.'),
    ('Telephone Exchange', 'TEL', 'Queta Colony / Garoba Maidan', 'Nagpur Urban', 'Nagpur', 'Telephone Exchange Square, Central Ave, Nagpur, Maharashtra', False, Decimal('3.20'), 'Central Avenue residential and wholesale transit hub.'),
    ('Chitar Oli Square', 'CHT', 'Gandhibagh / Itwari South', 'Nagpur Urban', 'Nagpur', 'Chitar Oli Square, Central Avenue, Nagpur, Maharashtra', False, Decimal('4.25'), 'Historic Gandhibagh and Itwari commercial center.'),
    ('Agrasen Square', 'AGS', 'Gandhi Gate / Mahal', 'Nagpur Urban', 'Nagpur', 'Agrasen Square, Central Avenue, Nagpur, Maharashtra', False, Decimal('5.20'), 'Connects Mahal heritage zone and central markets.'),
    ('Dosar Vaisya Square', 'DVS', 'Mominpura / Central Avenue', 'Nagpur Urban', 'Nagpur', 'Dosar Vaisya Square, Central Ave, Nagpur, Maharashtra', False, Decimal('6.15'), 'Central Avenue node near Mayo Hospital.'),
    ('Nagpur Railway Station', 'NRS', 'Station Road / Santra Market', 'Nagpur Urban', 'Nagpur', 'Nagpur Junction Railway Station, Nagpur, Maharashtra', True, Decimal('7.10'), 'Direct skywalk interchange to Nagpur Junction Indian Railways.'),
    ('Cotton Market', 'CTM', 'Cotton Market / Ghat Road', 'Nagpur Urban', 'Nagpur', 'Cotton Market Square, Nagpur, Maharashtra', False, Decimal('8.05'), 'Serves Cotton Market, Santra Market, and Tekdi Road.'),
    ('Sitabuldi', 'SIT', 'Sitabuldi Central Interchange', 'Nagpur Urban', 'Nagpur', 'Sitabuldi Main Market, Central Nagpur, Maharashtra', True, Decimal('9.15'), 'Primary multi-level interchange connecting Orange Line & Aqua Line.'),
    ('Jhansi Rani Square', 'JRS', 'Sitabuldi West / Variety Square', 'Nagpur Urban', 'Nagpur', 'Jhansi Rani Square, Sitabuldi, Nagpur, Maharashtra', True, Decimal('10.15'), 'Heart of Sitabuldi shopping and Mor Bhavan bus terminal.'),
    ('Institute of Engineers', 'IOE', 'North Ambazari Road', 'Nagpur Urban', 'Nagpur', 'North Ambazari Road, Ramdaspeth, Nagpur, Maharashtra', False, Decimal('11.15'), 'Educational & cultural hub along North Ambazari Road.'),
    ('Shankar Nagar Square', 'SHN', 'Shankar Nagar / Ramdaspeth', 'Nagpur Urban', 'Nagpur', 'Shankar Nagar Square, West High Court Rd, Nagpur, Maharashtra', False, Decimal('12.15'), 'Serves Shankar Nagar, Bajaj Nagar, and Ramdaspeth.'),
    ('LAD Square', 'LAD', 'Shivaji Nagar / Gokulpeth', 'Nagpur Urban', 'Nagpur', 'LAD Square, Dharampeth, Nagpur, Maharashtra', True, Decimal('13.15'), 'Busy student & shopping district in West Nagpur.'),
    ('Dharampeth College', 'DHC', 'Dharampeth / Ambazari Lake', 'Nagpur Urban', 'Nagpur', 'Ambazari Lake Road, Dharampeth, Nagpur, Maharashtra', False, Decimal('14.15'), 'Scenic Ambazari Lakefront & VNIT academic corridor.'),
    ('Subhash Nagar', 'SUB', 'Subhash Nagar / Trimurti Nagar', 'Nagpur Urban', 'Nagpur', 'Subhash Nagar, Hingna Road, Nagpur, Maharashtra', True, Decimal('15.20'), 'Major West Nagpur residential & IT Park gateway.'),
    ('Rachana Ring Road', 'RRR', 'Vasudev Nagar East / Hingna Rd', 'Nagpur Urban', 'Nagpur', 'Rachana Ring Road Junction, Hingna Rd, Nagpur, Maharashtra', False, Decimal('16.10'), 'Connects West Ring Road and Jaitala approaches.'),
    ('Vasudev Nagar', 'VDN', 'Jaitala / Hingna Road', 'Nagpur Urban', 'Nagpur', 'Vasudev Nagar, Hingna Road, Nagpur, Maharashtra', False, Decimal('17.00'), 'Serves Vasudev Nagar & Hingna industrial belt.'),
    ('Bansi Nagar', 'BNS', 'MIDC Hingna Gate', 'Hingna', 'Nagpur', 'Bansi Nagar, Hingna Road, Nagpur, Maharashtra', False, Decimal('17.85'), 'Hingna MIDC workforce and engineering college stop.'),
    ('Lokmanya Nagar', 'LOK', 'Hingna / Lokmanya Nagar Terminal', 'Hingna', 'Nagpur', 'Lokmanya Nagar, Hingna, Nagpur, Maharashtra', True, Decimal('18.55'), 'Western terminal of Aqua Line serving Hingna & Wanadongri.'),
]


class Command(BaseCommand):
    help = 'Seed authentic Nagpur Metro (Orange & Aqua Line) stations, routes, fare rules, gates, and demo accounts.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--reset-nagpur',
            action='store_true',
            help='Safely deactivate or remove non-Nagpur legacy demo stations and routes before seeding.',
        )

    def _upsert_station(self, name, code, colony, taluka, district, loc, popular, desc):
        st = Station.objects.filter(Q(station_code=code) | Q(station_name__iexact=name)).first()
        if not st:
            return Station.objects.create(
                station_code=code,
                station_name=name,
                colony_name=colony,
                taluka=taluka,
                district=district,
                location=loc,
                is_active=True,
                is_popular=popular,
                description=desc,
            )
        st.station_code = code
        st.station_name = name
        st.colony_name = colony
        st.taluka = taluka
        st.district = district
        st.location = loc
        st.is_active = True
        st.is_popular = popular
        st.description = desc
        st.save()
        return st

    def _cleanup_legacy_non_nagpur(self, valid_codes):
        legacy_routes = MetroRoute.objects.exclude(route_code__in=['ORANGE', 'AQUA'])
        for route in legacy_routes:
            if not route.tickets.exists():
                route.route_stations.all().delete()
                route.delete()
            else:
                route.is_active = False
                route.save(update_fields=['is_active', 'updated_at'])

        legacy_stations = Station.objects.exclude(station_code__in=valid_codes)
        for st in legacy_stations:
            has_refs = (
                st.tickets_from.exists()
                or st.tickets_to.exists()
                or st.booked_source_journeys.exists()
                or st.booked_destination_journeys.exists()
                or st.actual_entry_journeys.exists()
                or st.actual_exit_journeys.exists()
                or st.gate_transactions.exists()
                or st.route_memberships.exists()
            )
            if not has_refs:
                st.gates.all().delete()
                st.delete()
            else:
                st.is_active = False
                st.is_popular = False
                st.save(update_fields=['is_active', 'is_popular', 'updated_at'])

    @transaction.atomic
    def handle(self, *args, **options):
        self.stdout.write(self.style.NOTICE('Seeding OrangePulse AFC — Nagpur Metro (Orange & Aqua Lines)...'))

        valid_codes = {row[1] for row in ORANGE_STATIONS} | {row[1] for row in AQUA_STATIONS}
        if options.get('reset_nagpur'):
            self._cleanup_legacy_non_nagpur(valid_codes)

        # 1. Seed all 37 unique Nagpur Metro stations
        station_objs = {}
        for name, code, colony, taluka, district, loc, popular, _dist, desc in ORANGE_STATIONS + AQUA_STATIONS:
            if code not in station_objs:
                station_objs[code] = self._upsert_station(
                    name, code, colony, taluka, district, loc, popular, desc
                )

        # 2. Seed Orange & Aqua MetroRoutes
        orange_line, _ = MetroRoute.objects.update_or_create(
            route_code='ORANGE',
            defaults={
                'route_name': 'Orange Line (North-South)',
                'line_color': '#F97316',
                'description': 'Automotive Square ↔ Sitabuldi Interchange ↔ Nagpur Airport ↔ Khapri (MIHAN)',
                'is_active': True,
            },
        )
        aqua_line, _ = MetroRoute.objects.update_or_create(
            route_code='AQUA',
            defaults={
                'route_name': 'Aqua Line (East-West)',
                'line_color': '#06B6D4',
                'description': 'Prajapati Nagar ↔ Nagpur Railway Station ↔ Sitabuldi Interchange ↔ Lokmanya Nagar',
                'is_active': True,
            },
        )

        # Rebuild RouteStation topology cleanly so sequence & distances stay accurate
        RouteStation.objects.filter(route=orange_line).delete()
        for idx, (_name, code, _col, _tal, _dist_name, _loc, _pop, dist_km, _desc) in enumerate(ORANGE_STATIONS, start=1):
            RouteStation.objects.create(
                route=orange_line,
                station=station_objs[code],
                sequence_number=idx,
                distance_from_origin=dist_km,
            )

        RouteStation.objects.filter(route=aqua_line).delete()
        for idx, (_name, code, _col, _tal, _dist_name, _loc, _pop, dist_km, _desc) in enumerate(AQUA_STATIONS, start=1):
            RouteStation.objects.create(
                route=aqua_line,
                station=station_objs[code],
                sequence_number=idx,
                distance_from_origin=dist_km,
            )

        # 3. Active FareRule & Nagpur Promo Codes
        if not FareRule.objects.filter(is_active=True).exists():
            FareRule.objects.create(
                name='Nagpur Metro Maha Card & QR Standard Fare',
                minimum_fare=Decimal('10.00'),
                per_station_rate=Decimal('5.00'),
                distance_rate=Decimal('0.00'),
                maximum_fare=Decimal('50.00'),
                transfer_surcharge=Decimal('0.00'),
                return_discount_percent=Decimal('10.00'),
                wallet_discount_percent=Decimal('10.00'),
                max_journey_minutes=180,
                overstay_penalty_per_hour=Decimal('10.00'),
                effective_from=timezone.now() - timedelta(days=30),
                is_active=True,
            )

        PromoCode.objects.update_or_create(
            code='NAGPUR10',
            defaults={
                'description': 'Nagpur Metro Digital QR Launch Offer (10% off up to ₹50)',
                'discount_percent': Decimal('10.00'),
                'max_discount_amount': Decimal('50.00'),
                'is_active': True,
            },
        )
        PromoCode.objects.get_or_create(
            code='MAHA10',
            defaults={
                'description': 'Maha Metro Commuter Offer (10% off up to ₹50)',
                'discount_percent': Decimal('10.00'),
                'max_discount_amount': Decimal('50.00'),
                'is_active': True,
            },
        )

        # 4. Provision Default AFC Gates for every Nagpur station
        for st in station_objs.values():
            ensure_default_gates_for_station(st)

        # 5. Demo Accounts (aligned with Nagpur stations)
        demo_pass = os.getenv('DEMO_PASSENGER_PASSWORD', 'MetroPass@2026')
        demo_admin = os.getenv('DEMO_ADMIN_PASSWORD', 'MetroAdmin@2026')
        demo_op = os.getenv('DEMO_OPERATOR_PASSWORD', 'MetroOp@2026')

        passenger, created_p = CustomUser.objects.get_or_create(
            username='passenger_demo',
            defaults={
                'email': 'aarav.deshmukh@orangepulse.local',
                'first_name': 'Aarav',
                'last_name': 'Deshmukh',
                'role': CustomUser.Role.PASSENGER,
                'phone': '+91 98230 11223',
            },
        )
        sync_pw = bool(options.get('reset_nagpur'))
        if created_p or sync_pw:
            passenger.role = CustomUser.Role.PASSENGER
            passenger.is_active = True
            passenger.set_password(demo_pass)
            passenger.save()
        PassengerProfile.objects.get_or_create(
            user=passenger,
            defaults={
                'full_name': 'Aarav Deshmukh',
                'phone': '+91 98230 11223',
                'address': 'Dharampeth, Nagpur, Maharashtra',
            },
        )
        demo_wallet = get_or_create_wallet(passenger)
        if demo_wallet.balance == Decimal('0.00') and not demo_wallet.transactions.exists():
            topup_wallet(passenger, Decimal('500.00'))

        admin_user, created_a = CustomUser.objects.get_or_create(
            username='admin_demo',
            defaults={
                'email': 'admin@orangepulse.local',
                'first_name': 'Priya',
                'last_name': 'Kulkarni',
                'role': CustomUser.Role.ADMIN,
                'is_staff': True,
                'is_superuser': True,
                'phone': '+91 98230 99001',
            },
        )
        if created_a or sync_pw:
            admin_user.role = CustomUser.Role.ADMIN
            admin_user.is_active = True
            admin_user.is_staff = True
            admin_user.is_superuser = True
            admin_user.set_password(demo_admin)
            admin_user.save()

        op_sub, created_osub = CustomUser.objects.get_or_create(
            username='operator_sub',
            defaults={
                'email': 'op.sub@orangepulse.local',
                'first_name': 'Rohan',
                'last_name': 'Bhosale',
                'role': CustomUser.Role.AFC_OPERATOR,
                'assigned_station': station_objs['SUB'],
                'phone': '+91 98230 55001',
            },
        )
        if created_osub or sync_pw:
            op_sub.role = CustomUser.Role.AFC_OPERATOR
            op_sub.is_active = True
            op_sub.assigned_station = station_objs['SUB']
            op_sub.set_password(demo_op)
            op_sub.save()
        elif op_sub.assigned_station_id != station_objs['SUB'].pk:
            op_sub.assigned_station = station_objs['SUB']
            op_sub.save(update_fields=['assigned_station', 'updated_at'])

        op_sit, created_osit = CustomUser.objects.get_or_create(
            username='operator_sit',
            defaults={
                'email': 'op.sit@orangepulse.local',
                'first_name': 'Sneha',
                'last_name': 'Joshi',
                'role': CustomUser.Role.AFC_OPERATOR,
                'assigned_station': station_objs['SIT'],
                'phone': '+91 98230 55002',
            },
        )
        if created_osit or sync_pw:
            op_sit.role = CustomUser.Role.AFC_OPERATOR
            op_sit.is_active = True
            op_sit.assigned_station = station_objs['SIT']
            op_sit.set_password(demo_op)
            op_sit.save()
        elif op_sit.assigned_station_id != station_objs['SIT'].pk:
            op_sit.assigned_station = station_objs['SIT']
            op_sit.save(update_fields=['assigned_station', 'updated_at'])

        op_air, created_oair = CustomUser.objects.get_or_create(
            username='operator_air',
            defaults={
                'email': 'op.air@orangepulse.local',
                'first_name': 'Vikram',
                'last_name': 'Pande',
                'role': CustomUser.Role.AFC_OPERATOR,
                'assigned_station': station_objs['AIR'],
                'phone': '+91 98230 55003',
            },
        )
        if created_oair or sync_pw:
            op_air.role = CustomUser.Role.AFC_OPERATOR
            op_air.is_active = True
            op_air.assigned_station = station_objs['AIR']
            op_air.set_password(demo_op)
            op_air.save()

        # 6. Seed sample completed + live IN_PROGRESS Nagpur Metro tickets if none exist for Nagpur
        if not Ticket.objects.filter(source_station__station_code__in=valid_codes).exists():
            today = timezone.localdate()
            # Completed trip: Subhash Nagar -> Sitabuldi
            t1, _ = book_ticket(passenger, station_objs['SUB'], station_objs['SIT'], today, 1)
            p1 = create_demo_payment(t1, passenger, Payment.Method.DEMO_UPI)
            _, t1, token1 = confirm_demo_payment(p1, Payment.Status.SUCCESS, passenger)
            sub_ent = Gate.objects.filter(station=station_objs['SUB'], gate_type=Gate.GateType.ENTRY).first()
            sit_ext = Gate.objects.filter(station=station_objs['SIT'], gate_type=Gate.GateType.EXIT).first()
            if sub_ent and sit_ext:
                validate_entry_scan(op_sub, station_objs['SUB'], sub_ent, qr_payload=token1)
                issue_gate_command(sub_ent, GateCommand.CommandType.PASSAGE_SENSOR, op_sub)
                validate_exit_scan(op_sit, station_objs['SIT'], sit_ext, qr_payload=token1)
                issue_gate_command(sit_ext, GateCommand.CommandType.PASSAGE_SENSOR, op_sit)

            # Live IN_PROGRESS trip across interchange: Subhash Nagar -> Airport (via Sitabuldi)
            t2, _ = book_ticket(passenger, station_objs['SUB'], station_objs['AIR'], today, 1)
            p2 = create_demo_payment(t2, passenger, Payment.Method.DEMO_UPI)
            _, t2, token2 = confirm_demo_payment(p2, Payment.Status.SUCCESS, passenger)
            if sub_ent:
                validate_entry_scan(op_sub, station_objs['SUB'], sub_ent, qr_payload=token2)
                issue_gate_command(sub_ent, GateCommand.CommandType.PASSAGE_SENSOR, op_sub)

        self.stdout.write(
            self.style.SUCCESS(
                f'Nagpur Metro seeded: {len(station_objs)} stations across Orange Line ({len(ORANGE_STATIONS)}) & Aqua Line ({len(AQUA_STATIONS)}).'
            )
        )
