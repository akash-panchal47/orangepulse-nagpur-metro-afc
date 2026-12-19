"""Serializers for authentication and passenger registration APIs."""

from django.contrib.auth import authenticate
from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers
from accounts.models import CustomUser, PassengerProfile


class RegisterSerializer(serializers.Serializer):
    username = serializers.CharField(max_length=150)
    email = serializers.EmailField()
    full_name = serializers.CharField(max_length=150)
    phone = serializers.CharField(max_length=20, required=False, allow_blank=True, default='')
    password = serializers.CharField(write_only=True, min_length=8)
    confirm_password = serializers.CharField(write_only=True, min_length=8)

    def validate_username(self, value):
        val = value.strip()
        if CustomUser.objects.filter(username__iexact=val).exists():
            raise serializers.ValidationError('A user with this username already exists.')
        return val

    def validate_email(self, value):
        val = value.strip().lower()
        if CustomUser.objects.filter(email__iexact=val).exists():
            raise serializers.ValidationError('An account with this email already exists.')
        return val

    def validate(self, attrs):
        if attrs['password'] != attrs['confirm_password']:
            raise serializers.ValidationError({'confirm_password': 'Passwords do not match.'})
        validate_password(attrs['password'])
        return attrs

    def create(self, validated_data):
        # Always force PASSENGER role on public registration; never trust browser role input.
        user = CustomUser.objects.create_user(
            username=validated_data['username'],
            email=validated_data['email'],
            password=validated_data['password'],
            role=CustomUser.Role.PASSENGER,
            phone=validated_data.get('phone', ''),
            first_name=validated_data['full_name'].split(' ')[0],
            last_name=' '.join(validated_data['full_name'].split(' ')[1:]),
        )
        PassengerProfile.objects.create(
            user=user,
            full_name=validated_data['full_name'],
            phone=validated_data.get('phone', ''),
        )
        return user


class LoginSerializer(serializers.Serializer):
    username = serializers.CharField()
    password = serializers.CharField(write_only=True)

    def validate(self, attrs):
        username = attrs['username'].strip()
        password = attrs['password']
        user = authenticate(username=username, password=password)
        if not user:
            # Allow login by email as well
            by_email = CustomUser.objects.filter(email__iexact=username).first()
            if by_email:
                user = authenticate(username=by_email.username, password=password)
        if not user:
            raise serializers.ValidationError('Invalid username/email or password.')
        if not user.is_active:
            raise serializers.ValidationError('This account has been deactivated.')
        attrs['user'] = user
        return attrs
