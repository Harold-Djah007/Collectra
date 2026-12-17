import hashlib
import logging

from django.contrib import messages
from django.core.cache import cache
from django.http import HttpResponseBadRequest, HttpResponseRedirect, JsonResponse
from django.http.response import Http404, HttpResponseForbidden
from django.urls import reverse
from django.utils.decorators import method_decorator
from django.utils.translation import gettext as _
from django.utils.translation import gettext_noop
from django.views.decorators.http import require_GET

from django_prbac.utils import has_privilege

from dimagi.utils.web import json_response

from corehq import privileges
from corehq.apps.accounting.decorators import always_allow_project_access
from corehq.apps.accounting.mixins import BillingModalsMixin
from corehq.apps.accounting.models import SoftwarePlanEdition
from corehq.apps.accounting.utils import (
    get_paused_plan_context,
    get_pending_plan_context,
)
from corehq.apps.app_manager.dbaccessors import domain_has_apps
from corehq.apps.dashboard.models import (
    AppsPaginator,
    DataPaginator,
    ReportsPaginator,
    Tile,
)
from corehq.apps.dashboard.operational_alerts import recent_operational_alerts
from corehq.apps.dashboard.reopen_requests import (
    archive_closing_form_and_refresh,
    closed_case_suggestions,
    closing_form_for_reopen,
    edit_compost_closing_form_and_refresh,
    reopen_requests_page,
    validate_reopen_request,
    validate_request_case,
)
from corehq.apps.domain.decorators import (
    LoginAndDomainMixin,
    login_and_domain_required,
)
from corehq.apps.domain.views.base import DomainViewMixin
from corehq.apps.domain.views.settings import DefaultProjectSettingsView
from corehq.apps.hqwebapp.decorators import use_bootstrap5
from corehq.apps.hqwebapp.view_permissions import user_can_view_reports
from corehq.apps.hqwebapp.views import BasePageView
from corehq.apps.locations.permissions import (
    location_safe,
    user_can_edit_location_types,
)
from corehq.apps.registration.models import SelfSignupWorkflow
from corehq.apps.receiverwrapper.exceptions import LocalSubmissionError
from corehq.apps.users.decorators import require_permission
from corehq.apps.users.models import HqPermissions
from corehq.apps.users.permissions import SUBMISSION_HISTORY_PERMISSION
from corehq.apps.users.views import DefaultProjectUserSettingsView, require_POST
from corehq.form_processor.exceptions import CaseNotFound, MissingFormXml, XFormNotFound
from corehq.form_processor.models import CommCareCase, XFormInstance
from lxml import etree
from corehq.util.context_processors import commcare_hq_names


logger = logging.getLogger(__name__)


def _get_tile(request, slug):
    try:
        tile = [t for t in _get_default_tiles(request) if t.slug == slug][0]
    except IndexError:
        raise Http404()

    return tile


@login_and_domain_required
@location_safe
def dashboard_tile(request, domain, slug):
    tile = _get_tile(request, slug)
    current_page = int(request.GET.get('currentPage', 1))
    items_per_page = int(request.GET.get('itemsPerPage', 5))
    items = list(tile.paginator.paginated_items(current_page, items_per_page))
    return json_response({'items': items})


@login_and_domain_required
@location_safe
def dashboard_tile_total(request, domain, slug):
    tile = _get_tile(request, slug)
    return json_response({'total': tile.paginator.total})


@login_and_domain_required
@require_GET
def dashboard_operational_alerts(request, domain):
    if (domain != 'safisana' or not _can_view_dashboard_submissions(request, domain)
            or not has_privilege(request, privileges.PROJECT_ACCESS)
            or not request.can_access_all_locations):
        return HttpResponseForbidden()
    cache_key = f'collectra:operational-alerts:{domain}:v1'
    alerts = cache.get(cache_key)
    if alerts is None:
        alerts = recent_operational_alerts(domain)
        cache.set(cache_key, alerts, 60)
    return json_response({'alerts': [
        dict(alert, url=reverse('render_form_data', args=[domain, alert['form_id']]))
        for alert in alerts
    ]})


