"""Serializers for AFC gate validation and simulator commands."""

from rest_framework import serializers
from afc.models import Gate, GateCommand, GateTransaction


class GateScanRequestSerializer(serializers.Serializer):
    gate_id = serializers.IntegerField()
    station_id = serializers.IntegerField(required=False, allow_null=True)
    qr_payload = serializers.CharField(required=False, allow_blank=True, default='')
    ticket_reference = serializers.CharField(required=False, allow_blank=True, default='')

    def validate(self, attrs):
        if not attrs.get('qr_payload', '').strip() and not attrs.get('ticket_reference', '').strip():
            raise serializers.ValidationError('Provide either qr_payload or ticket_reference.')
        return attrs


class ExitResolveSerializer(serializers.Serializer):
    gate_id = serializers.IntegerField(required=False, allow_null=True)
    station_id = serializers.IntegerField(required=False, allow_null=True)
    ticket_reference = serializers.CharField()
    collect_excess_fare = serializers.BooleanField(default=True)
    notes = serializers.CharField(required=False, allow_blank=True, default='')


class GateCommandRequestSerializer(serializers.Serializer):
    command_type = serializers.ChoiceField(choices=GateCommand.CommandType.choices)
    idempotency_key = serializers.CharField(max_length=64, required=False, allow_blank=True, default='')
    notes = serializers.CharField(max_length=255, required=False, allow_blank=True, default='')


class GateSerializer(serializers.ModelSerializer):
    station_name = serializers.CharField(source='station.station_name', read_only=True)
    station_code = serializers.CharField(source='station.station_code', read_only=True)
    last_ticket_reference = serializers.CharField(source='last_scanned_ticket.ticket_reference', read_only=True)

    class Meta:
        model = Gate
        fields = [
            'id',
            'gate_code',
            'station',
            'station_name',
            'station_code',
            'gate_type',
            'status',
            'last_ticket_reference',
            'last_validation_result',
            'last_validation_message',
            'last_transaction_at',
            'entry_counter',
            'exit_counter',
            'hardware_node_id',
            'api_capabilities',
            'updated_at',
        ]


class GateTransactionSerializer(serializers.ModelSerializer):
    gate_code = serializers.CharField(source='gate.gate_code', read_only=True)
    station_name = serializers.CharField(source='station.station_name', read_only=True)
    ticket_reference = serializers.CharField(source='ticket.ticket_reference', read_only=True)
    operator_username = serializers.CharField(source='operator.username', read_only=True)

    class Meta:
        model = GateTransaction
        fields = [
            'id',
            'transaction_ref',
            'gate',
            'gate_code',
            'station',
            'station_name',
            'ticket_reference',
            'operator_username',
            'transaction_type',
            'result',
            'failure_reason',
            'created_at',
        ]
