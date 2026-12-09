"""Filter submissions by the site recorded on the device, not today's assignment."""

from django.conf import settings
from django.utils.translation import gettext_lazy as _

from corehq.apps.es import filters
from corehq.apps.locations.models import SQLLocation
from corehq.apps.reports.filters.base import BaseSingleOptionFilter


UNKNOWN_LOCATION = '__unknown__'
LOCATION_FIELD = 'form.meta.collectra_location_id'


def recorded_location_filter(value):
    if value == UNKNOWN_LOCATION:
        return filters.OR(filters.missing(LOCATION_FIELD), filters.term(LOCATION_FIELD, ''))
    return filters.term(LOCATION_FIELD, value)


class RecordedLocationFilter(BaseSingleOptionFilter):
    slug = 'recorded_location'
    label = _('Recorded operational site')
    default_text = _('All recorded sites')
    help_text = _('Site known to the device when the form started. This is separate from worker filters.')

    @property
    def is_disabled(self):
        return not getattr(settings, 'COLLECTRA_CAPTURE_ORGANIZATIONAL_LOCATION', False)

    @property
    def options(self):
        if self.is_disabled:
            return []
        locations = (SQLLocation.objects.accessible_to_user(self.domain, self.request.couch_user)
                     .filter(domain=self.domain).order_by('name', 'location_id'))
        return [(UNKNOWN_LOCATION, _('Unknown or unassigned'))] + [
            (location.location_id, '{} ({})'.format(location.name, location.site_code))
            for location in locations
        ]
