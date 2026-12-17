"""Read-only supervisor review of Safisana worker reopening requests."""

import hashlib
from datetime import datetime, timedelta

from django.db.models import Q
from django.utils import timezone
from lxml import etree

from casexml.apps.phone.restore_caching import invalidate_restore_cache

from corehq.apps.app_manager.management.commands.stage_safisana_reopen_requests import (
    APP_ID, REQUEST_XMLNS,
)
from corehq.apps.app_manager.management.commands.inspect_safisana_reopen_case import (
    CASE_XMLNS, without_single_case_close,
)
from corehq.apps.receiverwrapper.auth import AuthContext
from corehq.apps.receiverwrapper.util import submit_form_locally
from corehq.form_processor.models import CommCareCase, XFormInstance
from corehq.form_processor.utils import convert_xform_to_json, extract_meta_instance_id
from corehq.sql_db.util import get_db_aliases_for_partitioned_query


LOOKBACK_DAYS = 30
MAX_FORMS_PER_DATABASE = 100
MAX_REQUESTS = 30
MAX_CANDIDATES = 10
SAFISANA_DOMAIN = 'safisana'
BED_VALUES = {f'dry_bed_{number}' for number in range(1, 7)} | {'other'}
COMPOST_REQUEST_XMLNS = 'http://openrosa.org/formdesigner/AAFAE8F7-5D4B-45FC-BAF7-9AA399D426BB'
BAGGING_XMLNS = 'http://openrosa.org/formdesigner/DD1D8F4F-2AE3-49F9-862D-C33304572237'
REQUEST_CASE_TYPES = {
    REQUEST_XMLNS: 'dryingbed',
    COMPOST_REQUEST_XMLNS: 'compost',
}


def _request_cursor(form):
    return f'{form.received_on.isoformat()}|{form.form_id}'


def _parse_request_cursor(cursor):
    try:
        received_on, form_id = cursor.rsplit('|', 1)
        received_on = datetime.fromisoformat(received_on)
        if not received_on.tzinfo or not form_id or len(form_id) > 80:
            raise ValueError
    except (AttributeError, ValueError) as error:
        raise ValueError('Invalid request cursor') from error
    return received_on, form_id


def reopen_requests_page(domain, view='pending', cursor=None):
    """Return a bounded queue or one page of handled request history."""
    if view not in ('pending', 'history'):
        raise ValueError('Invalid reopening request view')
    if domain != SAFISANA_DOMAIN:
        return [], None
    filters = Q(domain=domain, app_id=APP_ID, xmlns__in=tuple(REQUEST_CASE_TYPES),
                state=XFormInstance.NORMAL if view == 'pending' else XFormInstance.ARCHIVED)
    if cursor:
        received_on, form_id = _parse_request_cursor(cursor)
        filters &= (Q(received_on__lt=received_on)
                    | Q(received_on=received_on, form_id__lt=form_id))
    forms = []
    shard_boundaries = []
    for database in get_db_aliases_for_partitioned_query():
        shard_forms = list(XFormInstance.objects.using(database)
                           .filter(filters).order_by('-received_on', '-form_id')[:MAX_FORMS_PER_DATABASE])
        forms.extend(shard_forms)
        if len(shard_forms) == MAX_FORMS_PER_DATABASE:
            shard_boundaries.append((shard_forms[-1].received_on, shard_forms[-1].form_id))
    forms.sort(key=lambda form: (form.received_on, form.form_id), reverse=True)
    boundary = max(shard_boundaries) if shard_boundaries else None
    requests = []
    last_form = None
    for form in forms:
        if boundary and (form.received_on, form.form_id) < boundary:
            return requests, _request_cursor(last_form)
        request = request_from_form(form)
        if request:
            if len(requests) == MAX_REQUESTS:
                return requests, _request_cursor(last_form)
            requests.append(request)
        last_form = form
    return requests, _request_cursor(last_form) if boundary and last_form else None


