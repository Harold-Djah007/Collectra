from types import SimpleNamespace
from datetime import datetime
import json
from unittest.mock import Mock, patch

from django.test import override_settings

from corehq.apps.es import filters
from corehq.apps.reports.filters.submission_location import (
    LOCATION_FIELD,
    UNKNOWN_LOCATION,
    RecordedLocationFilter,
    recorded_location_filter,
)


def test_recorded_site_filter_does_not_use_current_user_ids():
    assert recorded_location_filter('kumasi-id') == filters.term(LOCATION_FIELD, 'kumasi-id')
    assert recorded_location_filter(UNKNOWN_LOCATION) == filters.OR(
        filters.missing(LOCATION_FIELD), filters.term(LOCATION_FIELD, ''),
    )


@override_settings(COLLECTRA_CAPTURE_ORGANIZATIONAL_LOCATION=True)
def test_filter_options_keep_domain_and_location_permissions():
    request = Mock()
    location = SimpleNamespace(location_id='kumasi-id', name='Kumasi', site_code='kumasi')
    with patch('corehq.apps.reports.filters.submission_location.SQLLocation.objects') as locations:
        locations.accessible_to_user.return_value.filter.return_value.order_by.return_value = [location]
        result = RecordedLocationFilter(request, 'safisana').options
    locations.accessible_to_user.assert_called_once_with('safisana', request.couch_user)
    locations.accessible_to_user.return_value.filter.assert_called_once_with(domain='safisana')
    assert result[1] == ('kumasi-id', 'Kumasi (kumasi)')


@override_settings(COLLECTRA_CAPTURE_ORGANIZATIONAL_LOCATION=False)
def test_disabled_site_filter_does_not_query_locations():
    with patch('corehq.apps.reports.filters.submission_location.SQLLocation.objects') as locations:
        assert RecordedLocationFilter(Mock(), 'safisana').options == []
    locations.accessible_to_user.assert_not_called()


@override_settings(COLLECTRA_CAPTURE_ORGANIZATIONAL_LOCATION=True)
def test_submission_history_combines_site_with_existing_access_filters():
    from corehq.apps.reports.standard.inspect import SubmitHistoryMixin

    report = Mock(domain='safisana', by_submission_time=True, uses_recorded_locations=True)
    report.datespan = SimpleNamespace(startdate=datetime(2026, 12, 1), enddate_adjusted=datetime(2027, 1, 1))
    report.get_request_param.return_value = []
    report._get_users_filter.return_value = filters.term('form.meta.userID', ['permitted-worker'])
    with patch('corehq.apps.reports.standard.inspect.FormsByApplicationFilter.has_selections',
               return_value=False), \
            patch.object(RecordedLocationFilter, 'get_value', return_value='ashaiman-id'):
        query = SubmitHistoryMixin.es_query.fget(report).raw_query
    encoded = json.dumps(query)
    assert 'safisana' in encoded
    assert 'permitted-worker' in encoded
    assert LOCATION_FIELD in encoded
    assert 'ashaiman-id' in encoded
