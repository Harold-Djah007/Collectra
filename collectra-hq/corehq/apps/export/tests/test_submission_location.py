from corehq.apps.export.system_properties import BOTTOM_MAIN_FORM_TABLE_PROPERTIES
from corehq.apps.locations.submission import LOCATION_SNAPSHOT_FIELDS


def test_location_columns_use_submission_snapshot_not_current_worker():
    columns = {column.label: column for column in BOTTOM_MAIN_FORM_TABLE_PROPERTIES}
    for field in LOCATION_SNAPSHOT_FIELDS:
        column = columns[field]
        assert [node.name for node in column.item.path] == ['form', 'meta', field]
        # Existing saved export schemas must not acquire columns automatically.
        assert not column.selected
