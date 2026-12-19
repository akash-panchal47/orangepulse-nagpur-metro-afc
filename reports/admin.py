from django.contrib import admin
from reports.models import AuditLog


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ('action', 'actor', 'target_model', 'target_id', 'station', 'created_at')
    list_filter = ('action', 'station')
    search_fields = ('action', 'target_id', 'actor__username')
