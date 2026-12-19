"""Global template context processors for OrangePulse AFC."""


def metroflow_globals(request):
    return {
        'BRAND_NAME': 'OrangePulse AFC',
        'BRAND_SHORT': 'OrangePulse',
        'BRAND_TAGLINE': 'Nagpur Smart Metro & Live AFC Transit Grid',
    }
