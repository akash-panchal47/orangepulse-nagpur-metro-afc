"""Django forms for passenger registration, login, and profile management."""

from django import forms
from django.contrib.auth.forms import AuthenticationForm, PasswordChangeForm
from django.contrib.auth.password_validation import validate_password
from accounts.models import CustomUser, PassengerProfile


class PassengerRegisterForm(forms.Form):
    username = forms.CharField(
        max_length=150,
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Choose a username'}),
    )
    email = forms.EmailField(
        widget=forms.EmailField.widget(attrs={'class': 'form-control', 'placeholder': 'you@example.com'}),
    )
    full_name = forms.CharField(
        max_length=150,
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Full Name'}),
    )
    phone = forms.CharField(
        max_length=20,
        required=False,
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': '+91 98765 43210'}),
    )
    password = forms.CharField(
        widget=forms.PasswordInput(attrs={'class': 'form-control', 'placeholder': 'Minimum 8 characters'}),
    )
    confirm_password = forms.CharField(
        widget=forms.PasswordInput(attrs={'class': 'form-control', 'placeholder': 'Confirm password'}),
    )

    def clean_username(self):
        val = self.cleaned_data['username'].strip()
        if CustomUser.objects.filter(username__iexact=val).exists():
            raise forms.ValidationError('This username is already taken.')
        return val

    def clean_email(self):
        val = self.cleaned_data['email'].strip().lower()
        if CustomUser.objects.filter(email__iexact=val).exists():
            raise forms.ValidationError('An account with this email already exists.')
        return val

    def clean(self):
        cleaned = super().clean()
        pw = cleaned.get('password')
        cpw = cleaned.get('confirm_password')
        if pw and cpw and pw != cpw:
            self.add_error('confirm_password', 'Passwords do not match.')
        if pw:
            validate_password(pw)
        return cleaned

    def save(self):
        cd = self.cleaned_data
        parts = cd['full_name'].strip().split(' ', 1)
        user = CustomUser.objects.create_user(
            username=cd['username'],
            email=cd['email'],
            password=cd['password'],
            role=CustomUser.Role.PASSENGER,
            phone=cd.get('phone', ''),
            first_name=parts[0],
            last_name=parts[1] if len(parts) > 1 else '',
        )
        PassengerProfile.objects.create(
            user=user,
            full_name=cd['full_name'].strip(),
            phone=cd.get('phone', ''),
        )
        return user


class MetroLoginForm(AuthenticationForm):
    username = forms.CharField(
        label='Username or Email',
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Enter username or email', 'autofocus': True}),
    )
    password = forms.CharField(
        widget=forms.PasswordInput(attrs={'class': 'form-control', 'placeholder': 'Enter password'}),
    )


class PassengerProfileForm(forms.ModelForm):
    email = forms.EmailField(widget=forms.EmailInput(attrs={'class': 'form-control'}))

    class Meta:
        model = PassengerProfile
        fields = ['full_name', 'phone', 'date_of_birth', 'address', 'emergency_contact']
        widgets = {
            'full_name': forms.TextInput(attrs={'class': 'form-control'}),
            'phone': forms.TextInput(attrs={'class': 'form-control'}),
            'date_of_birth': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
            'address': forms.Textarea(attrs={'class': 'form-control', 'rows': 2}),
            'emergency_contact': forms.TextInput(attrs={'class': 'form-control'}),
        }

    def __init__(self, *args, **kwargs):
        self.user = kwargs.pop('user')
        super().__init__(*args, **kwargs)
        self.fields['email'].initial = self.user.email

    def clean_email(self):
        email = self.cleaned_data['email'].strip().lower()
        if CustomUser.objects.filter(email__iexact=email).exclude(pk=self.user.pk).exists():
            raise forms.ValidationError('Another account already uses this email.')
        return email

    def save(self, commit=True):
        profile = super().save(commit=False)
        self.user.email = self.cleaned_data['email']
        self.user.phone = self.cleaned_data.get('phone', '')
        parts = self.cleaned_data['full_name'].strip().split(' ', 1)
        self.user.first_name = parts[0]
        self.user.last_name = parts[1] if len(parts) > 1 else ''
        if commit:
            self.user.save()
            profile.save()
        return profile


class StyledPasswordChangeForm(PasswordChangeForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs['class'] = 'form-control'
