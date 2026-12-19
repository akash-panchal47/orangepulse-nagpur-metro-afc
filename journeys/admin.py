from django.contrib import admin
from journeys.models import Journey


@admin.register(Journey)
class JourneyAdmin(admin.ModelAdmin):
    list_display = ('ticket', 'booked_source', 'booked_destination', 'actual_entry_station', 'actual_exit_station', 'status')
    list_filter = ('status',)
