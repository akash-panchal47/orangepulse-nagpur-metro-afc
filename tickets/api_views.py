"""REST API views for ticket booking, listing, detail, and QR retrieval."""

from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from rest_framework import generics, status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from config.permissions import user_has_role
from fares.services import FareCalculationError
from reports.services import get_client_ip
from routes.services import get_ticket_live_journey
from tickets.models import Ticket
from tickets.serializers import TicketBookSerializer, TicketSerializer
from tickets.services import TicketServiceError, book_ticket, can_access_ticket, sync_ticket_expiration


def _get_accessible_ticket(request, identifier):
    qs = Ticket.objects.select_related('source_station', 'destination_station', 'passenger', 'journey')
    if str(identifier).isdigit():
        ticket = get_object_or_404(qs, pk=int(identifier))
    else:
        ticket = get_object_or_404(qs, ticket_reference=str(identifier).upper())

    if not can_access_ticket(request, ticket):
        raise PermissionDenied('You do not have permission to access this ticket.')
    return sync_ticket_expiration(ticket)


class TicketBookAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = TicketBookSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            ticket, fare_data = book_ticket(
                passenger=request.user,
                source_station=data['source_station'],
                destination_station=data['destination_station'],
                journey_date=data['journey_date'],
                passenger_count=data['passenger_count'],
                trip_type=data.get('trip_type', 'SINGLE'),
                promo_code=data.get('promo_code', ''),
                ip_address=get_client_ip(request),
            )
        except (TicketServiceError, FareCalculationError) as exc:
            return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        return Response(
            {
                'message': 'Ticket reservation created. Complete simulated payment to issue QR.',
                'ticket': TicketSerializer(ticket, context={'request': request}).data,
            },
            status=status.HTTP_201_CREATED,
        )


class TicketListAPIView(generics.ListAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = TicketSerializer

    def get_queryset(self):
        user = self.request.user
        qs = Ticket.objects.select_related('source_station', 'destination_station', 'passenger', 'journey')
        if not user_has_role(user, 'ADMIN'):
            qs = qs.filter(passenger=user)

        status_filter = self.request.query_params.get('status', '').strip().upper()
        if status_filter:
            qs = qs.filter(status=status_filter)
        q = self.request.query_params.get('q', '').strip()
        if q:
            qs = qs.filter(
                Q(ticket_reference__icontains=q)
                | Q(source_station__station_name__icontains=q)
                | Q(destination_station__station_name__icontains=q)
            )
        return qs.order_by('-created_at')


class TicketDetailAPIView(APIView):
    permission_classes = [AllowAny]

    def get(self, request, pk):
        if not request.user.is_authenticated and not request.session.get('guest_tickets'):
            return Response({'error': 'Authentication required.'}, status=status.HTTP_401_UNAUTHORIZED)
        ticket = _get_accessible_ticket(request, pk)
        return Response(TicketSerializer(ticket, context={'request': request}).data)


class TicketQRAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        ticket = _get_accessible_ticket(request, pk)
        if not ticket.qr_image:
            return Response(
                {'error': 'QR ticket is not available until payment succeeds.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if request.query_params.get('download') == '1':
            return FileResponse(
                ticket.qr_image.open('rb'),
                content_type='image/png',
                as_attachment=True,
                filename=f'{ticket.ticket_reference}.png',
            )
        return Response(
            {
                'ticket_reference': ticket.ticket_reference,
                'status': ticket.status,
                'valid_from': ticket.valid_from,
                'valid_until': ticket.valid_until,
                'qr_image_url': request.build_absolute_uri(ticket.qr_image.url),
            }
        )


class TicketLiveJourneyAPIView(APIView):
    permission_classes = [AllowAny]

    def get(self, request, pk):
        if not request.user.is_authenticated and not request.session.get('guest_tickets'):
            return Response({'error': 'Authentication required.'}, status=status.HTTP_401_UNAUTHORIZED)
        ticket = _get_accessible_ticket(request, pk)
        return Response(get_ticket_live_journey(ticket))
