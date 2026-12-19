"""Comprehensive automated test suite for MetroFlow AFC."""

from datetime import timedelta
from decimal import Decimal
import shutil
import tempfile
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient
from accounts.models import CustomUser
from afc.models import Gate, GateCommand, GateTransaction
from fares.models import FareRule, PromoCode
from journeys.models import Journey
from payments.models import MetroWallet, Payment
from reports.models import AuditLog
from routes.models import MetroRoute, RouteStation
from stations.models import Station
from tickets.models import QRToken, Ticket


class MetroFlowBaseTestCase(TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._temp_media = tempfile.mkdtemp(prefix='mf_test_media_')
        cls._media_override = override_settings(MEDIA_ROOT=cls._temp_media)
        cls._media_override.enable()

    @classmethod
    def tearDownClass(cls):
        cls._media_override.disable()
        shutil.rmtree(cls._temp_media, ignore_errors=True)
        super().tearDownClass()

    def setUp(self):
        cache.clear()
        self.client = APIClient()

        # Stations (Nagpur Metro inspired)
        self.sub = Station.objects.create(
            station_name='Subhash Nagar', station_code='SUB', location='West Nagpur', is_active=True
        )
        self.jrs = Station.objects.create(
            station_name='Jhansi Rani Square', station_code='JRS', location='Sitabuldi West', is_active=True
        )
        self.sit = Station.objects.create(
            station_name='Sitabuldi', station_code='SIT', location='Central Interchange', is_active=True
        )
        self.air = Station.objects.create(
            station_name='Airport', station_code='AIR', location='Airport South', is_active=True
        )
        self.inactive_st = Station.objects.create(
            station_name='Future Depot', station_code='DEP', location='Outskirts', is_active=False
        )

        # Routes: Aqua (SUB - JRS - SIT), Orange (SIT - AIR)
        self.aqua = MetroRoute.objects.create(route_name='Aqua Line', route_code='AQUA', is_active=True)
        self.orange = MetroRoute.objects.create(route_name='Orange Line', route_code='ORANGE', is_active=True)

        RouteStation.objects.create(route=self.aqua, station=self.sub, sequence_number=1, distance_from_origin=Decimal('0.00'))
        RouteStation.objects.create(route=self.aqua, station=self.jrs, sequence_number=2, distance_from_origin=Decimal('2.40'))
        RouteStation.objects.create(route=self.aqua, station=self.sit, sequence_number=3, distance_from_origin=Decimal('4.10'))

        RouteStation.objects.create(route=self.orange, station=self.sit, sequence_number=1, distance_from_origin=Decimal('0.00'))
        RouteStation.objects.create(route=self.orange, station=self.air, sequence_number=2, distance_from_origin=Decimal('8.00'))

        # Fare rule
        self.fare_rule = FareRule.objects.create(
            name='Standard Test Fare',
            minimum_fare=Decimal('10.00'),
            per_station_rate=Decimal('5.00'),
            distance_rate=Decimal('0.00'),
            maximum_fare=Decimal('50.00'),
            transfer_surcharge=Decimal('0.00'),
            effective_from=timezone.now() - timedelta(days=1),
            is_active=True,
        )

        # Gates
        self.sub_entry = Gate.objects.create(gate_code='SUB-ENT-01', station=self.sub, gate_type=Gate.GateType.ENTRY)
        self.sub_exit = Gate.objects.create(gate_code='SUB-EXT-01', station=self.sub, gate_type=Gate.GateType.EXIT)
        self.jrs_exit = Gate.objects.create(gate_code='JRS-EXT-01', station=self.jrs, gate_type=Gate.GateType.EXIT)
        self.sit_entry = Gate.objects.create(gate_code='SIT-ENT-01', station=self.sit, gate_type=Gate.GateType.ENTRY)
        self.sit_exit = Gate.objects.create(gate_code='SIT-EXT-01', station=self.sit, gate_type=Gate.GateType.EXIT)
        self.air_exit = Gate.objects.create(gate_code='AIR-EXT-01', station=self.air, gate_type=Gate.GateType.EXIT)

        # Users
        self.passenger = CustomUser.objects.create_user(
            username='pax1', email='pax1@example.com', password='StrongPassword123!', role=CustomUser.Role.PASSENGER
        )
        self.passenger2 = CustomUser.objects.create_user(
            username='pax2', email='pax2@example.com', password='StrongPassword123!', role=CustomUser.Role.PASSENGER
        )
        self.admin_user = CustomUser.objects.create_user(
            username='admin1', email='admin1@example.com', password='StrongPassword123!', role=CustomUser.Role.ADMIN
        )
        self.op_sub = CustomUser.objects.create_user(
            username='op_sub', email='op_sub@example.com', password='StrongPassword123!',
            role=CustomUser.Role.AFC_OPERATOR, assigned_station=self.sub,
        )
        self.op_sit = CustomUser.objects.create_user(
            username='op_sit', email='op_sit@example.com', password='StrongPassword123!',
            role=CustomUser.Role.AFC_OPERATOR, assigned_station=self.sit,
        )
        self.op_air = CustomUser.objects.create_user(
            username='op_air', email='op_air@example.com', password='StrongPassword123!',
            role=CustomUser.Role.AFC_OPERATOR, assigned_station=self.air,
        )

    def _book_and_pay_ticket(self, source=None, dest=None, pax_count=1, journey_date=None):
        source = source or self.sub
        dest = dest or self.sit
        journey_date = journey_date or timezone.localdate().isoformat()
        self.client.force_authenticate(user=self.passenger)
        book_res = self.client.post('/api/tickets/book/', {
            'source_station_id': source.pk,
            'destination_station_id': dest.pk,
            'journey_date': journey_date,
            'passenger_count': pax_count,
        }, format='json')
        self.assertEqual(book_res.status_code, 201)
        ticket_id = book_res.data['ticket']['id']

        pay_res = self.client.post('/api/payments/create/', {
            'ticket_id': ticket_id,
            'payment_method': Payment.Method.DEMO_UPI,
        }, format='json')
        self.assertEqual(pay_res.status_code, 201)
        payment_id = pay_res.data['payment']['id']

        conf_res = self.client.post('/api/payments/confirm/', {
            'payment_id': payment_id,
            'outcome': 'SUCCESS',
        }, format='json')
        self.assertEqual(conf_res.status_code, 200)
        return conf_res.data


class MetroFlowTestSuite(MetroFlowBaseTestCase):
    def test_01_passenger_registration_and_login(self):
        reg_res = self.client.post('/api/auth/register/', {
            'username': 'newrider',
            'email': 'newrider@example.com',
            'full_name': 'New Rider',
            'phone': '9876543210',
            'password': 'SafePassword#2026',
            'confirm_password': 'SafePassword#2026',
        }, format='json')
        self.assertEqual(reg_res.status_code, 201)
        self.assertEqual(reg_res.data['user']['role'], 'PASSENGER')
        user = CustomUser.objects.get(username='newrider')
        self.assertTrue(user.check_password('SafePassword#2026'))

        self.client.post('/api/auth/logout/')
        login_res = self.client.post('/api/auth/login/', {
            'username': 'newrider',
            'password': 'SafePassword#2026',
        }, format='json')
        self.assertEqual(login_res.status_code, 200)

    def test_02_station_listing_excludes_inactive_by_default(self):
        res = self.client.get('/api/stations/')
        self.assertEqual(res.status_code, 200)
        codes = [s['station_code'] for s in res.data['results']]
        self.assertIn('SUB', codes)
        self.assertIn('SIT', codes)
        self.assertNotIn('DEP', codes)

        detail_res = self.client.get(f'/api/stations/{self.sub.pk}/')
        self.assertEqual(detail_res.status_code, 200)
        self.assertEqual(detail_res.data['station_code'], 'SUB')

    def test_03_fare_calculation_single_line_and_transfer(self):
        # SUB -> SIT is 2 hops (SUB->JRS->SIT): 10 + (2-1)*5 = 15.00
        res = self.client.post('/api/fares/calculate/', {
            'source_station_id': self.sub.pk,
            'destination_station_id': self.sit.pk,
            'passenger_count': 2,
        }, format='json')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data['unit_fare'], '15.00')
        self.assertEqual(res.data['total_fare'], '30.00')
        self.assertEqual(res.data['station_hops'], 2)

        # SUB -> AIR transfers at SIT (3 hops): 10 + (3-1)*5 = 20.00
        res2 = self.client.post('/api/fares/calculate/', {
            'source_station_id': self.sub.pk,
            'destination_station_id': self.air.pk,
            'passenger_count': 1,
        }, format='json')
        self.assertEqual(res2.status_code, 200)
        self.assertEqual(res2.data['transfers_count'], 1)
        self.assertEqual(res2.data['unit_fare'], '20.00')

        # Same station rejected
        bad = self.client.post('/api/fares/calculate/', {
            'source_station_id': self.sub.pk,
            'destination_station_id': self.sub.pk,
            'passenger_count': 1,
        }, format='json')
        self.assertEqual(bad.status_code, 400)

    def test_04_ticket_booking_and_ownership_isolation(self):
        self.client.force_authenticate(user=self.passenger)
        res = self.client.post('/api/tickets/book/', {
            'source_station_id': self.sub.pk,
            'destination_station_id': self.sit.pk,
            'journey_date': timezone.localdate().isoformat(),
            'passenger_count': 1,
        }, format='json')
        self.assertEqual(res.status_code, 201)
        t_id = res.data['ticket']['id']
        self.assertEqual(res.data['ticket']['status'], Ticket.Status.PENDING_PAYMENT)

        # Another passenger cannot view this ticket
        self.client.force_authenticate(user=self.passenger2)
        forbidden = self.client.get(f'/api/tickets/{t_id}/')
        self.assertEqual(forbidden.status_code, 403)

    def test_05_successful_payment_and_qr_generation(self):
        conf = self._book_and_pay_ticket(self.sub, self.sit)
        self.assertEqual(conf['ticket_status'], Ticket.Status.BOOKED)
        self.assertTrue(conf['qr_payload'].startswith('metroflow://afc/validate?t='))
        ticket = Ticket.objects.get(ticket_reference=conf['ticket_reference'])
        self.assertTrue(bool(ticket.qr_image))
        qr_obj = QRToken.objects.get(ticket=ticket)
        # Ensure raw token is NOT stored in DB
        raw_token = conf['qr_payload'].split('t=')[1]
        self.assertNotEqual(qr_obj.token_hash, raw_token)
        self.assertEqual(len(qr_obj.token_hash), 64)

        qr_api = self.client.get(f'/api/tickets/{ticket.pk}/qr/')
        self.assertEqual(qr_api.status_code, 200)
        self.assertIn('qr_image_url', qr_api.data)

    def test_06_failed_and_cancelled_payment_do_not_issue_ticket(self):
        self.client.force_authenticate(user=self.passenger)
        book_res = self.client.post('/api/tickets/book/', {
            'source_station_id': self.sub.pk,
            'destination_station_id': self.sit.pk,
            'journey_date': timezone.localdate().isoformat(),
            'passenger_count': 1,
        }, format='json')
        ticket_id = book_res.data['ticket']['id']

        p_fail = self.client.post('/api/payments/create/', {'ticket_id': ticket_id}, format='json').data['payment']['id']
        fail_res = self.client.post('/api/payments/confirm/', {'payment_id': p_fail, 'outcome': 'FAILED'}, format='json')
        self.assertEqual(fail_res.status_code, 200)
        self.assertEqual(fail_res.data['ticket_status'], Ticket.Status.PENDING_PAYMENT)
        self.assertIsNone(fail_res.data['qr_image_url'])
        self.assertFalse(QRToken.objects.filter(ticket_id=ticket_id).exists())

        p_cancel = self.client.post('/api/payments/create/', {'ticket_id': ticket_id}, format='json').data['payment']['id']
        cancel_res = self.client.post('/api/payments/confirm/', {'payment_id': p_cancel, 'outcome': 'CANCELLED'}, format='json')
        self.assertEqual(cancel_res.status_code, 200)
        self.assertEqual(cancel_res.data['ticket_status'], Ticket.Status.PENDING_PAYMENT)

    def test_07_full_journey_subhash_nagar_to_sitabuldi_no_intermediate_exit(self):
        conf = self._book_and_pay_ticket(self.sub, self.sit)
        qr_payload = conf['qr_payload']
        ref = conf['ticket_reference']

        ticket = Ticket.objects.get(ticket_reference=ref)
        self.assertEqual(ticket.status, Ticket.Status.BOOKED)
        self.assertIn('Jhansi Rani Square', [s.station_name for s in [self.jrs]])  # intermediate station on Aqua Line

        # Entry at Subhash Nagar
        self.client.force_authenticate(user=self.op_sub)
        entry_res = self.client.post('/api/afc/entry/validate/', {
            'gate_id': self.sub_entry.pk,
            'qr_payload': qr_payload,
        }, format='json')
        self.assertEqual(entry_res.status_code, 200)
        self.assertTrue(entry_res.data['granted'])

        ticket.refresh_from_db()
        self.sub_entry.refresh_from_db()
        self.assertEqual(ticket.status, Ticket.Status.IN_PROGRESS)
        self.assertEqual(self.sub_entry.status, Gate.Status.OPEN)
        self.assertEqual(self.sub_entry.entry_counter, 1)

        # Duplicate entry rejected
        dup_entry = self.client.post('/api/afc/entry/validate/', {
            'gate_id': self.sub_entry.pk,
            'qr_payload': qr_payload,
        }, format='json')
        self.assertEqual(dup_entry.status_code, 400)
        self.assertEqual(dup_entry.data['code'], 'DUPLICATE_ENTRY')

        # Passenger travels past intermediate station Jhansi Rani Square without scanning exit there,
        # and scans directly at destination Sitabuldi Exit Gate.
        self.client.force_authenticate(user=self.op_sit)
        exit_res = self.client.post('/api/afc/exit/validate/', {
            'gate_id': self.sit_exit.pk,
            'qr_payload': qr_payload,
        }, format='json')
        self.assertEqual(exit_res.status_code, 200)
        self.assertTrue(exit_res.data['granted'])

        ticket.refresh_from_db()
        journey = Journey.objects.get(ticket=ticket)
        self.assertEqual(ticket.status, Ticket.Status.COMPLETED)
        self.assertEqual(journey.status, Journey.Status.COMPLETED)
        self.assertEqual(journey.actual_entry_station, self.sub)
        self.assertEqual(journey.actual_exit_station, self.sit)
        self.assertFalse(QRToken.objects.get(ticket=ticket).is_active)

        # Duplicate exit rejected
        dup_exit = self.client.post('/api/afc/exit/validate/', {
            'gate_id': self.sit_exit.pk,
            'qr_payload': qr_payload,
        }, format='json')
        self.assertEqual(dup_exit.status_code, 400)
        self.assertEqual(dup_exit.data['code'], 'DUPLICATE_EXIT')

    def test_08_invalid_qr_scan_keeps_gate_closed_and_logs_attempt(self):
        self.client.force_authenticate(user=self.op_sub)
        res = self.client.post('/api/afc/entry/validate/', {
            'gate_id': self.sub_entry.pk,
            'qr_payload': 'metroflow://afc/validate?t=forged-invalid-token',
        }, format='json')
        self.assertEqual(res.status_code, 400)
        self.assertFalse(res.data['granted'])
        self.sub_entry.refresh_from_db()
        self.assertEqual(self.sub_entry.status, Gate.Status.CLOSED)
        self.assertEqual(GateTransaction.objects.filter(result=GateTransaction.Result.FAILED).count(), 1)

    def test_09_wrong_destination_exit_requires_operator_resolution(self):
        # Book SUB -> JRS (1 hop = ₹10.00)
        conf = self._book_and_pay_ticket(self.sub, self.jrs)
        qr_payload = conf['qr_payload']
        ref = conf['ticket_reference']

        self.client.force_authenticate(user=self.op_sub)
        self.assertEqual(self.client.post('/api/afc/entry/validate/', {
            'gate_id': self.sub_entry.pk,
            'qr_payload': qr_payload,
        }, format='json').status_code, 200)

        # Exit at Sitabuldi (2 hops = ₹15.00 -> ₹5.00 excess)
        self.client.force_authenticate(user=self.op_sit)
        mismatch_res = self.client.post('/api/afc/exit/validate/', {
            'gate_id': self.sit_exit.pk,
            'qr_payload': qr_payload,
        }, format='json')
        self.assertEqual(mismatch_res.status_code, 409)
        self.assertTrue(mismatch_res.data['requires_resolution'])
        self.assertEqual(mismatch_res.data['journey']['excess_fare_due'], '5.00')

        # Not silently completed
        ticket = Ticket.objects.get(ticket_reference=ref)
        self.assertEqual(ticket.status, Ticket.Status.IN_PROGRESS)
        self.assertEqual(ticket.journey.status, Journey.Status.MISMATCH_HOLD)

        # Operator resolves mismatch
        resolve_res = self.client.post('/api/afc/exit/resolve/', {
            'gate_id': self.sit_exit.pk,
            'ticket_reference': ref,
            'collect_excess_fare': True,
            'notes': 'Paid ₹5 excess at Sitabuldi counter',
        }, format='json')
        self.assertEqual(resolve_res.status_code, 200)
        ticket.refresh_from_db()
        self.assertEqual(ticket.status, Ticket.Status.COMPLETED)
        self.assertEqual(ticket.journey.status, Journey.Status.RESOLVED_BY_OPERATOR)
        self.assertEqual(ticket.journey.excess_fare_paid, Decimal('5.00'))
        self.assertTrue(AuditLog.objects.filter(action='AFC_EXCEPTION_RESOLVED', target_id=ref).exists())

    def test_10_ticket_expiration(self):
        conf = self._book_and_pay_ticket(self.sub, self.sit)
        ticket = Ticket.objects.get(ticket_reference=conf['ticket_reference'])
        ticket.valid_until = timezone.now() - timedelta(minutes=5)
        ticket.save(update_fields=['valid_until'])

        self.client.force_authenticate(user=self.op_sub)
        res = self.client.post('/api/afc/entry/validate/', {
            'gate_id': self.sub_entry.pk,
            'qr_payload': conf['qr_payload'],
        }, format='json')
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.data['code'], 'EXPIRED')
        ticket.refresh_from_db()
        self.assertEqual(ticket.status, Ticket.Status.EXPIRED)

    def test_11_unauthorized_admin_and_cross_station_operator_access(self):
        # Passenger cannot access Admin Dashboard API or Web
        self.client.force_authenticate(user=self.passenger)
        self.assertEqual(self.client.get('/api/reports/dashboard/').status_code, 403)
        self.client.force_login(self.passenger)
        self.assertEqual(self.client.get('/admin-panel/').status_code, 403)

        # Operator at Subhash Nagar cannot spoof Sitabuldi station_id
        self.client.force_authenticate(user=self.op_sub)
        spoof = self.client.post('/api/afc/exit/validate/', {
            'gate_id': self.sit_exit.pk,
            'station_id': self.sit.pk,
            'ticket_reference': 'MF-NONEXISTENT',
        }, format='json')
        self.assertEqual(spoof.status_code, 403)

    def test_12_gate_command_authorization_idempotency_and_lock(self):
        # Passenger forbidden from sending gate commands
        self.client.force_authenticate(user=self.passenger)
        res = self.client.post(f'/api/afc/gates/{self.sub_entry.pk}/commands/', {
            'command_type': 'OPEN',
        }, format='json')
        self.assertEqual(res.status_code, 403)

        # Operator can lock, and LOCKED gate rejects OPEN
        self.client.force_authenticate(user=self.op_sub)
        lock_res = self.client.post(f'/api/afc/gates/{self.sub_entry.pk}/commands/', {
            'command_type': 'LOCK',
            'idempotency_key': 'lock-key-1',
        }, format='json')
        self.assertEqual(lock_res.status_code, 200)
        self.assertFalse(lock_res.data['idempotent_replay'])

        # Duplicate idempotency key replays without re-executing
        replay = self.client.post(f'/api/afc/gates/{self.sub_entry.pk}/commands/', {
            'command_type': 'LOCK',
            'idempotency_key': 'lock-key-1',
        }, format='json')
        self.assertEqual(replay.status_code, 200)
        self.assertTrue(replay.data['idempotent_replay'])

        # OPEN rejected while LOCKED
        open_blocked = self.client.post(f'/api/afc/gates/{self.sub_entry.pk}/commands/', {
            'command_type': 'OPEN',
            'idempotency_key': 'open-while-locked',
        }, format='json')
        self.assertEqual(open_blocked.status_code, 400)

    @override_settings(QR_RATE_LIMIT_PER_MINUTE=2)
    def test_13_qr_validation_rate_limit(self):
        self.client.force_authenticate(user=self.op_sub)
        for _ in range(2):
            self.client.post('/api/afc/entry/validate/', {
                'gate_id': self.sub_entry.pk,
                'qr_payload': 'invalid-1',
            }, format='json')
        third = self.client.post('/api/afc/entry/validate/', {
            'gate_id': self.sub_entry.pk,
            'qr_payload': 'invalid-1',
        }, format='json')
        self.assertEqual(third.status_code, 429)

    def test_14_admin_dashboard_and_web_views(self):
        self._book_and_pay_ticket(self.sub, self.sit)
        self.client.force_authenticate(user=self.admin_user)
        dash_api = self.client.get('/api/reports/dashboard/')
        self.assertEqual(dash_api.status_code, 200)
        self.assertGreaterEqual(dash_api.data['cards']['total_tickets'], 1)
        self.assertGreater(dash_api.data['cards']['todays_revenue'], 0)
        self.assertGreater(sum(dash_api.data['charts']['daily_revenue']), 0)

        self.client.force_login(self.admin_user)
        self.assertEqual(self.client.get('/admin-panel/').status_code, 200)
        self.assertEqual(self.client.get('/admin-panel/stations/').status_code, 200)
        self.assertEqual(self.client.get('/admin-panel/routes/').status_code, 200)
        self.assertEqual(self.client.get('/admin-panel/fares/').status_code, 200)
        self.assertEqual(self.client.get('/admin-panel/transactions/').status_code, 200)

    def test_15_all_html_pages_render_without_error(self):
        conf = self._book_and_pay_ticket(self.sub, self.sit)
        ref = conf['ticket_reference']

        # Public pages
        for path in ['/', '/accounts/login/', '/accounts/register/', '/accounts/password-reset/']:
            self.assertEqual(self.client.get(path).status_code, 200, f'Failed on {path}')

        # Passenger pages
        self.client.force_login(self.passenger)
        for path in [
            '/tickets/book/',
            '/tickets/my/',
            f'/tickets/{ref}/',
            '/journeys/history/',
            '/accounts/profile/',
            '/accounts/password-change/',
        ]:
            self.assertEqual(self.client.get(path).status_code, 200, f'Failed on {path}')

        # AFC Operator pages
        self.client.force_login(self.op_sub)
        for path in ['/afc/', '/afc/entry/', '/afc/exit/', '/afc/gates/', '/afc/transactions/']:
            self.assertEqual(self.client.get(path).status_code, 200, f'Failed on {path}')

        # Admin pages
        self.client.force_login(self.admin_user)
        for path in [
            '/admin-panel/',
            '/admin-panel/stations/',
            '/admin-panel/routes/',
            f'/admin-panel/routes/{self.aqua.pk}/',
            '/admin-panel/fares/',
            '/admin-panel/passengers/',
            '/admin-panel/tickets/',
            '/admin-panel/transactions/',
            '/admin-panel/audit-logs/',
        ]:
            self.assertEqual(self.client.get(path).status_code, 200, f'Failed on {path}')

    def test_16_expired_pending_payment_rejected(self):
        self.client.force_authenticate(user=self.passenger)
        book_res = self.client.post('/api/tickets/book/', {
            'source_station_id': self.sub.pk,
            'destination_station_id': self.sit.pk,
            'journey_date': timezone.localdate().isoformat(),
            'passenger_count': 1,
        }, format='json')
        ticket = Ticket.objects.get(pk=book_res.data['ticket']['id'])
        ticket.valid_until = timezone.now() - timedelta(minutes=1)
        ticket.save(update_fields=['valid_until'])

        pay_res = self.client.post('/api/payments/create/', {'ticket_id': ticket.pk}, format='json')
        self.assertEqual(pay_res.status_code, 400)
        ticket.refresh_from_db()
        self.assertEqual(ticket.status, Ticket.Status.EXPIRED)

    def test_17_admin_station_creation_provisions_default_gates_and_segments(self):
        self.client.force_login(self.admin_user)
        resp = self.client.post('/admin-panel/stations/', {
            'station_name': 'Hingna Mount View',
            'station_code': 'HMV',
            'location': 'Hingna Road',
            'description': 'Test station',
            'is_active': True,
        })
        self.assertEqual(resp.status_code, 302)
        new_st = Station.objects.get(station_code='HMV')
        self.assertTrue(Gate.objects.filter(station=new_st, gate_type=Gate.GateType.ENTRY).exists())
        self.assertTrue(Gate.objects.filter(station=new_st, gate_type=Gate.GateType.EXIT).exists())

        fare_res = self.client.post('/api/fares/calculate/', {
            'source_station_id': self.sub.pk,
            'destination_station_id': self.air.pk,
            'passenger_count': 1,
        }, format='json')
        self.assertEqual(fare_res.status_code, 200)
        self.assertEqual(len(fare_res.data['segments']), 2)

    def test_18_login_rate_limiting_and_taluka_station_filter(self):
        # Taluka & District filtering on /api/stations/
        Station.objects.create(
            station_name='Kothrud Vanaz',
            station_code='VNZ',
            colony_name='Vanaz Colony',
            taluka='Haveli',
            district='Pune',
            location='Kothrud, Haveli Taluka, Pune',
            is_active=True,
        )
        taluka_res = self.client.get('/api/stations/?taluka=Haveli')
        self.assertEqual(taluka_res.status_code, 200)
        self.assertEqual(len(taluka_res.data['results']), 1)
        self.assertEqual(taluka_res.data['results'][0]['colony_name'], 'Vanaz Colony')

        # Login brute-force rate limit (10 failed attempts -> 11th returns 429)
        for _ in range(10):
            r = self.client.post('/api/auth/login/', {'username': 'pax1', 'password': 'WrongPassword'}, format='json')
            self.assertEqual(r.status_code, 400)
        throttled = self.client.post('/api/auth/login/', {'username': 'pax1', 'password': 'WrongPassword'}, format='json')
        self.assertEqual(throttled.status_code, 429)

    def test_19_return_trip_jana_aana_full_two_leg_qr_flow(self):
        PromoCode.objects.create(code='MAHA10', discount_percent=Decimal('10.00'), max_discount_amount=Decimal('50.00'))

        # Top up Smart Wallet
        self.client.force_authenticate(user=self.passenger)
        top_res = self.client.post('/api/payments/wallet/topup/', {'amount': '200.00'}, format='json')
        self.assertEqual(top_res.status_code, 200)
        self.assertEqual(top_res.data['balance'], '200.00')

        # Book RETURN ticket SUB -> SIT (unit=15 -> 2 legs=30 -> 10% return off=27 -> 10% promo=24.30)
        book_res = self.client.post('/api/tickets/book/', {
            'source_station_id': self.sub.pk,
            'destination_station_id': self.sit.pk,
            'journey_date': timezone.localdate().isoformat(),
            'passenger_count': 1,
            'trip_type': 'RETURN',
            'promo_code': 'MAHA10',
        }, format='json')
        self.assertEqual(book_res.status_code, 201)
        ticket_id = book_res.data['ticket']['id']
        ref = book_res.data['ticket']['ticket_reference']
        self.assertEqual(book_res.data['ticket']['total_fare'], '24.30')

        # Pay via Smart Wallet (additional 10% Smart Card discount -> 21.87)
        wpay = self.client.post('/api/payments/wallet/pay/', {'ticket_id': ticket_id}, format='json')
        self.assertEqual(wpay.status_code, 200)
        qr_payload = wpay.data['qr_payload']
        self.assertEqual(wpay.data['ticket_status'], Ticket.Status.BOOKED)
        wallet = MetroWallet.objects.get(user=self.passenger)
        self.assertEqual(wallet.balance, Decimal('178.13'))

        # Leg 1 (Jana): SUB Entry -> SIT Exit => READY_FOR_RETURN
        self.client.force_authenticate(user=self.op_sub)
        e1 = self.client.post('/api/afc/entry/validate/', {'gate_id': self.sub_entry.pk, 'qr_payload': qr_payload}, format='json')
        self.assertEqual(e1.status_code, 200)

        self.client.force_authenticate(user=self.op_sit)
        x1 = self.client.post('/api/afc/exit/validate/', {'gate_id': self.sit_exit.pk, 'qr_payload': qr_payload}, format='json')
        self.assertEqual(x1.status_code, 200)
        t = Ticket.objects.get(ticket_reference=ref)
        self.assertEqual(t.status, Ticket.Status.READY_FOR_RETURN)
        self.assertEqual(t.completed_legs, 1)
        self.assertTrue(QRToken.objects.get(ticket=t).is_active)

        # Wrong return entry at SUB rejected
        self.client.force_authenticate(user=self.op_sub)
        bad_e2 = self.client.post('/api/afc/entry/validate/', {'gate_id': self.sub_entry.pk, 'qr_payload': qr_payload}, format='json')
        self.assertEqual(bad_e2.status_code, 400)
        self.assertEqual(bad_e2.data['code'], 'STATION_MISMATCH')

        # Leg 2 (Aana): SIT Entry -> SUB Exit => COMPLETED
        self.client.force_authenticate(user=self.op_sit)
        e2 = self.client.post('/api/afc/entry/validate/', {'gate_id': self.sit_entry.pk, 'qr_payload': qr_payload}, format='json')
        self.assertEqual(e2.status_code, 200)

        self.client.force_authenticate(user=self.op_sub)
        x2 = self.client.post('/api/afc/exit/validate/', {'gate_id': self.sub_exit.pk, 'qr_payload': qr_payload}, format='json')
        self.assertEqual(x2.status_code, 200)
        t.refresh_from_db()
        self.assertEqual(t.status, Ticket.Status.COMPLETED)
        self.assertEqual(t.completed_legs, 2)
        self.assertFalse(QRToken.objects.get(ticket=t).is_active)

    def test_20_wallet_cancel_refund_overstay_hold_and_new_pages(self):
        # 1. Wallet topup -> book -> wallet pay -> cancel -> refund
        self.client.force_authenticate(user=self.passenger)
        self.client.post('/api/payments/wallet/topup/', {'amount': '100.00'}, format='json')
        book_res = self.client.post('/api/tickets/book/', {
            'source_station_id': self.sub.pk,
            'destination_station_id': self.sit.pk,
            'journey_date': timezone.localdate().isoformat(),
            'passenger_count': 1,
        }, format='json')
        tid = book_res.data['ticket']['id']
        tref = book_res.data['ticket']['ticket_reference']
        pay_res = self.client.post('/api/payments/wallet/pay/', {'ticket_id': tid}, format='json')
        pay_ref = pay_res.data['payment']['payment_reference']
        self.assertEqual(MetroWallet.objects.get(user=self.passenger).balance, Decimal('86.50'))

        self.client.force_login(self.passenger)
        self.assertEqual(self.client.get('/payments/wallet/').status_code, 200)
        self.assertEqual(self.client.get(f'/payments/receipt/{pay_ref}/').status_code, 200)

        self.client.post(f'/tickets/{tref}/cancel/')
        self.assertEqual(MetroWallet.objects.get(user=self.passenger).balance, Decimal('100.00'))
        self.assertEqual(Payment.objects.get(payment_reference=pay_ref).status, Payment.Status.REFUNDED)

        # 2. Overstay Hold (> max_journey_minutes=180)
        conf = self._book_and_pay_ticket(self.sub, self.sit)
        t2 = Ticket.objects.get(ticket_reference=conf['ticket_reference'])
        self.client.force_authenticate(user=self.op_sub)
        self.client.post('/api/afc/entry/validate/', {'gate_id': self.sub_entry.pk, 'qr_payload': conf['qr_payload']}, format='json')
        j2 = Journey.objects.get(ticket=t2)
        j2.entry_timestamp = timezone.now() - timedelta(minutes=210)
        j2.save(update_fields=['entry_timestamp'])

        self.client.force_authenticate(user=self.op_sit)
        overstay = self.client.post('/api/afc/exit/validate/', {'gate_id': self.sit_exit.pk, 'qr_payload': conf['qr_payload']}, format='json')
        self.assertEqual(overstay.status_code, 409)
        self.assertEqual(overstay.data['code'], 'OVERSTAY_HOLD')
        self.assertEqual(overstay.data['journey']['excess_fare_due'], '10.00')

        # Operator resolves overstay & Kiosk page renders
        res_over = self.client.post('/api/afc/exit/resolve/', {
            'gate_id': self.sit_exit.pk,
            'ticket_reference': t2.ticket_reference,
            'collect_excess_fare': True,
        }, format='json')
        self.assertEqual(res_over.status_code, 200)
        self.client.force_login(self.admin_user)
        self.assertEqual(self.client.get('/afc/kiosk/').status_code, 200)

    def test_21_live_trains_pis_and_ticket_live_journey(self):
        # Public live train telemetry API & PIS Screen page
        live_res = self.client.get('/api/routes/live-trains/')
        self.assertEqual(live_res.status_code, 200)
        self.assertGreaterEqual(len(live_res.data['routes']), 2)
        self.assertGreaterEqual(len(live_res.data['trains']), 4)
        self.assertEqual(self.client.get('/live-screen/').status_code, 200)

        # Interchange ticket live journey tracking (SUB -> AIR via SIT)
        conf = self._book_and_pay_ticket(self.sub, self.air)
        tref = conf['ticket_reference']

        self.client.force_authenticate(user=self.passenger)
        j_res = self.client.get(f'/api/tickets/{tref}/live-journey/')
        self.assertEqual(j_res.status_code, 200)
        self.assertEqual(j_res.data['interchange']['station_code'], 'SIT')
        self.assertEqual([s['station_code'] for s in j_res.data['stops']], ['SUB', 'JRS', 'SIT', 'AIR'])

        # Enter at SUB and verify IN_PROGRESS live journey
        self.client.force_authenticate(user=self.op_sub)
        self.client.post('/api/afc/entry/validate/', {'gate_id': self.sub_entry.pk, 'qr_payload': conf['qr_payload']}, format='json')
        self.client.force_authenticate(user=self.passenger)
        j_live = self.client.get(f'/api/tickets/{tref}/live-journey/')
        self.assertEqual(j_live.status_code, 200)
        self.assertEqual(j_live.data['status'], 'IN_PROGRESS')
        self.assertGreater(j_live.data['progress_pct'], 0)

    def test_22_nagpur_seed_data_command(self):
        from django.core.management import call_command
        call_command('seed_demo_data', reset_nagpur=True)
        self.assertEqual(Station.objects.filter(is_active=True).count(), 37)
        self.assertTrue(MetroRoute.objects.filter(route_code='ORANGE', is_active=True).exists())
        self.assertTrue(MetroRoute.objects.filter(route_code='AQUA', is_active=True).exists())
        self.assertEqual(MetroRoute.objects.get(route_code='ORANGE').route_stations.count(), 18)
        self.assertEqual(MetroRoute.objects.get(route_code='AQUA').route_stations.count(), 20)
        self.assertTrue(Station.objects.filter(station_code='SIT', is_active=True).exists())
        self.assertTrue(Station.objects.filter(station_code='ZML', is_active=True).exists())

    def test_23_guest_booking_counter_ticket_and_sitabuldi_hub(self):
        # 1. Guest books & pays WITHOUT logging in
        self.client.logout()
        book_res = self.client.post('/tickets/book/', {
            'source_station': self.sub.pk,
            'destination_station': self.air.pk,
            'journey_date': timezone.localdate().isoformat(),
            'passenger_count': 1,
            'trip_type': 'SINGLE',
            'guest_name': 'Nitin Gadkari Fan',
            'guest_phone': '9823012345',
        })
        self.assertEqual(book_res.status_code, 302)
        guest_ticket = Ticket.objects.filter(booking_channel=Ticket.BookingChannel.ONLINE_GUEST).latest('created_at')
        self.assertIsNone(guest_ticket.passenger)

        # Guest checkout & QR screen
        pay_res = self.client.post(f'/payments/checkout/{guest_ticket.ticket_reference}/', {
            'action': 'gateway_pay',
            'payment_method': Payment.Method.DEMO_UPI,
            'outcome': 'SUCCESS',
        })
        self.assertEqual(pay_res.status_code, 302)
        guest_ticket.refresh_from_db()
        self.assertEqual(guest_ticket.status, Ticket.Status.BOOKED)
        self.assertEqual(self.client.get(f'/tickets/{guest_ticket.ticket_reference}/').status_code, 200)

        # Guest live journey API (next train & Sitabuldi transfer)
        lj = self.client.get(f'/api/tickets/{guest_ticket.ticket_reference}/live-journey/')
        self.assertEqual(lj.status_code, 200)
        self.assertTrue(len(lj.data['boarding_arrivals']) >= 1)
        self.assertEqual(lj.data['interchange']['station_code'], 'SIT')

        # Guest ticket lookup by phone
        self.client.session.flush()
        find_res = self.client.post('/tickets/find/', {'guest_phone': '9823012345'})
        self.assertEqual(find_res.status_code, 200)
        self.assertContains(find_res, guest_ticket.ticket_reference)

        # 2. Sitabuldi 4-Platform Hub + Counter Ticket issuance + ?switch=1 login
        self.client.force_login(self.passenger)
        sw = self.client.get('/accounts/login/?switch=1')
        self.assertEqual(sw.status_code, 200)

        self.client.force_login(self.op_sit)
        self.assertEqual(self.client.get('/afc/').status_code, 200)
        counter_res = self.client.post('/afc/counter/', {
            'destination_station': self.air.pk,
            'trip_type': 'SINGLE',
            'passenger_count': 2,
            'guest_name': 'Walk-In Rider',
            'payment_method': Payment.Method.COUNTER_CASH,
        })
        self.assertEqual(counter_res.status_code, 200)
        self.assertTrue(Ticket.objects.filter(booking_channel=Ticket.BookingChannel.STATION_COUNTER, status=Ticket.Status.BOOKED).exists())

        # Station arrivals & Sitabuldi interchange APIs
        arr_res = self.client.get('/api/routes/station-arrivals/SUB/')
        self.assertEqual(arr_res.status_code, 200)
        self.assertGreaterEqual(len(arr_res.data['arrivals']), 1)
        sit_res = self.client.get('/api/routes/sitabuldi-interchange/')
        self.assertEqual(sit_res.status_code, 200)
        self.assertEqual(len(sit_res.data['platforms']), 4)

    def test_24_platform_info_and_admin_quick_gate(self):
        from routes.services import get_ticket_platform_info

        # Interchange ticket SUB -> AIR: check platform info & 1-click Admin AFC gate
        conf = self._book_and_pay_ticket(self.sub, self.air)
        t = Ticket.objects.get(ticket_reference=conf['ticket_reference'])
        pinfo = get_ticket_platform_info(t)
        self.assertEqual(pinfo['boarding_platform'], 'Platform 1')
        self.assertTrue(pinfo['has_transfer'])
        self.assertEqual(pinfo['transfer_platform'], 'Platform 2')

        # Regular passenger must NOT access 1-click AFC gate
        self.client.force_login(self.passenger)
        pax_deny = self.client.post('/afc/quick-gate/', {
            'ticket_reference': t.ticket_reference,
            'action': 'ENTRY',
        })
        self.assertEqual(pax_deny.status_code, 403)

        # Admin opens Entry gate & Exit gate with 1 click (no QR image needed)
        self.client.force_login(self.admin_user)
        ent = self.client.post('/afc/quick-gate/', {
            'ticket_reference': t.ticket_reference,
            'action': 'ENTRY',
        })
        self.assertEqual(ent.status_code, 302)
        t.refresh_from_db()
        self.assertEqual(t.status, Ticket.Status.IN_PROGRESS)

        ext = self.client.post('/afc/quick-gate/', {
            'ticket_reference': t.ticket_reference,
            'action': 'EXIT',
        })
        self.assertEqual(ext.status_code, 302)
        t.refresh_from_db()
        self.assertEqual(t.status, Ticket.Status.COMPLETED)






