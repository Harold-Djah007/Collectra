"""Add snapshot field mappings without rebuilding or deleting the form index."""

import json

from django.core.management.base import BaseCommand, CommandError

from corehq.apps.es.client import manager
from corehq.apps.es.const import HQ_FORMS_INDEX_NAME, HQ_FORMS_SECONDARY_INDEX_NAME
from corehq.apps.locations.submission import LOCATION_SNAPSHOT_FIELDS


class Command(BaseCommand):
    help = 'Preview or apply additive organizational site mappings to the configured form indices.'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true')

    def handle(self, **options):
        plans = []
        fields = {field: {'type': 'keyword'} for field in LOCATION_SNAPSHOT_FIELDS}
        for index in dict.fromkeys(filter(None, [HQ_FORMS_INDEX_NAME, HQ_FORMS_SECONDARY_INDEX_NAME])):
            existing = manager.index_get_mapping(index, 'xform')
            if not existing:
                raise CommandError(f'Form index {index} is missing; initialize the normal form index first.')
            meta = existing.get('properties', {}).get('form', {}).get('properties', {}).get('meta', {})
            for field in fields:
                current = meta.get('properties', {}).get(field)
                if current and current.get('type') != 'keyword':
                    raise CommandError(f'{index}: {field} has an incompatible mapping; no changes applied.')
            mapping = {'properties': {'form': {'properties': {'meta': {'properties': fields}}}}}
            if '_meta' in existing:
                mapping['_meta'] = existing['_meta']
            plans.append((index, mapping))

        if options['apply']:
            for index, mapping in plans:
                result = manager.index_put_mapping(index, 'xform', mapping)
                if not result.get('acknowledged'):
                    raise CommandError(f'Mapping update not acknowledged for {index}.')
        self.stdout.write(json.dumps({
            'indices': [index for index, _ in plans],
            'fields': list(fields),
            'applied': options['apply'],
            'note': 'No forms changed, no index reset. Configure before publishing updated apps.',
        }, indent=2))
