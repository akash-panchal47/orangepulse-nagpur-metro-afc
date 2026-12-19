"""Station service helpers, including default AFC gate provisioning."""

from afc.models import Gate


def ensure_default_gates_for_station(station):
    """Ensure a station has at least one default ENTRY and EXIT gate for AFC operations."""
    created_gates = []
    for gate_type, suffix in [(Gate.GateType.ENTRY, 'ENT-01'), (Gate.GateType.EXIT, 'EXT-01')]:
        if not Gate.objects.filter(station=station, gate_type=gate_type).exists():
            gate_code = f"{station.station_code}-{suffix}"
            gate, created = Gate.objects.get_or_create(
                gate_code=gate_code,
                defaults={
                    'station': station,
                    'gate_type': gate_type,
                    'status': Gate.Status.CLOSED,
                    'hardware_node_id': f'ESP32-SIM-{gate_code}',
                    'api_capabilities': {
                        'protocol': 'SIMULATED_V1',
                        'esp32_ready': True,
                        'sensor': 'IR_BEAM',
                    },
                },
            )
            if created:
                created_gates.append(gate)
    return created_gates