@login_and_domain_required
@location_safe
@require_GET
def dashboard_reopen_requests(request, domain):
    if not _can_reopen_from_dashboard(request, domain):
        return HttpResponseForbidden()
    try:
        requests, next_cursor = reopen_requests_page(
            domain, request.GET.get('view', 'pending'), request.GET.get('cursor') or None,
        )
    except ValueError:
        return HttpResponseBadRequest('Invalid reopening request history page')
    return json_response({'requests': [
        dict(item, url=reverse('render_form_data', args=[domain, item['form_id']]))
        for item in requests
    ], 'next_cursor': next_cursor})


def _can_view_dashboard_submissions(request, domain):
    return (user_can_view_reports(request.project, request.couch_user)
            and request.couch_user.can_view_report(domain, SUBMISSION_HISTORY_PERMISSION))


def _can_reopen_from_dashboard(request, domain):
    return (domain == 'safisana' and request.couch_user.can_edit_data()
            and _can_view_dashboard_submissions(request, domain)
            and has_privilege(request, privileges.PROJECT_ACCESS)
            and request.can_access_all_locations)


def _reopen_candidates(domain, request_id, case_id):
    if not request_id or not case_id or len(request_id) > 80 or len(case_id) > 80:
        raise ValueError('Provide the request ID and the original case ID')
    worker_request = XFormInstance.objects.get_form(request_id, domain)
    validate_reopen_request(worker_request)
    case = CommCareCase.objects.get_case(case_id, domain)
    validate_request_case(worker_request, case)
    closing_form = closing_form_for_reopen(case)
    return worker_request, case, closing_form


@login_and_domain_required
@location_safe
@require_GET
def dashboard_reopen_preview(request, domain):
    if not _can_reopen_from_dashboard(request, domain):
        return HttpResponseForbidden()
    try:
        _, case, closing_form = _reopen_candidates(
            domain, request.GET.get('request_id'), request.GET.get('case_id'))
    except (CaseNotFound, XFormNotFound, MissingFormXml, ValueError, etree.XMLSyntaxError) as error:
        return JsonResponse({'error': str(error)}, status=400)
    if case.type == 'compost' and not has_privilege(request, privileges.DATA_CLEANUP):
        return HttpResponseForbidden()
    return JsonResponse({
        'case_id': case.case_id,
        'case_name': case.name,
        'reopen_mode': 'preserve' if case.type == 'compost' else 'archive',
        'closing_form_sha256': hashlib.sha256(closing_form.get_xml()).hexdigest(),
        'closing_form_id': closing_form.form_id,
        'case_url': reverse('case_data', args=[domain, case.case_id]),
        'form_url': reverse('render_form_data', args=[domain, closing_form.form_id]),
    })


@login_and_domain_required
@location_safe
@require_GET
def dashboard_reopen_candidates(request, domain):
    if not _can_reopen_from_dashboard(request, domain):
        return HttpResponseForbidden()
    try:
        request_id = request.GET.get('request_id')
        if not request_id or len(request_id) > 80:
            raise ValueError('Select a valid reopening request.')
        form = XFormInstance.objects.get_form(request_id, domain)
        candidates = closed_case_suggestions(domain, form, request.GET.get('name'))
    except (XFormNotFound, ValueError) as error:
        return JsonResponse({'error': str(error)}, status=400)
    return JsonResponse({'candidates': candidates})


@login_and_domain_required
@location_safe
@require_POST
def dashboard_reopen_approved(request, domain):
    if not _can_reopen_from_dashboard(request, domain):
        return HttpResponseForbidden()
    try:
        case_id = request.POST.get('case_id')
        worker_request, case, closing_form = _reopen_candidates(
            domain, request.POST.get('request_id'), case_id)
        if (request.POST.get('closing_form_id') != closing_form.form_id
                or request.POST.get('acknowledge_archive') != 'yes'):
            raise ValueError('Review the closing submission and confirm the reopening action')
        if case.type == 'compost':
            if not has_privilege(request, privileges.DATA_CLEANUP):
                return HttpResponseForbidden()
            edit_compost_closing_form_and_refresh(
                case, closing_form, request.couch_user._id, request.POST.get('closing_form_sha256'),
            )
        else:
            archive_closing_form_and_refresh(case, closing_form, request.couch_user._id)
        try:
            worker_request.archive(user_id=request.couch_user._id)
            cache.delete(f'collectra:reopen-requests:{domain}:v1')
        except Exception:
            logger.exception('Case %s reopened but request %s could not be marked handled',
                             case.case_id, worker_request.form_id)
            messages.warning(request, f'{case.name} reopened, but its request status could not be updated. '
                             'The case remains open; contact an HQ administrator to review the request.')
            return HttpResponseRedirect(reverse('dashboard_domain', args=[domain]))
        logger.info('Safisana reopening approved: request=%s case=%s closing_form=%s supervisor=%s',
                    request.POST.get('request_id'), case.case_id, closing_form.form_id,
                    request.couch_user._id)
        if case.type == 'compost':
            messages.success(request, f'Reopened {case.name} while retaining its bagging submission. '
                             'Sync the worker device to see the reopened case.')
        else:
            messages.success(request, f'Archived the closing submission for {case.name}. '
                             'Sync the worker device to see the reopened case.')
    except LocalSubmissionError:
        logger.exception('Could not verify reopening submission correction')
        messages.error(request, 'Could not verify the reopening correction. Review the case and request before retrying.')
    except (CaseNotFound, XFormNotFound, MissingFormXml, ValueError, etree.XMLSyntaxError) as error:
        messages.error(request, f'Reopening was not completed or verified: {error}')
    return HttpResponseRedirect(reverse('dashboard_domain', args=[domain]))