def request_from_form(form):
    data = form.form_data
    case_type = REQUEST_CASE_TYPES.get(form.xmlns)
    if case_type is None or not isinstance(data, dict):
        return None
    reason = data.get('reason')
    if not isinstance(reason, str) or not reason.strip():
        return None
    date = data.get('batch_start_date')
    name = data.get('existing_batch_name')
    bed = data.get('bed_number')
    if case_type == 'dryingbed':
        if not isinstance(bed, str) or bed not in BED_VALUES:
            return None
        name = name[:80] if isinstance(name, str) else ''
    else:
        # The existing compost form requires the original batch name, not a
        # drying-bed number. Never truncate a name used to identify a case.
        if not isinstance(name, str) or not name.strip() or len(name.strip()) > 120:
            return None
        name = name.strip()
        bed = ''
    return {
        'form_id': form.form_id,
        'status': 'handled' if getattr(form, 'state', None) == XFormInstance.ARCHIVED else 'pending',
        'case_type': case_type,
        'bed': bed,
        'date': date[:10] if isinstance(date, str) else '',
        'name': name,
        'reason': reason.strip()[:500],
        'received_on': form.received_on.isoformat(),
    }


def validate_reopen_request(form):
    if (form.domain != SAFISANA_DOMAIN or form.app_id != APP_ID
            or form.xmlns not in REQUEST_CASE_TYPES or form.state != XFormInstance.NORMAL):
        raise ValueError('This is not an active Safisana reopening request')
    request = request_from_form(form)
    if request is None:
        raise ValueError('This is not an active Safisana reopening request')
    return request


def validate_request_case(worker_request, case):
    request = validate_reopen_request(worker_request)
    if case.domain != worker_request.domain or case.type != request['case_type']:
        raise ValueError('The selected case type does not match this reopening request')
    if case.deleted:
        raise ValueError('The selected case is deleted')
    if request['case_type'] == 'compost' and (
            not isinstance(case.name, str) or request['name'].casefold() != case.name.strip().casefold()):
        raise ValueError('Select the original compost batch with the exact requested name')
    return request


def build_compost_reopening_revision(original, case_id):
    """Correct the case state only; retain the recorded Bagging answers."""
    root = etree.fromstring(without_single_case_close(original, case_id))
    if etree.QName(root).namespace != BAGGING_XMLNS:
        raise ValueError('This compost closure is not a recognized Bagging submission; review it manually')
    ns = {'b': BAGGING_XMLNS, 'c': CASE_XMLNS}
    if root.xpath('.//c:case/c:create', namespaces=ns):
        raise ValueError('The closing form also created a case; review it manually')
    if root.xpath('./b:bagging/b:last_material_processed/text()', namespaces=ns) != ['yes']:
        raise ValueError('The Bagging closing answer needs manual review')
    if root.xpath('./b:bagging/b:phase/text()', namespaces=ns) != ['finished']:
        raise ValueError('The original Bagging phase needs manual review')
    phase = root.xpath('.//c:case/c:update/c:phase', namespaces=ns)
    if len(phase) != 1 or phase[0].text != 'finished':
        raise ValueError('The closing case phase needs manual review')
    for property_name in ('kg_bagged_total', 'bags_filled_total'):
        if len(root.xpath('.//c:case/c:update/c:' + property_name, namespaces=ns)) != 1:
            raise ValueError('The original Bagging cumulative totals need manual review')
    # The answer data, including the historical phase='finished', remains
    # unchanged. Only the case transaction is corrected to reopen at Bagging.
    phase[0].text = 'bagging'
    return etree.tostring(root, encoding='UTF-8', xml_declaration=True)


def closing_form_for_reopen(case):
    if case.domain != SAFISANA_DOMAIN or case.type not in REQUEST_CASE_TYPES.values() or not case.closed:
        raise ValueError('Select an original, closed Safisana drying-bed or compost case')
    closings = [tx for tx in case.get_closing_transactions() if not tx.revoked]
    if len(closings) != 1:
        raise ValueError('The closing history needs manual review in Case List')
    form = closings[0].form
    if form is None or form.domain != case.domain or form.state != XFormInstance.NORMAL:
        raise ValueError('The closing submission is not available for archiving')
    # A closing submission can affect several cases; never archive one from this
    # shortcut if it could also reopen an unrelated case.
    checked = etree.fromstring(without_single_case_close(form.get_xml(), case.case_id))
    if checked.xpath('//*[local-name()="create" and namespace-uri()=$ns]', ns=CASE_XMLNS):
        raise ValueError('The closing form also created a case; review it manually in Case List')
    if case.type == 'compost':
        build_compost_reopening_revision(form.get_xml(), case.case_id)
    return form


