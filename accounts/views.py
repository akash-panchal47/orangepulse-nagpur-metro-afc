"""Web views for authentication, registration, profile, and role-based redirects."""

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from accounts.forms import (
    MetroLoginForm,
    PassengerProfileForm,
    PassengerRegisterForm,
    StyledPasswordChangeForm,
)
from accounts.models import CustomUser, PassengerProfile
from accounts.services import (
    LoginRateLimitExceeded,
    check_login_rate_limit,
    clear_failed_login,
    record_failed_login,
)
from config.permissions import user_has_role
from reports.services import get_client_ip, log_audit


def register_view(request):
    if request.user.is_authenticated:
        return redirect('accounts:post_login_redirect')

    if request.method == 'POST':
        form = PassengerRegisterForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            log_audit(
                actor=user,
                action='PASSENGER_REGISTERED',
                target_model='CustomUser',
                target_id=user.pk,
                ip_address=get_client_ip(request),
            )
            messages.success(request, 'Welcome to MetroFlow AFC! Your passenger account is ready.')
            return redirect('tickets:book')
    else:
        form = PassengerRegisterForm()
    return render(request, 'accounts/register.html', {'form': form})


def login_view(request):
    if request.user.is_authenticated:
        if request.GET.get('switch') == '1':
            logout(request)
            messages.info(request, 'Signed out so you can switch accounts.')
        else:
            return redirect('accounts:post_login_redirect')

    if request.method == 'POST':
        post_data = request.POST.copy()
        identifier = post_data.get('username', '').strip()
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
            form = MetroLoginForm(request)
            form.add_error(None, str(exc))
            return render(request, 'accounts/login.html', {'form': form}, status=429)

        if '@' in identifier:
            matched = CustomUser.objects.filter(email__iexact=identifier).first()
            if matched:
                post_data['username'] = matched.username

        form = MetroLoginForm(request, data=post_data)
        if form.is_valid():
            clear_failed_login(client_ip, identifier)
            user = form.get_user()
            login(request, user)
            log_audit(
                actor=user,
                action='USER_LOGIN',
                target_model='CustomUser',
                target_id=user.pk,
                station=user.assigned_station,
                ip_address=client_ip,
            )
            messages.success(request, f'Signed in as {user.get_full_name() or user.username}.')
            next_url = request.GET.get('next')
            if next_url and next_url.startswith('/'):
                return redirect(next_url)
            return redirect('accounts:post_login_redirect')
        record_failed_login(client_ip, identifier)
    else:
        form = MetroLoginForm(request)

    return render(request, 'accounts/login.html', {'form': form, 'show_demo_shortcuts': settings.DEBUG})


@login_required
def logout_view(request):
    if request.method == 'POST':
        log_audit(
            actor=request.user,
            action='USER_LOGOUT',
            target_model='CustomUser',
            target_id=request.user.pk,
            ip_address=get_client_ip(request),
        )
        logout(request)
        messages.info(request, 'You have been signed out safely.')
        return redirect('home')
    return redirect('home')


@login_required
def post_login_redirect(request):
    if user_has_role(request.user, 'ADMIN'):
        return redirect('dashboard:admin_home')
    if user_has_role(request.user, 'AFC_OPERATOR'):
        return redirect('afc:operator_console')
    return redirect('tickets:my_tickets')


@login_required
def profile_view(request):
    profile, _ = PassengerProfile.objects.get_or_create(
        user=request.user,
        defaults={'full_name': request.user.get_full_name() or request.user.username, 'phone': request.user.phone},
    )
    if request.method == 'POST':
        form = PassengerProfileForm(request.POST, instance=profile, user=request.user)
        if form.is_valid():
            form.save()
            log_audit(
                actor=request.user,
                action='PROFILE_UPDATED',
                target_model='PassengerProfile',
                target_id=profile.pk,
                ip_address=get_client_ip(request),
            )
            messages.success(request, 'Your profile has been updated.')
            return redirect('accounts:profile')
    else:
        form = PassengerProfileForm(instance=profile, user=request.user)
    return render(request, 'passenger/profile.html', {'form': form, 'profile': profile})


@login_required
def change_password_view(request):
    if request.method == 'POST':
        form = StyledPasswordChangeForm(request.user, request.POST)
        if form.is_valid():
            user = form.save()
            update_session_auth_hash(request, user)
            log_audit(
                actor=user,
                action='PASSWORD_CHANGED',
                target_model='CustomUser',
                target_id=user.pk,
                ip_address=get_client_ip(request),
            )
            messages.success(request, 'Your password was updated successfully.')
            return redirect('accounts:profile')
    else:
        form = StyledPasswordChangeForm(request.user)
    return render(request, 'passenger/change_password.html', {'form': form})