@method_decorator(use_bootstrap5, name='dispatch')
@method_decorator(always_allow_project_access, name='dispatch')
@location_safe
class DomainDashboardView(LoginAndDomainMixin, BillingModalsMixin, BasePageView, DomainViewMixin):
    urlname = 'dashboard_domain'
    page_title = gettext_noop("Dashboard")
    template_name = 'dashboard/base.html'

    @property
    def main_context(self):
        context = super(DomainDashboardView, self).main_context
        context.update({
            'domain': self.domain,
        })
        return context

    @property
    def page_url(self):
        return reverse(self.urlname, args=[self.domain])

    @property
    def page_context(self):
        tile_contexts = []
        for tile in _get_default_tiles(self.request):
            if tile.is_visible:
                tile_context = {
                    'title': tile.title,
                    'slug': tile.slug,
                    'icon': tile.icon,
                    'url': tile.get_url(self.request),
                    'help_text': tile.help_text,
                }
                if tile.paginator_class:
                    tile_context.update({
                        'has_item_list': True,
                    })
                tile_contexts.append(tile_context)
        couch_user = self.request.couch_user
        welcome_name = (getattr(couch_user, 'first_name', None) or '').strip()
        if not welcome_name:
            welcome_name = couch_user.raw_username
        from corehq.apps.export.views.utils import user_can_view_odata_feed
        context = {
            'dashboard_tiles': tile_contexts,
            'welcome_name': welcome_name,
            'show_create_form': any(tile['slug'] == 'applications' for tile in tile_contexts),
            'user_can_view_odata_feed': user_can_view_odata_feed(
                self.domain, self.request.couch_user
            ),
            'show_operational_alerts': (
                self.domain == 'safisana'
                and _can_view_dashboard_submissions(self.request, self.domain)
                and has_privilege(self.request, privileges.PROJECT_ACCESS)
                and self.request.can_access_all_locations
            ),
            'show_reopen_requests': (
                self.domain == 'safisana'
                and self.request.couch_user.can_edit_data()
                and _can_view_dashboard_submissions(self.request, self.domain)
                and has_privilege(self.request, privileges.PROJECT_ACCESS)
                and self.request.can_access_all_locations
            ),
        }
        context.update(get_paused_plan_context(self.request, self.domain))
        context.update(get_pending_plan_context(self.request, self.domain))
        return context