def archive_closing_form_and_refresh(case, closing_form, supervisor_id):
    if getattr(case, 'type', None) == 'compost':
        raise ValueError('Compost closing submissions must retain their bagging measurements')
    closing_form.archive(user_id=supervisor_id)
    # A worker's next sync must receive the reopened case, even if their
    # previous restore was cached while the case was closed.
    invalidate_restore_cache(case.domain)



def edit_compost_closing_form_and_refresh(case, closing_form, supervisor_id, expected_sha256):
    """Reprocess a Bagging closure with a corrected case phase and no case-close.

    Native form editing keeps the same active form ID, copies attachments and
    previous edit operations, and retains the unmodified original as history.
    Preserve the historic answers and kg/bag totals; only correct the case phase and close.
    """
    if case.type != 'compost':
        raise ValueError('Only compost cases use the measurement-preserving correction')
    original = closing_form.get_xml()
    if not expected_sha256 or hashlib.sha256(original).hexdigest() != expected_sha256:
        raise ValueError('The closing submission changed; review it again before approving')
    # Recheck the existing single-case and no-create safeguards.
    reviewed = closing_form_for_reopen(case)
    if reviewed.form_id != closing_form.form_id:
        raise ValueError('The closing submission changed; review it again before approving')
    revised = build_compost_reopening_revision(original, case.case_id)
    # A migrated submission whose embedded ID does not match its active ID
    # cannot safely be edited using the normal replacement workflow.
    if extract_meta_instance_id(convert_xform_to_json(revised)) != closing_form.form_id:
        raise ValueError('The original submission ID needs manual review before correction')

    result = submit_form_locally(
        revised, case.domain, app_id=closing_form.app_id, build_id=closing_form.build_id,
        auth_context=AuthContext(domain=case.domain, authenticated=True, user_id=supervisor_id),
        max_wait=None, expected_previous_form_sha256=expected_sha256,
    )
    updated = XFormInstance.objects.get_form(closing_form.form_id, case.domain)
    reopened = CommCareCase.objects.get_case(case.case_id, case.domain)
    if (result.xform.form_id != closing_form.form_id or updated.state != XFormInstance.NORMAL
            or updated.get_xml() != revised or reopened.closed or reopened.deleted
            or reopened.get_case_property('phase') != 'bagging'):
        raise ValueError('Correction could not be verified. Review the original case and request before retrying')
    invalidate_restore_cache(case.domain)



def closed_case_suggestions(domain, worker_request, search_name=None):
    """Find closed cases by name; the supervisor must still verify a case."""
    request = validate_reopen_request(worker_request)
    if domain != worker_request.domain:
        raise ValueError('The selected project does not match this reopening request')
    name = (request['name'] if search_name is None else search_name).strip()
    if len(name) > 120:
        raise ValueError('Bed or batch name must be 120 characters or fewer.')
    if not name:
        return []
    cases = []
    for database in get_db_aliases_for_partitioned_query():
        cases.extend(CommCareCase.objects.using(database).filter(
            domain=domain, type=request['case_type'], closed=True, deleted=False,
            closed_on__isnull=False,
            **{('name__iexact' if search_name is None else 'name__icontains'): name},
        ).order_by('-closed_on')[:MAX_CANDIDATES])
    cases.sort(key=lambda case: case.closed_on, reverse=True)
    return [{
        'case_id': case.case_id,
        'name': case.name,
        'opened_on': case.opened_on.isoformat() if case.opened_on else None,
        'closed_on': case.closed_on.isoformat() if case.closed_on else None,
    } for case in cases[:MAX_CANDIDATES]]


def recent_reopen_requests(domain):
    if domain != SAFISANA_DOMAIN:
        return []
    cutoff = timezone.now() - timedelta(days=LOOKBACK_DAYS)
    forms = []
    filters = Q(domain=domain, app_id=APP_ID, xmlns__in=tuple(REQUEST_CASE_TYPES),
                state__in=(XFormInstance.NORMAL, XFormInstance.ARCHIVED),
                received_on__gte=cutoff)
    for database in get_db_aliases_for_partitioned_query():
        forms.extend(XFormInstance.objects.using(database)
                     .filter(filters).order_by('-received_on')[:MAX_FORMS_PER_DATABASE])
    forms.sort(key=lambda form: form.received_on, reverse=True)
    requests = []
    for form in forms:
        request = request_from_form(form)
        if request:
            requests.append(request)
        if len(requests) == MAX_REQUESTS:
            break
    return requests
