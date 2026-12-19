from django.contrib import admin
from stations.models import Station


@admin.register(Station)
class StationAdmin(admin.ModelAdmin):
    list_display = ('station_id', 'station_name', 'station_code', 'colony_name', 'taluka', 'district', 'is_active', 'is_popular')
    list_filter = ('is_active', 'is_popular', 'district', 'taluka')
    search_fields = ('station_name', 'station_code', 'colony_name', 'taluka', 'district', 'location')
