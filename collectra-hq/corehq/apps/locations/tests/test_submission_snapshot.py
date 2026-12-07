from datetime import datetime, timezone
from io import StringIO
import json
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest
from django.test import override_settings

from corehq.apps.locations.submission import get_location_session_snapshot
from corehq.apps.users.models import CouchUser


def site(name, archived=False):
    ancestors = Mock()
    ancestors.filter.return_value.values_list.return_value = ['Safisana Ghana', name]
    return SimpleNamespace(location_id='site-a', name=name, is_archived=archived,
                           site_code='ashaiman', get_ancestors=Mock(return_value=ancestors))


@pytest.mark.parametrize('location, status', [
    (site('Ashaiman'), 'assigned'),
    (site('Old site', archived=True), 'archived'),
    (None, 'invalid_assignment'),
])
def test_primary_location_is_scoped_to_project(location, status):
    user = Mock()
    user.get_location_id.return_value = 'site-a'
    now = datetime(2026, 12, 3, tzinfo=timezone.utc)
    with patch('corehq.apps.locations.models.SQLLocation.objects') as locations, \
            patch('corehq.apps.locations.submission.timezone.now', return_value=now):
        locations.filter.return_value.first.return_value = location
        result = get_location_session_snapshot(user, 'safisana')

    locations.filter.assert_called_once_with(domain='safisana', location_id='site-a')
    assert result == {
        'collectra_location_id': 'site-a' if location else '',
        'collectra_location_name': location.name if location else '',
        'collectra_location_site_code': 'ashaiman' if location else '',
        'collectra_location_path': 'Safisana Ghana/' + location.name if location else '',
        'collectra_location_status': status,
        'collectra_location_synced_at': now.isoformat(),
        'collectra_location_schema_version': '1',
    }
    if location:
        location.get_ancestors.assert_called_once_with(include_self=True)
        location.get_ancestors.return_value.filter.assert_called_once_with(domain='safisana')


def test_unassigned_worker_does_not_inherit_a_group_or_secondary_site():
    user = Mock()
    user.get_location_id.return_value = None
    with patch('corehq.apps.locations.models.SQLLocation.objects') as locations:
        result = get_location_session_snapshot(user, 'safisana')
    locations.filter.assert_not_called()
    user.get_case_sharing_groups.assert_not_called()
    user.get_location_ids.assert_not_called()
    assert result['collectra_location_status'] == 'unassigned'
    assert result['collectra_location_id'] == result['collectra_location_name'] == ''


@override_settings(COLLECTRA_CAPTURE_ORGANIZATIONAL_LOCATION=True)
def test_restore_overrides_custom_data_and_clears_old_assignment():
    user = Mock(first_name='', last_name='', phone_number='')
    user.is_commcare_user.return_value = False
    user.get_location_id.return_value = None
    user.get_user_data.return_value.to_dict.return_value = {
        'collectra_location_id': 'stale-or-custom-site', 'other_data': 'preserved',
    }
    result = CouchUser.get_user_session_data(user, 'safisana')
    assert result['collectra_location_id'] == ''
    assert result['collectra_location_status'] == 'unassigned'
    assert result['other_data'] == 'preserved'


@override_settings(COLLECTRA_CAPTURE_ORGANIZATIONAL_LOCATION=False)
def test_capture_can_be_disabled_without_a_location_lookup():
    user = Mock(first_name='', last_name='', phone_number='')
    user.is_commcare_user.return_value = False
    user.get_location_id.return_value = None
    user.get_user_data.return_value.to_dict.return_value = {}
    with patch('corehq.apps.locations.submission.get_location_session_snapshot') as snapshot:
        result = CouchUser.get_user_session_data(user, 'safisana')
    snapshot.assert_not_called()
    assert 'collectra_location_schema_version' not in result


def test_assignment_audit_only_reads_active_workers_in_requested_domain():
    from corehq.apps.locations.management.commands.audit_submission_locations import Command

    output = StringIO()
    user = SimpleNamespace(username='worker')
    module = 'corehq.apps.locations.management.commands.audit_submission_locations'
    with patch(module + '.CommCareUser') as users, patch(module + '.get_location_session_snapshot') as snapshot:
        users.by_domain.return_value = [user]
        snapshot.return_value = {'collectra_location_status': 'assigned', 'collectra_location_id': 'site-a'}
        Command(stdout=output).handle('safisana')
    users.by_domain.assert_called_once_with('safisana', is_active=True)
    snapshot.assert_called_once_with(user, 'safisana')
    assert json.loads(output.getvalue())['assignment_status_counts'] == {'assigned': 1}
