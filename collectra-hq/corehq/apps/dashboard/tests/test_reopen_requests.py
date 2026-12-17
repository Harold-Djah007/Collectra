import hashlib
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest
from lxml import etree

from corehq.apps.app_manager.management.commands.stage_safisana_reopen_requests import APP_ID, REQUEST_XMLNS
from corehq.apps.dashboard.reopen_requests import (
    BAGGING_XMLNS, COMPOST_REQUEST_XMLNS, archive_closing_form_and_refresh,
    build_compost_reopening_revision, closed_case_suggestions,
    closing_form_for_reopen, edit_compost_closing_form_and_refresh, reopen_requests_page,
    request_from_form, validate_reopen_request,
    validate_request_case,
)
from corehq.form_processor.models import XFormInstance


def form(data):
    return SimpleNamespace(form_id='request-id', form_data=data, xmlns=REQUEST_XMLNS,
                           received_on=datetime(2026, 9, 25, tzinfo=UTC))


def test_worker_request_prepares_safe_supervisor_review():
    request = request_from_form(form({
        'bed_number': 'dry_bed_3', 'batch_start_date': '2026-09-24',
        'existing_batch_name': '26092403', 'reason': 'Closed before measurements were checked.',
    }))
    assert request['form_id'] == 'request-id'
    assert request['bed'] == 'dry_bed_3'
    assert request['date'] == '2026-09-24'
    assert 'Closed before' in request['reason']


def test_invalid_or_empty_request_cannot_enter_supervisor_queue():
    assert request_from_form(form({'bed_number': '99', 'reason': 'Closed accidentally'})) is None
    assert request_from_form(form({'bed_number': 'dry_bed_1', 'reason': ''})) is None


@pytest.mark.parametrize('bed', [None, [], {}, 1])
def test_non_string_bed_values_cannot_crash_request_history(bed):
    assert request_from_form(form({'bed_number': bed, 'reason': 'Closed accidentally'})) is None


def test_malformed_forms_do_not_hide_older_requests():
    forms = [SimpleNamespace(
        form_id=f'request-{number:03}', form_data={}, xmlns=REQUEST_XMLNS,
        received_on=datetime(2026, 7, 1, tzinfo=UTC) - timedelta(minutes=number),
    ) for number in range(101)]
    forms[100].form_data = {'bed_number': 'dry_bed_1', 'reason': 'Closed too soon'}
    with patch('corehq.apps.dashboard.reopen_requests.get_db_aliases_for_partitioned_query',
               return_value=['shard']), patch(
                   'corehq.apps.dashboard.reopen_requests.XFormInstance.objects.using'
               ) as using:
        query = using.return_value.filter.return_value.order_by.return_value
        query.__getitem__.side_effect = [forms[:100], forms[100:]]
        first, cursor = reopen_requests_page('safisana')
        assert first == []
        assert cursor.endswith('|request-099')
        second, next_cursor = reopen_requests_page('safisana', cursor=cursor)
        assert [item['form_id'] for item in second] == ['request-100']
        assert next_cursor is None


def test_page_cursor_does_not_skip_unread_forms_on_another_shard():
    start = datetime(2026, 7, 1, tzinfo=UTC)
    newer = [SimpleNamespace(form_id=f'new-{number:03}', form_data={}, xmlns=REQUEST_XMLNS,
                             received_on=start - timedelta(minutes=number))
             for number in range(100)]
    older = SimpleNamespace(form_id='older-valid', received_on=start - timedelta(days=1), xmlns=REQUEST_XMLNS,
                            form_data={'bed_number': 'dry_bed_1', 'reason': 'Closed too soon'})
    with patch('corehq.apps.dashboard.reopen_requests.get_db_aliases_for_partitioned_query',
               return_value=['a', 'b']), patch(
                   'corehq.apps.dashboard.reopen_requests.XFormInstance.objects.using'
               ) as using:
        query = using.return_value.filter.return_value.order_by.return_value
        query.__getitem__.side_effect = [newer, [older], [], [older]]
        first, cursor = reopen_requests_page('safisana')
        assert first == []
        assert cursor.endswith('|new-099')
        second, next_cursor = reopen_requests_page('safisana', cursor=cursor)
        assert [item['form_id'] for item in second] == ['older-valid']
        assert next_cursor is None


