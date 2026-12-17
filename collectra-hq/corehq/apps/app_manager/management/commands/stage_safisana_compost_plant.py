"""Preview and explicitly stage the existing compost registration draft only."""
import hashlib
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from lxml import etree

from corehq.apps.app_manager.compost_registration import APP_ID, FORM_ID, upgrade_source
from corehq.apps.app_manager.dbaccessors import get_app
from corehq.apps.app_manager.util import save_xform


class Command(BaseCommand):
    help = 'Preview the location-aware Compost batch registration draft, without releasing.'

    def add_arguments(self, parser):
        parser.add_argument('--output-dir', required=True)
        parser.add_argument('--apply', action='store_true')
        parser.add_argument('--expected-sha256', help='SHA256 of the original XML from a reviewed preview')

    def handle(self, output_dir, apply=False, expected_sha256=None, **options):
        try:
            app = get_app('safisana', APP_ID)
            form = app.get_form(FORM_ID)
            original = app.fetch_attachment(FORM_ID + '.xml')
            sha = hashlib.sha256(original).hexdigest()
            revised = upgrade_source(original)
            directory = Path(output_dir).expanduser()
            directory.mkdir(parents=True, exist_ok=True)
            preview = directory / 'compost-registration-plant-preview.xml'
            backup = directory / f'{APP_ID}-{FORM_ID}-{sha}-original.xml'
            if backup.exists():
                if backup.read_bytes() != original:
                    raise ValueError('Original XML backup does not match; choose a clean output directory')
            else:
                with backup.open('xb') as file:
                    file.write(original)
            preview.write_bytes(revised)
            self.stdout.write(f'Original SHA256: {sha}; preview: {preview}')
            if not apply:
                self.stdout.write('Preview only. No application document was changed.')
                return
            if expected_sha256 != sha:
                raise ValueError('Original XML changed or no reviewed hash supplied; run preview again')
            # Check again before saving, retaining the app revision for Couch conflict protection.
            current = get_app('safisana', APP_ID)
            if current.fetch_attachment(FORM_ID + '.xml') != original:
                raise ValueError('Current form changed after preview')
            if current._rev != app._rev:
                raise ValueError('Application changed after preview')
            save_xform(app, form, revised)
            app.save()
            self.stdout.write('Existing draft saved; no new form or build created and no cases changed.')
        except (OSError, ValueError, etree.XMLSyntaxError) as error:
            raise CommandError(str(error)) from error
