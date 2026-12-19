from django.contrib import admin
from payments.models import MetroWallet, Payment, WalletTransaction


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ('payment_reference', 'ticket', 'passenger', 'amount', 'payment_method', 'status', 'is_demo', 'created_at')
    list_filter = ('status', 'payment_method', 'payment_type')
    search_fields = ('payment_reference', 'ticket__ticket_reference')


@admin.register(MetroWallet)
class MetroWalletAdmin(admin.ModelAdmin):
    list_display = ('card_number', 'user', 'balance', 'is_active', 'updated_at')
    search_fields = ('card_number', 'user__username')


@admin.register(WalletTransaction)
class WalletTransactionAdmin(admin.ModelAdmin):
    list_display = ('reference', 'wallet', 'tx_type', 'amount', 'balance_after', 'created_at')
    list_filter = ('tx_type',)
