"""Read-only readiness check for organizational submission location snapshots."""

import json
from collections import Counter

from django.conf import settings
from django.core.management.base import BaseCommand

from corehq.apps.locations.submission import get_location_session_snapshot
from corehq.apps.users.models import CommCareUser


class Command(BaseCommand):
    help = 'Inspect active mobile workers primary site assignments without changing data.'

    def add_arguments(self, parser):
        parser.add_argument('domain')

    def handle(self, domain, **options):
        workers = []
        for user in CommCareUser.by_domain(domain, is_active=True):
            snapshot = get_location_session_snapshot(user, domain)
            workers.append({'username': user.username, **snapshot})
        self.stdout.write(json.dumps({
            'domain': domain,
            'capture_enabled': getattr(settings, 'COLLECTRA_CAPTURE_ORGANIZATIONAL_LOCATION', False),
            'active_mobile_workers': len(workers),
            'assignment_status_counts': dict(Counter(w['collectra_location_status'] for w in workers)),
            'workers': workers,
            'note': 'Read only. Case-sharing groups are not organizational site assignments.',
        }, indent=2))
