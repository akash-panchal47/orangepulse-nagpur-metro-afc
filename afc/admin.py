from django.contrib import admin
from afc.models import Gate, GateCommand, GateTransaction


@admin.register(Gate)
class GateAdmin(admin.ModelAdmin):
    list_display = ('gate_code', 'station', 'gate_type', 'status', 'entry_counter', 'exit_counter', 'last_validation_result')
    list_filter = ('gate_type', 'status', 'station')


@admin.register(GateCommand)
class GateCommandAdmin(admin.ModelAdmin):
    list_display = ('command_id', 'gate', 'command_type', 'status', 'issued_by', 'created_at')
    list_filter = ('command_type', 'status')


@admin.register(GateTransaction)
class GateTransactionAdmin(admin.ModelAdmin):
    list_display = ('transaction_ref', 'gate', 'station', 'ticket', 'transaction_type', 'result', 'created_at')
    list_filter = ('transaction_type', 'result', 'station')