def test_archived_worker_request_remains_visible_as_handled():
    request = form({'bed_number': 'dry_bed_1', 'reason': 'Closed early'})
    request.state = XFormInstance.ARCHIVED
    assert request_from_form(request)['status'] == 'handled'


def test_handled_history_pages_include_requests_older_than_thirty_days():
    forms = [SimpleNamespace(
        form_id=f'request-{number:03}', xmlns=REQUEST_XMLNS,
        form_data={'bed_number': 'dry_bed_1', 'reason': 'Closed too soon'},
        received_on=datetime(2026, 7, 1, tzinfo=UTC) - timedelta(days=number),
        state=XFormInstance.ARCHIVED,
    ) for number in range(32)]
    with patch('corehq.apps.dashboard.reopen_requests.get_db_aliases_for_partitioned_query',
               return_value=['shard']), patch(
                   'corehq.apps.dashboard.reopen_requests.XFormInstance.objects.using'
               ) as using:
        query = using.return_value.filter.return_value.order_by.return_value
        query.__getitem__.side_effect = [forms[:31], forms[30:]]
        first, cursor = reopen_requests_page('safisana', 'history')
        second, next_cursor = reopen_requests_page('safisana', 'history', cursor)
        assert len(first) == 30
        assert first[0]['status'] == 'handled'
        assert [item['form_id'] for item in second] == ['request-030', 'request-031']
        assert next_cursor is None
        assert cursor.endswith('|request-029')
        assert ('state', XFormInstance.ARCHIVED) in using.return_value.filter.call_args_list[0].args[0].children


def test_pending_queue_is_separate_and_history_cursor_is_validated():
    pending = form({'bed_number': 'dry_bed_2', 'reason': 'Closed accidentally'})
    pending.state = XFormInstance.NORMAL
    with patch('corehq.apps.dashboard.reopen_requests.get_db_aliases_for_partitioned_query',
               return_value=['shard']), patch(
                   'corehq.apps.dashboard.reopen_requests.XFormInstance.objects.using'
               ) as using:
        using.return_value.filter.return_value.order_by.return_value.__getitem__.return_value = [pending]
        requests, cursor = reopen_requests_page('safisana', 'pending')
        assert [item['status'] for item in requests] == ['pending']
        assert cursor is None
        assert ('state', XFormInstance.NORMAL) in using.return_value.filter.call_args.args[0].children
    with pytest.raises(ValueError, match='Invalid request cursor'):
        reopen_requests_page('safisana', 'history', 'invalid')
    with pytest.raises(ValueError, match='Invalid reopening request view'):
        reopen_requests_page('safisana', 'unknown')


def test_only_active_app_requests_are_eligible_for_approval():
    request = form({'bed_number': 'dry_bed_2', 'reason': 'Closed too early'})
    request.domain = 'safisana'
    request.app_id = APP_ID
    request.xmlns = REQUEST_XMLNS
    request.state = XFormInstance.NORMAL
    validate_reopen_request(request)
    request.xmlns = 'some-other-form'
    with pytest.raises(ValueError):
        validate_reopen_request(request)


def test_reopen_shortcut_only_accepts_one_case_in_closing_submission():
    case_xml = 'http://commcarehq.org/case/transaction/v2'
    xml = (f'<data><reading>47</reading><case xmlns="{case_xml}" case_id="original">'
           '<close/></case></data>').encode()
    closing_form = SimpleNamespace(domain='safisana', state=XFormInstance.NORMAL,
                                   get_xml=lambda: xml)
    tx = SimpleNamespace(revoked=False, form=closing_form)
    case = SimpleNamespace(domain='safisana', type='dryingbed', closed=True,
                           case_id='original', get_closing_transactions=lambda: [tx])
    assert closing_form_for_reopen(case) is closing_form
    closing_form.get_xml = lambda: xml.replace(
        b'</data>', f'<case xmlns="{case_xml}" case_id="another"><close/></case></data>'.encode())
    with pytest.raises(ValueError):
        closing_form_for_reopen(case)
    closing_form.get_xml = lambda: xml.replace(b'<close/>', b'<create/><close/>')
    with pytest.raises(ValueError):
        closing_form_for_reopen(case)
    case.closed = False
    with pytest.raises(ValueError):
        closing_form_for_reopen(case)