def _get_default_tiles(request):

    def can_edit_users(req):
        return (
            req.couch_user.can_edit_commcare_users()
            or req.couch_user.can_edit_web_users()
        )

    def can_view_apps(req):
        return (
            req.couch_user.can_view_apps()
            and has_privilege(req, privileges.PROJECT_ACCESS)
        )

    def can_view_users(req):
        can_do_something = (
            req.couch_user.can_edit_commcare_users()
            or req.couch_user.can_view_commcare_users()
            or req.couch_user.can_edit_groups()
            or req.couch_user.can_view_groups()
            or req.couch_user.can_view_roles()
        ) and has_privilege(req, privileges.PROJECT_ACCESS)
        return (
            can_do_something
            or req.couch_user.can_edit_web_users()
            or req.couch_user.can_view_web_users()
        )

    def can_view_reports(req):
        return (
            user_can_view_reports(req.project, req.couch_user)
            and has_privilege(req, privileges.PROJECT_ACCESS)
        )

    def can_view_data(req):
        return ((
            req.couch_user.can_edit_data()
            or req.couch_user.can_access_any_exports()
        ) and has_privilege(req, privileges.PROJECT_ACCESS))

    def can_edit_locations_not_users(req):
        if not has_privilege(req, privileges.LOCATIONS):
            return False
        user = req.couch_user
        return not can_edit_users(req) and (
            user.can_edit_locations()
            or user_can_edit_location_types(user, req.domain)
        )

    def can_view_commtrack_setup(req):
        return req.project.commtrack_enabled

    def _can_access_sms(req):
        return has_privilege(req, privileges.OUTBOUND_SMS)

    def _can_access_reminders(req):
        return has_privilege(req, privileges.REMINDERS_FRAMEWORK)

    def can_use_messaging(req):
        return (
            (_can_access_reminders(req) or _can_access_sms(req))
            and not req.couch_user.is_commcare_user()
            and req.couch_user.can_edit_messaging()
        )

    def is_billing_admin(req):
        return req.couch_user.can_edit_billing()

    def apps_link(urlname, req):
        return (
            reverse('default_new_app', args=[req.domain]) if domain_has_apps(req.domain)
            else reverse(urlname, args=[req.domain])
        )

    commcare_name = commcare_hq_names(request)['commcare_hq_names']['COMMCARE_NAME']

    return [
        Tile(
            request,
            title=_('Applications'),
            slug='applications',
            icon='collectra-mark',
            paginator_class=AppsPaginator,
            visibility_check=can_view_apps,
            urlname='form_builder_choice',
            url_generator=apps_link,
            help_text=_('Build, update, and deploy applications'),
        ),
        Tile(
            request,
            title=_('Reports'),
            slug='reports',
            icon='fa fa-line-chart',
            paginator_class=ReportsPaginator,
            urlname='reports_home',
            visibility_check=can_view_reports,
            help_text=_('View worker monitoring reports and inspect project data'),
        ),
        Tile(
            request,
            title=_('{cc_name} Supply Setup').format(cc_name=commcare_name),
            slug='commtrack_setup',
            icon='fa fa-cubes',
            urlname='default_commtrack_setup',
            visibility_check=can_view_commtrack_setup,
            help_text=_("Update {cc_name} Supply Settings").format(cc_name=commcare_name),
        ),
        Tile(
            request,
            title=_('Data'),
            slug='data',
            icon='fa fa-database',
            paginator_class=DataPaginator,
            urlname="data_interfaces_default",
            visibility_check=can_view_data,
            help_text=_('Export and manage data'),
        ),
        Tile(
            request,
            title=_('Users'),
            slug='users',
            icon='fa fa-users',
            urlname=DefaultProjectUserSettingsView.urlname,
            visibility_check=can_view_users,
            help_text=_('Manage accounts for mobile workers and web users'),
        ),
        Tile(
            request,
            title=_('Organization'),
            slug='locations',
            icon='fa fa-sitemap',
            urlname='default_locations_view',
            visibility_check=can_edit_locations_not_users,
            help_text=_('Manage the Organization Hierarchy'),
        ),
        Tile(
            request,
            title=_('Messaging'),
            slug='messaging',
            icon='fa fa-comments',
            urlname='sms_default',
            visibility_check=can_use_messaging,
            help_text=_('Configure and schedule SMS messages and keywords'),
        ),
        Tile(
            request,
            title=_('Settings'),
            slug='settings',
            icon='fa fa-cog',
            urlname=DefaultProjectSettingsView.urlname,
            visibility_check=is_billing_admin,
            help_text=_('Set project-wide settings and manage subscriptions'),
        ),
        Tile(
            request,
            title=_('Help Site'),
            slug='help',
            icon='fa fa-question-circle',
            url='http://help.commcarehq.org/',
            help_text=_("Guides and answers for Collectra"),
        ),
    ]


@require_POST
@login_and_domain_required
@require_permission(HqPermissions.edit_billing)
def dismiss_self_signup(request, domain):
    self_signup = SelfSignupWorkflow.get_in_progress_for_domain(domain)
    if self_signup is not None:
        self_signup.complete_workflow(SoftwarePlanEdition.FREE)
        messages.success(request, _("Subscribed to Free Edition."))

    return HttpResponseRedirect(reverse(DomainDashboardView.urlname, args=[domain]))
