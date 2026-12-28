# Docs: docs/01-project-structure.md → "Directory Layout" (core/context_processors.py)
from django.conf import settings


def site_context(request):
    return {
        'site_name': settings.SITE_NAME,
        'site_url': settings.SITE_URL,
        'site_description': settings.SITE_DESCRIPTION,
        'ga_measurement_id': settings.GA_MEASUREMENT_ID,
    }
