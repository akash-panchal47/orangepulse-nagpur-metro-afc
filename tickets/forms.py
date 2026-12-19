"""Forms for passenger ticket booking."""

from django import forms
from django.utils import timezone
from stations.models import Station


class TicketBookingForm(forms.Form):
    source_station = forms.ModelChoiceField(
        queryset=Station.objects.filter(is_active=True).order_by('station_name'),
        empty_label='Select Origin Station',
        widget=forms.Select(attrs={'class': 'form-select form-select-sm', 'id': 'id_source_station'}),
    )
    destination_station = forms.ModelChoiceField(
        queryset=Station.objects.filter(is_active=True).order_by('station_name'),
        empty_label='Select Destination Station',
        widget=forms.Select(attrs={'class': 'form-select form-select-sm', 'id': 'id_destination_station'}),
    )
    journey_date = forms.DateField(
        initial=timezone.localdate,
        widget=forms.DateInput(attrs={'class': 'form-control form-control-sm', 'type': 'date', 'id': 'id_journey_date'}),
    )
    passenger_count = forms.IntegerField(
        min_value=1,
        max_value=10,
        initial=1,
        widget=forms.NumberInput(attrs={'class': 'form-control form-control-sm', 'min': 1, 'max': 10, 'id': 'id_passenger_count'}),
    )
    trip_type = forms.ChoiceField(
        choices=[('SINGLE', 'One-Way (Jana)'), ('RETURN', 'Round Trip (Jana + Aana)')],
        initial='SINGLE',
        widget=forms.RadioSelect(attrs={'class': 'form-check-input'}),
    )
    promo_code = forms.CharField(
        max_length=24,
        required=False,
        widget=forms.TextInput(attrs={'class': 'form-control form-control-sm text-uppercase', 'placeholder': 'Optional promo (e.g. NAGPUR10)', 'id': 'id_promo_code'}),
    )
    guest_name = forms.CharField(
        max_length=120,
        required=False,
        widget=forms.TextInput(attrs={'class': 'form-control form-control-sm', 'placeholder': 'Commuter Name (optional)', 'id': 'id_guest_name'}),
    )
    guest_phone = forms.CharField(
        max_length=20,
        required=False,
        widget=forms.TextInput(attrs={'class': 'form-control form-control-sm', 'placeholder': 'Mobile e.g. 9823011223 (for quick lookup)', 'id': 'id_guest_phone'}),
    )

    def clean(self):
        cleaned = super().clean()
        src = cleaned.get('source_station')
        dest = cleaned.get('destination_station')
        jdate = cleaned.get('journey_date')
        if src and dest and src.pk == dest.pk:
            self.add_error('destination_station', 'Source and destination stations cannot be the same.')
        if jdate and jdate < timezone.localdate():
            self.add_error('journey_date', 'Journey date cannot be in the past.')
        return cleaned
