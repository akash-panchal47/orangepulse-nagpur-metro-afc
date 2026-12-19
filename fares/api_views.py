"""REST API views for fare calculation."""

from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from fares.serializers import FareCalculateRequestSerializer
from fares.services import FareCalculationError, calculate_fare


class FareCalculateAPIView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = FareCalculateRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            result = calculate_fare(
                data['source_station'],
                data['destination_station'],
                data['passenger_count'],
                trip_type=data.get('trip_type', 'SINGLE'),
                promo_code=data.get('promo_code', ''),
            )
        except FareCalculationError as exc:
            return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        route_res = result['route_result']
        return Response(
            {
                'source_station': {
                    'station_id': data['source_station'].pk,
                    'station_name': data['source_station'].station_name,
                    'station_code': data['source_station'].station_code,
                    'colony_name': data['source_station'].colony_name,
                    'taluka': data['source_station'].taluka,
                },
                'destination_station': {
                    'station_id': data['destination_station'].pk,
                    'station_name': data['destination_station'].station_name,
                    'station_code': data['destination_station'].station_code,
                    'colony_name': data['destination_station'].colony_name,
                    'taluka': data['destination_station'].taluka,
                },
                'passenger_count': result['passenger_count'],
                'trip_type': result['trip_type'],
                'unit_fare': str(result['unit_fare']),
                'gross_fare': str(result['gross_fare']),
                'return_discount': str(result['return_discount']),
                'promo_discount': str(result['promo_discount']),
                'discount_amount': str(result['discount_amount']),
                'promo_code': result['promo_code'],
                'total_fare': str(result['total_fare']),
                'wallet_discount_percent': str(result['wallet_discount_percent']),
                'wallet_payable': str(result['wallet_payable']),
                'estimated_minutes': result['estimated_minutes'],
                'next_train_mins': result['next_train_mins'],
                'station_hops': result['station_hops'],
                'transfers_count': result['transfers_count'],
                'distance_km': str(result['distance_km']),
                'route_summary': result['route_summary'],
                'path_stations': [
                    {
                        'station_id': s.pk,
                        'station_name': s.station_name,
                        'station_code': s.station_code,
                    }
                    for s in route_res.path_stations
                ],
                'segments': [
                    {
                        'route_name': seg['route'].route_name,
                        'route_code': seg['route'].route_code,
                        'line_color': seg['route'].line_color,
                        'stations': [
                            {
                                'station_id': s.pk,
                                'station_name': s.station_name,
                                'station_code': s.station_code,
                            }
                            for s in seg['stations']
                        ],
                    }
                    for seg in route_res.segments
                ],
                'breakdown': {
                    'base_fare': str(result['breakdown']['base_fare']),
                    'extra_hops': result['breakdown']['extra_hops'],
                    'hop_charge': str(result['breakdown']['hop_charge']),
                    'distance_charge': str(result['breakdown']['distance_charge']),
                    'transfer_charge': str(result['breakdown']['transfer_charge']),
                    'max_capped': result['breakdown']['max_capped'],
                    'rule_name': result['fare_rule'].name,
                },
            }
        )
