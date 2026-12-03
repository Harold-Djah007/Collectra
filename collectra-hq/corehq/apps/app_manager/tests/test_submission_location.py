from unittest.mock import Mock

import pytest
from django.test import override_settings
from lxml import etree

from corehq.apps.app_manager.xform import XForm, namespaces
from corehq.apps.locations.submission import LOCATION_SNAPSHOT_FIELDS


SOURCE = b'''<h:html xmlns:h="http://www.w3.org/1999/xhtml"
    xmlns="http://www.w3.org/2002/xforms">
    <h:head><h:title>Site test</h:title><model><instance>
    <data xmlns="urn:collectra:site-test"><answer/></data>
    </instance></model></h:head><h:body><input ref="/data/answer"/></h:body></h:html>'''


def render_metadata():
    form = Mock()
    form.get_app.return_value.enable_auto_gps = False
    form.get_auto_gps_capture.return_value = False
    xform = XForm(SOURCE)
    xform._add_meta_2(form)
    return etree.fromstring(xform.render())


@override_settings(COLLECTRA_CAPTURE_ORGANIZATIONAL_LOCATION=True)
def test_snapshot_uses_sync_data_once_and_does_not_change_questions_or_gps():
    root = render_metadata()
    ns = {'x': namespaces['f'][1:-1], 'h': namespaces['h'][1:-1]}
    # Location IDs and names belong to submission metadata, not editable questions.
    meta = root.xpath('//*[local-name()="meta"]')[0]
    for field in LOCATION_SNAPSHOT_FIELDS:
        assert meta.find(namespaces['cc'] + field) is not None
        setters = root.xpath('//x:setvalue[@ref=$ref]', namespaces=ns, ref='/data/meta/' + field)
        assert len(setters) == 1
        assert setters[0].get('event') == 'xforms-ready'
        path = "instance('commcaresession')/session/user/data/" + field
        assert setters[0].get('value') == f"if(count({path}) = 1, {path}, '')"
        assert not root.xpath('//x:bind[@nodeset=$ref]', namespaces=ns, ref='/data/meta/' + field)
    assert len(root.xpath('//h:body/x:input', namespaces=ns)) == 1
    assert meta.find(namespaces['cc'] + 'location') is None  # existing GPS field stays separate


@override_settings(COLLECTRA_CAPTURE_ORGANIZATIONAL_LOCATION=False)
def test_disabled_feature_keeps_old_app_output():
    root = render_metadata()
    for field in LOCATION_SNAPSHOT_FIELDS:
        assert not root.xpath('//*[local-name()=$field]', field=field)


@override_settings(COLLECTRA_CAPTURE_ORGANIZATIONAL_LOCATION=True)
def test_old_client_missing_session_keys_yields_empty_metadata():
    root = render_metadata()
    meta = root.xpath('//*[local-name()="meta"]')[0]
    for field in LOCATION_SNAPSHOT_FIELDS:
        assert meta.find(namespaces['cc'] + field).text is None


@pytest.mark.parametrize('module_type', ['basic', 'advanced'])
@override_settings(COLLECTRA_CAPTURE_ORGANIZATIONAL_LOCATION=True)
def test_all_module_types_include_snapshot_without_editing_source(module_type):
    from corehq.apps.app_manager.tests.app_factory import AppFactory

    factory = AppFactory()
    _, form = getattr(factory, 'new_' + module_type + '_module')('site-test', 'site-case')
    form.source = SOURCE.decode()
    original = form.source
    rendered = etree.fromstring(form.render_xform())
    assert form.source == original
    for field in LOCATION_SNAPSHOT_FIELDS:
        assert len(rendered.xpath('//*[local-name()=$field]', field=field)) == 1


@override_settings(COLLECTRA_CAPTURE_ORGANIZATIONAL_LOCATION=True)
def test_submission_round_trip_and_api_preserve_snapshot_after_worker_moves():
    from corehq.form_processor.models import XFormInstance
    from corehq.form_processor.serializers import XFormInstanceSerializer
    from corehq.form_processor.utils import convert_xform_to_json
    from corehq.form_processor.utils.metadata import scrub_form_meta

    root = render_metadata()
    instance = root.xpath('//*[local-name()="instance"]/*')[0]
    meta = instance.find(namespaces['orx'] + 'meta')
    values = {
        'collectra_location_id': 'ashaiman-id',
        'collectra_location_name': 'Ashaiman',
        'collectra_location_site_code': 'ashaiman',
        'collectra_location_path': 'Safisana Ghana/Ashaiman',
        'collectra_location_status': 'assigned',
        'collectra_location_synced_at': '2026-12-01T08:00:00+00:00',
        'collectra_location_schema_version': '1',
    }
    for field, value in values.items():
        meta.find(namespaces['cc'] + field).text = value
    # This is the XML attachment saved offline and uploaded later. Server parsing
    # and API output must use it without looking up the worker's current site.
    submission = XFormInstance(form_id='offline-form', domain='safisana')
    submission._form_json = convert_xform_to_json(etree.tostring(instance))
    scrub_form_meta(submission.form_id, submission._form_json)
    api_field = XFormInstanceSerializer().fields['form']
    api_form = api_field.to_representation(api_field.get_attribute(submission))
    for field, value in values.items():
        assert api_form['meta'][field] == value
