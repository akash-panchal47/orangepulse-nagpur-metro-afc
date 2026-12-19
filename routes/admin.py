from django.contrib import admin
from routes.models import MetroRoute, RouteStation


class RouteStationInline(admin.TabularInline):
    model = RouteStation
    extra = 1


@admin.register(MetroRoute)
class MetroRouteAdmin(admin.ModelAdmin):
    list_display = ('route_name', 'route_code', 'line_color', 'is_active')
    list_filter = ('is_active',)
    inlines = [RouteStationInline]
