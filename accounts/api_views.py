"""REST API views for authentication."""

from django.contrib.auth import login, logout
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from accounts.serializers import LoginSerializer, RegisterSerializer
from accounts.services import (
    LoginRateLimitExceeded,
    check_login_rate_limit,
    clear_failed_login,
    record_failed_login,
)
from reports.services import get_client_ip, log_audit


class RegisterAPIView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = RegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        login(request, user)
        log_audit(
            actor=user,
            action='PASSENGER_REGISTERED',
            target_model='CustomUser',
            target_id=user.pk,
            ip_address=get_client_ip(request),
        )
        return Response(
            {
                'message': 'Registration successful.',
                'user': {
                    'id': user.pk,
                    'username': user.username,
                    'email': user.email,
                    'role': user.role,
                },
            },
            status=status.HTTP_201_CREATED,
        )


class LoginAPIView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        identifier = str(request.data.get('username', '')).strip()
        client_ip = get_client_ip(request)
        try:
            check_login_rate_limit(client_ip, identifier)
        except LoginRateLimitExceeded as exc:
            log_audit(
                actor=None,
                action='LOGIN_RATE_LIMITED',
                target_model='CustomUser',
                target_id=identifier,
                ip_address=client_ip,
            )
            return Response({'error': str(exc)}, status=status.HTTP_429_TOO_MANY_REQUESTS)

        serializer = LoginSerializer(data=request.data)
        if not serializer.is_valid():
            record_failed_login(client_ip, identifier)
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        clear_failed_login(client_ip, identifier)
        user = serializer.validated_data['user']
        login(request, user)
        log_audit(
            actor=user,
            action='USER_LOGIN',
            target_model='CustomUser',
            target_id=user.pk,
            station=user.assigned_station,
            ip_address=client_ip,
        )
        return Response(
            {
                'message': 'Login successful.',
                'user': {
                    'id': user.pk,
                    'username': user.username,
                    'email': user.email,
                    'role': user.role,
                    'assigned_station_id': user.assigned_station_id,
                },
            }
        )


class LogoutAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        user = request.user
        log_audit(
            actor=user,
            action='USER_LOGOUT',
            target_model='CustomUser',
            target_id=user.pk,
            ip_address=get_client_ip(request),
        )
        logout(request)
        return Response({'message': 'Logged out successfully.'})
