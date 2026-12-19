"""Admin portal forms for Stations, Routes, RouteStations, and FareRules."""

from django import forms
from fares.models import FareRule, PromoCode
from routes.models import MetroRoute, RouteStation
from stations.models import Station


class StationForm(forms.ModelForm):
    class Meta:
        model = Station
        fields = [
            'station_name',
            'station_code',
            'colony_name',
            'taluka',
            'district',
            'location',
            'description',
            'is_active',
            'is_popular',
        ]
        widgets = {
            'station_name': forms.TextInput(attrs={'class': 'form-control form-control-sm', 'placeholder': 'e.g. Zero Mile Freedom Park'}),
            'station_code': forms.TextInput(attrs={'class': 'form-control form-control-sm text-uppercase', 'placeholder': 'e.g. ZML'}),
            'colony_name': forms.TextInput(attrs={'class': 'form-control form-control-sm', 'placeholder': 'e.g. Civil Lines / Sitabuldi'}),
            'taluka': forms.TextInput(attrs={'class': 'form-control form-control-sm', 'placeholder': 'e.g. Nagpur Urban / Hingna'}),
            'district': forms.TextInput(attrs={'class': 'form-control form-control-sm', 'placeholder': 'e.g. Nagpur'}),
            'location': forms.TextInput(attrs={'class': 'form-control form-control-sm', 'placeholder': 'Landmark, Area, Nagpur, Maharashtra'}),
            'description': forms.Textarea(attrs={'class': 'form-control form-control-sm', 'rows': 2}),
            'is_active': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'is_popular': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }


class MetroRouteForm(forms.ModelForm):
    class Meta:
        model = MetroRoute
        fields = ['route_name', 'route_code', 'line_color', 'description', 'is_active']
        widgets = {
            'route_name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. Aqua Line'}),
            'route_code': forms.TextInput(attrs={'class': 'form-control text-uppercase', 'placeholder': 'e.g. AQUA'}),
            'line_color': forms.TextInput(attrs={'class': 'form-control form-control-color', 'type': 'color'}),
            'description': forms.Textarea(attrs={'class': 'form-control', 'rows': 2}),
            'is_active': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }


class RouteStationForm(forms.ModelForm):
    class Meta:
        model = RouteStation
        fields = ['station', 'sequence_number', 'distance_from_origin']
        widgets = {
            'station': forms.Select(attrs={'class': 'form-select'}),
            'sequence_number': forms.NumberInput(attrs={'class': 'form-control', 'min': 1}),
            'distance_from_origin': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01', 'min': 0}),
        }

    def __init__(self, *args, **kwargs):
        self.route = kwargs.pop('route', None)
        super().__init__(*args, **kwargs)
        self.fields['station'].queryset = Station.objects.order_by('station_name')

    def clean(self):
        cleaned = super().clean()
        if self.route:
            station = cleaned.get('station')
            seq = cleaned.get('sequence_number')
            if station and RouteStation.objects.filter(route=self.route, station=station).exclude(pk=self.instance.pk).exists():
                self.add_error('station', 'This station is already assigned to this route.')
            if seq and RouteStation.objects.filter(route=self.route, sequence_number=seq).exclude(pk=self.instance.pk).exists():
                self.add_error('sequence_number', f'Sequence #{seq} is already taken on this route.')
        return cleaned


class FareRuleForm(forms.ModelForm):
    class Meta:
        model = FareRule
        fields = [
            'name',
            'minimum_fare',
            'per_station_rate',
            'distance_rate',
            'maximum_fare',
            'transfer_surcharge',
            'return_discount_percent',
            'wallet_discount_percent',
            'max_journey_minutes',
            'overstay_penalty_per_hour',
            'effective_from',
            'is_active',
        ]
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-control form-control-sm'}),
            'minimum_fare': forms.NumberInput(attrs={'class': 'form-control form-control-sm', 'step': '0.50'}),
            'per_station_rate': forms.NumberInput(attrs={'class': 'form-control form-control-sm', 'step': '0.50'}),
            'distance_rate': forms.NumberInput(attrs={'class': 'form-control form-control-sm', 'step': '0.50'}),
            'maximum_fare': forms.NumberInput(attrs={'class': 'form-control form-control-sm', 'step': '0.50'}),
            'transfer_surcharge': forms.NumberInput(attrs={'class': 'form-control form-control-sm', 'step': '0.50'}),
            'return_discount_percent': forms.NumberInput(attrs={'class': 'form-control form-control-sm', 'step': '0.50'}),
            'wallet_discount_percent': forms.NumberInput(attrs={'class': 'form-control form-control-sm', 'step': '0.50'}),
            'max_journey_minutes': forms.NumberInput(attrs={'class': 'form-control form-control-sm'}),
            'overstay_penalty_per_hour': forms.NumberInput(attrs={'class': 'form-control form-control-sm', 'step': '0.50'}),
            'effective_from': forms.DateTimeInput(attrs={'class': 'form-control form-control-sm', 'type': 'datetime-local'}, format='%Y-%m-%dT%H:%M'),
            'is_active': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }


class PromoCodeForm(forms.ModelForm):
    class Meta:
        model = PromoCode
        fields = ['code', 'description', 'discount_percent', 'max_discount_amount', 'is_active']
        widgets = {
            'code': forms.TextInput(attrs={'class': 'form-control form-control-sm text-uppercase', 'placeholder': 'e.g. NAGPUR10'}),
            'description': forms.TextInput(attrs={'class': 'form-control form-control-sm'}),
            'discount_percent': forms.NumberInput(attrs={'class': 'form-control form-control-sm', 'step': '0.50'}),
            'max_discount_amount': forms.NumberInput(attrs={'class': 'form-control form-control-sm', 'step': '1.00'}),
            'is_active': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }
