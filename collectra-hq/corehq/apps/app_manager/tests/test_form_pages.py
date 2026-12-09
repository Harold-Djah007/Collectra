from lxml import etree
from types import SimpleNamespace
from unittest.mock import Mock, patch
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest
from unmagic import fixture

from corehq.apps.app_manager.form_pages import (
    NS, missing_question_paths, upgrade_form_pages, unwrap_presentation_pages,
)


def form(body, binds='', data='<kind/><a/><b/><c/><d/>'):
    return (f'<h:html xmlns:h="{NS["h"]}" xmlns="{NS["x"]}" '
            'xmlns:xsd="http://www.w3.org/2001/XMLSchema">'
            f'<h:head><model><instance><data xmlns="urn:test">{data}</data></instance>'
            f'{binds}</model></h:head><h:body>{body}</h:body></h:html>').encode()


def choice():
    return ('<select1 ref="/data/kind"><label>Kind</label>'
            '<item><label>Other</label><value>different</value></item></select1>')


def test_editable_source_preserves_data_and_binds_without_anonymous_pages():
    source = form('<group appearance="field-list"><input ref="/data/a"/></group>',
                  '<bind nodeset="/data/a" type="xsd:string"/>')
    editable = unwrap_presentation_pages(source)
    root = etree.fromstring(editable)
    assert root.xpath('//x:instance/*/*[local-name()="a"]', namespaces=NS)
    assert root.xpath('//x:bind[@nodeset="/data/a"]', namespaces=NS)
    assert root.xpath('/h:html/h:body/x:input[@ref="/data/a"]', namespaces=NS)
    assert unwrap_presentation_pages(editable) == editable


def test_referenced_pages_and_logic_are_not_unwrapped():
    source = form('<group ref="/data" appearance="field-list" relevant="true()">'
                  '<input ref="/data/a"/></group>')
    assert unwrap_presentation_pages(source) == source


def test_missing_question_nodes_are_reported_without_namespace_assumptions():
    assert missing_question_paths(form('<input ref="/data/a"/><input ref="/data/missing"/>')) == [
        '/data/missing',
    ]
    assert missing_question_paths(form('<input ref="/data/a"/>', data='')) == ['/data/a']


def test_runtime_paging_does_not_add_new_answer_fields():
    source = form(choice() + '<input ref="/data/a"/>')
    runtime, report = upgrade_form_pages(source, add_other=False)
    assert report['other_fields_added'] == []
    assert b'kind_other' not in runtime
    assert etree.fromstring(runtime).xpath('//x:group[@appearance="field-list"]', namespaces=NS)


def test_save_refuses_missing_nodes_before_mutating_form():
    from corehq.apps.app_manager.util import save_xform
    from corehq.apps.app_manager.exceptions import XFormException
    target = Mock()
    with pytest.raises(XFormException, match='missing data fields'):
        save_xform(Mock(), target, form('<input ref="/data/a"/>', data=''))
    target.assert_not_called()
    assert 'source' not in target.__dict__


@pytest.mark.parametrize(('existing_page_size', 'expected_page_size'), [(None, 4), (3, 3)])
def test_save_keeps_mobile_page_wrappers_out_of_editable_source(existing_page_size, expected_page_size):
    from corehq.apps.app_manager.util import save_xform

    source = form('<group appearance="field-list"><input ref="/data/a"/></group>')
    target = Mock(collectra_page_size=existing_page_size)
    target.is_registration_form.return_value = False
    app = Mock(domain='test')
    app.get_xmlns_map.return_value = {}

    saved = save_xform(app, target, source)

    assert saved == unwrap_presentation_pages(source)
    assert target.source == saved.decode()
    assert target.collectra_page_size == expected_page_size


def test_other_uses_actual_choice_value_and_keeps_data_paths():
    source = form(choice() + '<input ref="/data/a"/>')
    revised, report = upgrade_form_pages(source)
    root = etree.fromstring(revised)
    bind = root.xpath('//x:bind[@nodeset="/data/kind_other"]', namespaces=NS)[0]
    assert bind.get('relevant') == "selected(/data/kind, 'different')"
    assert bind.get('required') == 'true()'
    assert root.xpath('//x:instance/*/*[local-name()="kind"]', namespaces=NS)
    page = root.xpath('//x:group[@appearance="field-list"]', namespaces=NS)[0]
    assert [n.get('ref') for n in page] == ['/data/kind', '/data/kind_other', '/data/a']
    assert report['other_fields_added'] == ['/data/kind_other']
    assert upgrade_form_pages(revised)[0] == revised


def test_existing_other_is_not_duplicated():
    source = form(choice() + '<input ref="/data/kind_other"/>',
                  '<bind nodeset="/data/kind_other" type="xsd:string" '
                  'relevant="/data/kind = \'different\'"/>', '<kind/><kind_other/>')
    revised, report = upgrade_form_pages(source)
    assert report['other_fields_added'] == []
    assert len(etree.fromstring(revised).xpath('//x:input', namespaces=NS)) == 1


def test_large_existing_page_is_split_without_changing_repeat_paths():
    controls = ''.join(f'<input ref="/data/{name}"/>' for name in ('kind', 'a', 'b', 'c', 'd'))
    source = form('<group ref="/data" appearance="field-list">' + controls + '</group>')
    revised, _ = upgrade_form_pages(source)
    root = etree.fromstring(revised)
    assert [n.get('ref') for n in root.xpath('//x:input', namespaces=NS)] == [
        '/data/kind', '/data/a', '/data/b', '/data/c', '/data/d']
    assert max(len(n) for n in root.xpath('//x:group[@appearance="field-list"]', namespaces=NS)) <= 4
    assert upgrade_form_pages(revised)[0] == revised


def test_existing_relevance_is_preserved_for_other():
    source = form(choice(), '<bind nodeset="/data/kind" relevant="/data/a = \'yes\'"/>')
    root = etree.fromstring(upgrade_form_pages(source)[0])
    assert root.xpath('//x:bind[@nodeset="/data/kind_other"]/@relevant', namespaces=NS) == [
        "(/data/a = 'yes') and (selected(/data/kind, 'different'))"]


def test_existing_relative_other_is_preserved():
    source = form(choice() + '<input ref="/data/kind_other"/>',
                  '<bind nodeset="/data/kind_other" type="xsd:string" '
                  'relevant="selected(../kind, \'different\')"/>', '<kind/><kind_other/>')
    revised, report = upgrade_form_pages(source)
    assert report['other_fields_added'] == []
    assert upgrade_form_pages(revised)[0] == revised


def test_dependencies_do_not_create_oversized_pages():
    controls = ''.join(f'<input ref="/data/{name}"/>' for name in ('kind', 'a', 'b', 'c', 'd'))
    binds = ''.join(f'<bind nodeset="/data/{name}" relevant="/data/{previous} != \'\'"/>'
                    for name, previous in zip(('a', 'b', 'c', 'd'), ('kind', 'a', 'b', 'c')))
    root = etree.fromstring(upgrade_form_pages(form(controls, binds))[0])
    assert [len(page) for page in root.xpath('//x:group[@appearance="field-list"]', namespaces=NS)] == [3, 2]


def test_nested_page_is_split():
    controls = ''.join(f'<input ref="/data/{name}"/>' for name in ('kind', 'a', 'b', 'c', 'd'))
    source = form('<group appearance="field-list"><group ref="/data">' + controls + '</group></group>')
    root = etree.fromstring(upgrade_form_pages(source)[0])
    assert [len(page) for page in root.xpath('//x:group[@appearance="field-list"]', namespaces=NS)] == [3, 2]


def test_other_stays_on_same_page_as_choice_at_boundary():
    source = form('<input ref="/data/a"/><input ref="/data/b"/><input ref="/data/c"/>' + choice())
    root = etree.fromstring(upgrade_form_pages(source)[0])
    select = root.xpath('//x:select1', namespaces=NS)[0]
    other = root.xpath('//x:input[@ref="/data/kind_other"]', namespaces=NS)[0]
    assert select.getparent() is other.getparent()


@fixture
def form_page_directory():
    with TemporaryDirectory() as directory:
        yield Path(directory)


def test_failed_preflight_never_saves_application():
    from corehq.apps.app_manager.management.commands.update_form_pages import Command

    tmp_path = form_page_directory()
    target = SimpleNamespace(unique_id='form-id', form_type='module_form', name={'en': 'Test'})
    app = Mock()
    app.name, app._id = 'Test', 'app-id'
    app.get_modules.return_value = [SimpleNamespace(get_forms=lambda: [target])]
    app.fetch_attachment.return_value = form(choice())
    module = 'corehq.apps.app_manager.management.commands.update_form_pages'
    with patch(module + '.get_apps_in_domain', return_value=[app]), \
            patch(module + '.validate_xform', side_effect=ValueError('Invalid form')):
        with pytest.raises(ValueError, match='Invalid form'):
            Command().handle('safisana', str(tmp_path), apply=True)
    app.save.assert_not_called()
    assert not (tmp_path / 'app-id').exists()


def test_preview_never_saves_or_requires_form_engine():
    from corehq.apps.app_manager.management.commands.update_form_pages import Command

    tmp_path = form_page_directory()
    target = SimpleNamespace(unique_id='form-id', form_type='module_form', name={'en': 'Test'})
    app = Mock()
    app.name, app._id = 'Test', 'app-id'
    app.get_modules.return_value = [SimpleNamespace(get_forms=lambda: [target])]
    app.fetch_attachment.return_value = form(choice())
    module = 'corehq.apps.app_manager.management.commands.update_form_pages'
    with patch(module + '.get_apps_in_domain', return_value=[app]), \
            patch(module + '.validate_xform') as validate:
        Command().handle('safisana', str(tmp_path), apply=False)
    app.save.assert_not_called()
    validate.assert_not_called()
    assert (tmp_path / 'report.json').exists()