def test_failed_archive_does_not_clear_restore_cache():
    case = SimpleNamespace(domain='safisana')
    closing_form = Mock()
    closing_form.archive.side_effect = RuntimeError('archive failed')
    with patch('corehq.apps.dashboard.reopen_requests.invalidate_restore_cache') as invalidate:
        with pytest.raises(RuntimeError, match='archive failed'):
            archive_closing_form_and_refresh(case, closing_form, 'supervisor')
    closing_form.archive.assert_called_once_with(user_id='supervisor')
    invalidate.assert_not_called()


def test_closed_case_lookup_requires_valid_request_and_exact_name():
    request = form({'bed_number': 'dry_bed_1', 'reason': 'Closed by mistake',
                    'existing_batch_name': '2026'})
    request.domain = 'safisana'
    request.app_id = APP_ID
    request.xmlns = REQUEST_XMLNS
    request.state = XFormInstance.NORMAL
    with patch('corehq.apps.dashboard.reopen_requests.get_db_aliases_for_partitioned_query',
               return_value=['shard']), patch(
                   'corehq.apps.dashboard.reopen_requests.CommCareCase.objects.using'
               ) as using:
        using.return_value.filter.return_value.order_by.return_value.__getitem__.return_value = [
            SimpleNamespace(case_id='original', name='2026', opened_on=None,
                            closed_on=datetime(2026, 9, 28, tzinfo=UTC)),
        ]
        assert closed_case_suggestions('safisana', request)[0]['case_id'] == 'original'
        using.return_value.filter.assert_called_once_with(
            domain='safisana', type='dryingbed', closed=True, deleted=False,
            closed_on__isnull=False, name__iexact='2026',
        )
    request.form_data['existing_batch_name'] = ''
    with patch('corehq.apps.dashboard.reopen_requests.get_db_aliases_for_partitioned_query') as shards:
        assert closed_case_suggestions('safisana', request) == []
        shards.assert_not_called()


def test_closed_case_search_uses_partial_name_and_retains_duplicate_matches():
    request = form({'bed_number': 'dry_bed_1', 'reason': 'Closed by mistake',
                    'existing_batch_name': 'old name'})
    request.domain, request.app_id, request.xmlns = 'safisana', APP_ID, REQUEST_XMLNS
    request.state = XFormInstance.NORMAL
    module = 'corehq.apps.dashboard.reopen_requests'
    with patch(module + '.get_db_aliases_for_partitioned_query', return_value=['shard']), \
            patch(module + '.CommCareCase.objects.using') as using:
        using.return_value.filter.return_value.order_by.return_value.__getitem__.return_value = [
            SimpleNamespace(case_id=identifier, name='Batch 2026', opened_on=None,
                            closed_on=datetime(2026, 9, 28, tzinfo=UTC))
            for identifier in ('first', 'second')
        ]
        assert [row['case_id'] for row in closed_case_suggestions('safisana', request, '  2026  ')] == [
            'first', 'second']
        using.return_value.filter.assert_called_once_with(
            domain='safisana', type='dryingbed', closed=True, deleted=False,
            closed_on__isnull=False, name__icontains='2026')


def test_closed_case_search_refuses_oversized_name():
    request = form({'bed_number': 'dry_bed_1', 'reason': 'Closed by mistake',
                    'existing_batch_name': '2026'})
    request.domain, request.app_id, request.xmlns = 'safisana', APP_ID, REQUEST_XMLNS
    request.state = XFormInstance.NORMAL
    with pytest.raises(ValueError, match='120 characters'):
        closed_case_suggestions('safisana', request, 'a' * 121)
    request.state = XFormInstance.ARCHIVED
    with pytest.raises(ValueError, match='active Safisana'):
        closed_case_suggestions('safisana', request)


def compost_request(name='QA-COMPOST-01', reason='Closed by mistake'):
    request = form({'existing_batch_name': name, 'reason': reason,
                    'batch_start_date': '2026-12-01'})
    request.domain, request.app_id, request.xmlns = 'safisana', APP_ID, COMPOST_REQUEST_XMLNS
    request.state = XFormInstance.NORMAL
    return request


