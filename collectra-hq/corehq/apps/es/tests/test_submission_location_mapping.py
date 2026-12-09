from io import StringIO
from unittest.mock import patch

import pytest
from django.core.management.base import CommandError

from corehq.apps.es.management.commands.configure_submission_location_index import Command
from corehq.apps.es.mappings.xform_mapping import XFORM_MAPPING
from corehq.apps.locations.submission import LOCATION_SNAPSHOT_FIELDS


def test_new_indices_map_snapshot_fields_as_exact_values():
    properties = XFORM_MAPPING['properties']['form']['properties']['meta']['properties']
    for field in LOCATION_SNAPSHOT_FIELDS:
        assert properties[field]['type'] == 'keyword'


@pytest.mark.parametrize('apply', [False, True])
def test_existing_index_update_is_additive_and_defaults_to_preview(apply):
    with patch('corehq.apps.es.management.commands.configure_submission_location_index.manager') as manager:
        manager.index_get_mapping.return_value = {'_meta': {'keep': 'existing'}, 'properties': {}}
        manager.index_put_mapping.return_value = {'acknowledged': True}
        Command(stdout=StringIO()).handle(apply=apply)
    if apply:
        mapping = manager.index_put_mapping.call_args.args[2]
        assert mapping['_meta'] == {'keep': 'existing'}
        assert set(mapping['properties']) == {'form'}
    else:
        manager.index_put_mapping.assert_not_called()
    manager.index_delete.assert_not_called()


def test_incompatible_mapping_is_rejected_before_any_write():
    with patch('corehq.apps.es.management.commands.configure_submission_location_index.manager') as manager:
        manager.index_get_mapping.return_value = {'properties': {'form': {'properties': {'meta': {
            'properties': {'collectra_location_id': {'type': 'long'}},
        }}}}}
        with pytest.raises(CommandError, match='incompatible'):
            Command(stdout=StringIO()).handle(apply=True)
    manager.index_put_mapping.assert_not_called()
