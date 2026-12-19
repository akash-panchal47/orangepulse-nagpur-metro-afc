from django.contrib import admin
from fares.models import FareRule, PromoCode


@admin.register(FareRule)
class FareRuleAdmin(admin.ModelAdmin):
    list_display = ('name', 'minimum_fare', 'per_station_rate', 'return_discount_percent', 'wallet_discount_percent', 'max_journey_minutes', 'is_active')
    list_filter = ('is_active',)


@admin.register(PromoCode)
class PromoCodeAdmin(admin.ModelAdmin):
    list_display = ('code', 'discount_percent', 'max_discount_amount', 'is_active', 'valid_until')
    list_filter = ('is_active',)