def test_compost_request_uses_existing_form_contract_and_no_bed_number():
    request = compost_request()
    parsed = validate_reopen_request(request)
    assert parsed['case_type'] == 'compost'
    assert parsed['name'] == 'QA-COMPOST-01'
    assert parsed['bed'] == ''
    assert parsed['date'] == '2026-12-01'
    request.state = XFormInstance.ARCHIVED
    assert request_from_form(request)['status'] == 'handled'
    with pytest.raises(ValueError, match='active Safisana'):
        validate_reopen_request(request)


@pytest.mark.parametrize('name,reason', [
    ('', 'reason'), ('   ', 'reason'), (None, 'reason'), ('x' * 121, 'reason'),
    ('QA-COMPOST-01', ''), ('QA-COMPOST-01', []),
])
def test_compost_requires_valid_batch_name_and_reason(name, reason):
    assert request_from_form(compost_request(name, reason)) is None


def test_reopening_queue_includes_both_exact_namespaces():
    drying = form({'bed_number': 'dry_bed_1', 'reason': 'Closed too soon'})
    drying.form_id = 'drying-id'
    compost = compost_request()
    with patch('corehq.apps.dashboard.reopen_requests.get_db_aliases_for_partitioned_query',
               return_value=['shard']), patch(
                   'corehq.apps.dashboard.reopen_requests.XFormInstance.objects.using'
               ) as using:
        using.return_value.filter.return_value.order_by.return_value.__getitem__.return_value = [
            drying, compost,
        ]
        requests, _ = reopen_requests_page('safisana')
        assert {request['case_type'] for request in requests} == {'dryingbed', 'compost'}
        assert set(dict(using.return_value.filter.call_args.args[0].children)['xmlns__in']) == {
            REQUEST_XMLNS, COMPOST_REQUEST_XMLNS,
        }


def test_compost_search_queries_only_closed_compost_cases():
    request = compost_request()
    with patch('corehq.apps.dashboard.reopen_requests.get_db_aliases_for_partitioned_query',
               return_value=['shard']), patch(
                   'corehq.apps.dashboard.reopen_requests.CommCareCase.objects.using'
               ) as using:
        using.return_value.filter.return_value.order_by.return_value.__getitem__.return_value = [
            SimpleNamespace(case_id='original', name='QA-COMPOST-01', opened_on=None,
                            closed_on=datetime(2026, 12, 1, tzinfo=UTC)),
        ]
        assert closed_case_suggestions('safisana', request)[0]['case_id'] == 'original'
        using.return_value.filter.assert_called_once_with(
            domain='safisana', type='compost', closed=True, deleted=False,
            closed_on__isnull=False, name__iexact='QA-COMPOST-01',
        )


def test_compost_request_cannot_reopen_wrong_case_or_wrong_case_type():
    request = compost_request()
    case = SimpleNamespace(domain='safisana', type='compost', name='QA-COMPOST-01',
                           deleted=False)
    assert validate_request_case(request, case)['case_type'] == 'compost'
    for attribute, invalid in (
        ('type', 'dryingbed'), ('name', 'unrelated'), ('domain', 'other'), ('deleted', True),
    ):
        original = getattr(case, attribute)
        setattr(case, attribute, invalid)
        with pytest.raises(ValueError):
            validate_request_case(request, case)
        setattr(case, attribute, original)


def test_supervisor_preview_rejects_wrong_compost_case_before_reading_closure():
    from corehq.apps.dashboard.views import _reopen_candidates

    request = compost_request()
    case = SimpleNamespace(domain='safisana', type='dryingbed', name='QA-COMPOST-01',
                           deleted=False)
    with patch('corehq.apps.dashboard.views.XFormInstance.objects.get_form', return_value=request), \
            patch('corehq.apps.dashboard.views.CommCareCase.objects.get_case', return_value=case), \
            patch('corehq.apps.dashboard.views.closing_form_for_reopen') as closing:
        with pytest.raises(ValueError, match='case type'):
            _reopen_candidates('safisana', 'request-id', 'original')
        closing.assert_not_called()


def synthetic_bagging_closure():
    return f'''<data xmlns="{BAGGING_XMLNS}">
      <bagging><last_material_processed>yes</last_material_processed>
        <phase>finished</phase><new_kg_bagged>123</new_kg_bagged>
        <new_bags_filled>17</new_bags_filled></bagging>
      <case xmlns="http://commcarehq.org/case/transaction/v2" case_id="original">
        <update><phase>finished</phase><kg_bagged_total>123</kg_bagged_total>
          <bags_filled_total>17</bags_filled_total></update><close/>
      </case>
    </data>'''.encode()


