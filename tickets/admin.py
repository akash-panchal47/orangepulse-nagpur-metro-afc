from django.contrib import admin
from tickets.models import QRToken, Ticket


@admin.register(Ticket)
class TicketAdmin(admin.ModelAdmin):
    list_display = ('ticket_reference', 'passenger', 'source_station', 'destination_station', 'total_fare', 'status', 'journey_date')
    list_filter = ('status', 'journey_date')
    search_fields = ('ticket_reference', 'passenger__username')


@admin.register(QRToken)
class QRTokenAdmin(admin.ModelAdmin):
    list_display = ('ticket', 'token_prefix', 'is_active', 'expires_at', 'used_at')
    list_filter = ('is_active',)
