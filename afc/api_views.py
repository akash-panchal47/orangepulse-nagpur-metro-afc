"""REST API views for AFC Entry/Exit validation and Gate Simulator."""

from django.shortcuts import get_object_or_404
from rest_framework import generics, status
from rest_framework.response import Response
from rest_framework.views import APIView
from afc.models import Gate, GateTransaction
from afc.serializers import (
    ExitResolveSerializer,
    GateCommandRequestSerializer,
    GateScanRequestSerializer,
    GateSerializer,
    GateTransactionSerializer,
)
from afc.services import (
    GateCommandError,
    RateLimitExceeded,
    issue_gate_command,
    resolve_journey_exception,
    validate_entry_scan,
    validate_exit_scan,
)
from config.permissions import IsOperatorOrAdmin, resolve_authorized_station, user_has_role
from reports.services import get_client_ip
from tickets.models import Ticket


class AFCEntryValidateAPIView(APIView):
    permission_classes = [IsOperatorOrAdmin]

    def post(self, request):
        serializer = GateScanRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        station = resolve_authorized_station(request.user, data.get('station_id'))
        gate = get_object_or_404(Gate, pk=data['gate_id'])

        try:
            result = validate_entry_scan(
                operator=request.user,
                station=station,
                gate=gate,
                qr_payload=data.get('qr_payload'),
                ticket_reference=data.get('ticket_reference'),
                ip_address=get_client_ip(request),
            )
        except RateLimitExceeded as exc:
            return Response({'granted': False, 'error': str(exc)}, status=status.HTTP_429_TOO_MANY_REQUESTS)

        ticket = result.get('ticket')
        payload = {
            'granted': result['granted'],
            'code': result['code'],
            'message': result['message'],
            'gate': GateSerializer(result['gate']).data,
            'ticket': {
                'ticket_reference': ticket.ticket_reference,
                'passenger': ticket.passenger_display_name,
                'source': ticket.source_station.station_name,
                'destination': ticket.destination_station.station_name,
                'status': ticket.status,
                'passenger_count': ticket.passenger_count,
            } if ticket else None,
        }
        if result.get('command'):
            payload['command_id'] = str(result['command'].command_id)
        http_status = status.HTTP_200_OK if result['granted'] else status.HTTP_400_BAD_REQUEST
        return Response(payload, status=http_status)


class AFCExitValidateAPIView(APIView):
    permission_classes = [IsOperatorOrAdmin]

    def post(self, request):
        serializer = GateScanRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        station = resolve_authorized_station(request.user, data.get('station_id'))
        gate = get_object_or_404(Gate, pk=data['gate_id'])

        try:
            result = validate_exit_scan(
                operator=request.user,
                station=station,
                gate=gate,
                qr_payload=data.get('qr_payload'),
                ticket_reference=data.get('ticket_reference'),
                ip_address=get_client_ip(request),
            )
        except RateLimitExceeded as exc:
            return Response({'granted': False, 'error': str(exc)}, status=status.HTTP_429_TOO_MANY_REQUESTS)

        ticket = result.get('ticket')
        journey = result.get('journey')
        payload = {
            'granted': result['granted'],
            'requires_resolution': result.get('requires_resolution', False),
            'code': result['code'],
            'message': result['message'],
            'gate': GateSerializer(result['gate']).data,
            'ticket': {
                'ticket_reference': ticket.ticket_reference,
                'passenger': ticket.passenger_display_name,
                'source': ticket.source_station.station_name,
                'destination': ticket.destination_station.station_name,
                'status': ticket.status,
                'total_fare': str(ticket.total_fare),
            } if ticket else None,
            'journey': {
                'status': journey.status,
                'duration': journey.duration_display,
                'excess_fare_due': str(journey.excess_fare_due),
            } if journey else None,
        }
        if result.get('command'):
            payload['command_id'] = str(result['command'].command_id)

        if result['granted']:
            http_status = status.HTTP_200_OK
        elif result.get('requires_resolution'):
            http_status = status.HTTP_409_CONFLICT
        else:
            http_status = status.HTTP_400_BAD_REQUEST
        return Response(payload, status=http_status)


class AFCExitResolveAPIView(APIView):
    permission_classes = [IsOperatorOrAdmin]

    def post(self, request):
        serializer = ExitResolveSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        station = resolve_authorized_station(request.user, data.get('station_id'))
        ticket = get_object_or_404(Ticket, ticket_reference=data['ticket_reference'].strip().upper())
        gate = None
        if data.get('gate_id'):
            gate = get_object_or_404(Gate, pk=data['gate_id'], station=station)

        try:
            ticket, journey, cmd = resolve_journey_exception(
                operator=request.user,
                station=station,
                ticket=ticket,
                gate=gate,
                collect_excess_fare=data['collect_excess_fare'],
                notes=data.get('notes', ''),
                ip_address=get_client_ip(request),
            )
        except GateCommandError as exc:
            return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        return Response(
            {
                'message': f'Exception resolved for {ticket.ticket_reference}.',
                'ticket_status': ticket.status,
                'journey_status': journey.status,
                'excess_fare_paid': str(journey.excess_fare_paid),
                'gate': GateSerializer(gate).data if gate else None,
                'command_id': str(cmd.command_id) if cmd else None,
            }
        )


class GateListAPIView(generics.ListAPIView):
    permission_classes = [IsOperatorOrAdmin]
    serializer_class = GateSerializer

    def get_queryset(self):
        qs = Gate.objects.select_related('station', 'last_scanned_ticket')
        if not user_has_role(self.request.user, 'ADMIN'):
            station = resolve_authorized_station(self.request.user)
            qs = qs.filter(station=station)
        else:
            station_id = self.request.query_params.get('station_id')
            if station_id:
                qs = qs.filter(station_id=station_id)
        gate_type = self.request.query_params.get('gate_type')
        if gate_type:
            qs = qs.filter(gate_type=gate_type.upper())
        return qs


class GateStatusAPIView(APIView):
    permission_classes = [IsOperatorOrAdmin]

    def get(self, request, pk):
        gate = get_object_or_404(Gate.objects.select_related('station', 'last_scanned_ticket'), pk=pk)
        resolve_authorized_station(request.user, gate.station_id)
        recent_txns = GateTransaction.objects.filter(gate=gate).select_related('ticket', 'operator')[:10]
        return Response(
            {
                'gate': GateSerializer(gate).data,
                'recent_transactions': GateTransactionSerializer(recent_txns, many=True).data,
            }
        )


class GateCommandAPIView(APIView):
    permission_classes = [IsOperatorOrAdmin]

    def post(self, request, pk):
        gate = get_object_or_404(Gate.objects.select_related('station'), pk=pk)
        resolve_authorized_station(request.user, gate.station_id)
        serializer = GateCommandRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        try:
            cmd, created = issue_gate_command(
                gate=gate,
                command_type=data['command_type'],
                issued_by=request.user,
                idempotency_key=data.get('idempotency_key') or None,
                notes=data.get('notes', ''),
                ip_address=get_client_ip(request),
            )
        except GateCommandError as exc:
            return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        gate.refresh_from_db()
        return Response(
            {
                'message': f'Gate command {cmd.command_type} executed.',
                'idempotent_replay': not created,
                'command_id': str(cmd.command_id),
                'command_status': cmd.status,
                'gate': GateSerializer(gate).data,
            }
        )