def test_compost_revision_keeps_historical_answers_and_totals_but_restores_phase():
    original = synthetic_bagging_closure()
    revised = build_compost_reopening_revision(original, 'original')
    root = etree.fromstring(revised)
    ns = {'b': BAGGING_XMLNS, 'c': 'http://commcarehq.org/case/transaction/v2'}
    before = etree.fromstring(original)
    assert etree.tostring(root.find('b:bagging', ns)) == etree.tostring(before.find('b:bagging', ns))
    assert root.xpath('.//c:case/c:update/c:phase/text()', namespaces=ns) == ['bagging']
    assert root.xpath('.//c:case/c:update/c:kg_bagged_total/text()', namespaces=ns) == ['123']
    assert root.xpath('.//c:case/c:update/c:bags_filled_total/text()', namespaces=ns) == ['17']
    assert not root.xpath('.//c:case/c:close', namespaces=ns)


@pytest.mark.parametrize('original', [
    synthetic_bagging_closure().replace(BAGGING_XMLNS.encode(), b'http://unknown.invalid'),
    synthetic_bagging_closure().replace(b'<last_material_processed>yes', b'<last_material_processed>no'),
    synthetic_bagging_closure().replace(b'<bags_filled_total>17</bags_filled_total>', b''),
    synthetic_bagging_closure().replace(b'<phase>finished</phase>', b'<phase>unknown</phase>'),
])
def test_compost_revision_rejects_unrecognized_or_incomplete_closing_data(original):
    with pytest.raises(ValueError, match='review'):
        build_compost_reopening_revision(original, 'original')


def test_compost_closing_form_cannot_be_archived_and_uses_single_case_safety():
    xml = synthetic_bagging_closure()
    closing = Mock(domain='safisana', state=XFormInstance.NORMAL)
    closing.get_xml.return_value = xml
    case = SimpleNamespace(domain='safisana', type='compost', closed=True, case_id='original',
                           get_closing_transactions=lambda: [SimpleNamespace(revoked=False, form=closing)])
    assert closing_form_for_reopen(case) is closing
    with pytest.raises(ValueError, match='retain their bagging measurements'):
        archive_closing_form_and_refresh(case, closing, 'test-supervisor')
    closing.archive.assert_not_called()
    closing.get_xml.return_value = xml.replace(b'<close/>', b'<create/><close/>')
    with pytest.raises(ValueError, match='created a case'):
        closing_form_for_reopen(case)


def test_compost_correction_refuses_stale_review_before_submit():
    case = SimpleNamespace(type='compost')
    closing = Mock()
    closing.get_xml.return_value = b'<original/>'
    with patch('corehq.apps.dashboard.reopen_requests.submit_form_locally') as submit:
        with pytest.raises(ValueError, match='changed'):
            edit_compost_closing_form_and_refresh(case, closing, 'supervisor', 'stale')
        submit.assert_not_called()


def test_expected_form_revision_guard_rejects_stale_or_archived_form_before_deprecation():
    from corehq.form_processor.parsers.form import locked_form

    original = Mock(is_normal=True)
    original.get_xml.return_value = b'<original/>'
    form = SimpleNamespace(form_id='synthetic', domain='collectra-qa')
    interface = Mock()
    expected = hashlib.sha256(b'<different/>').hexdigest()
    with patch('corehq.form_processor.parsers.form.XFormInstance.objects.get_form',
               return_value=original), patch(
                   'corehq.form_processor.parsers.form._handle_id_conflict'
               ) as conflict, patch('corehq.form_processor.parsers.form.release_lock'):
        with pytest.raises(ValueError, match='changed'):
            with locked_form(form, interface, expected):
                raise AssertionError('A stale form must never proceed to editing')
        conflict.assert_not_called()
        original.is_normal = False
        with pytest.raises(ValueError, match='changed'):
            with locked_form(form, interface, hashlib.sha256(b'<original/>').hexdigest()):
                raise AssertionError('An archived form must never proceed to editing')
        conflict.assert_not_called()
