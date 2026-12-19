from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from accounts.models import CustomUser, PassengerProfile


@admin.register(CustomUser)
class CustomUserAdmin(UserAdmin):
    list_display = ('username', 'email', 'role', 'assigned_station', 'is_active')
    list_filter = ('role', 'is_active', 'assigned_station')
    fieldsets = UserAdmin.fieldsets + (
        ('MetroFlow Role & Assignment', {'fields': ('role', 'phone', 'assigned_station')}),
    )


@admin.register(PassengerProfile)
class PassengerProfileAdmin(admin.ModelAdmin):
    list_display = ('full_name', 'user', 'phone', 'created_at')
    search_fields = ('full_name', 'user__username', 'phone')
