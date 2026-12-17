"""Real storage checks for Processing - Plant, on disposable test databases only."""
import hashlib
from uuid import uuid4
from unittest.mock import patch

from django.conf import settings
from django.core.signals import request_finished
from django.db import close_old_connections
from django.test import TestCase
from lxml import etree

from corehq.apps.app_manager.models import Application
from corehq.apps.dashboard import reopen_requests
from corehq.apps.domain.shortcuts import create_domain
from corehq.apps.ota.views import get_restore_response
from corehq.apps.receiverwrapper.util import submit_form_locally
from corehq.apps.users.models import CommCareUser
from corehq.apps.users.util import normalize_username
from corehq.form_processor.models import CommCareCase, XFormInstance
from corehq.form_processor.tests.utils import sharded


AIR_QUALITY_XMLNS = 'http://openrosa.org/formdesigner/B16CAC25-02DB-499C-B84C-EA768F5092E4'
CASE_XMLNS = 'http://commcarehq.org/case/transaction/v2'
QA_FORM_XMLNS = 'http://collectra.invalid/qa/compost-case'


@sharded
class PlantWorkflowStorageTest(TestCase):
    domain = 'collectra-plant-workflow-qa'

    @classmethod
    def setUpClass(cls):
        assert settings.UNIT_TESTING, 'Only run on a disposable Django test database'
        super().setUpClass()
        cls.project = create_domain(cls.domain)
        cls.app = Application.new_app(cls.domain, 'Synthetic Plant workflow QA')
        cls.app.save()

    @classmethod
    def tearDownClass(cls):
        cls.project.delete()
        super().tearDownClass()

    def setUp(self):
        super().setUp()
        self.user_id = uuid4().hex

    def submit(self, xmlns, answers):
        instance_id = uuid4().hex
        xml = f'''
        <data xmlns="{xmlns}" name="Synthetic QA" uiVersion="1" version="1">
          <meta xmlns="http://openrosa.org/xforms">
            <deviceID>synthetic-test</deviceID>
            <timeStart>2026-12-01T09:00:00.000Z</timeStart>
            <timeEnd>2026-12-01T09:01:00.000Z</timeEnd>
            <username>qa</username>
            <userID>{self.user_id}</userID>
            <instanceID>{instance_id}</instanceID>
          </meta>
          {answers}
        </data>'''.encode()
        result = submit_form_locally(xml, self.domain, app_id=self.app._id, max_wait=None)
        form = XFormInstance.objects.get_form(result.xform.form_id, self.domain)
        self.assertEqual(form.state, XFormInstance.NORMAL)
        return form

    def restore_cases(self, worker, case_id):
        # Use HQ's real full mobile restore path and its cache, not a mock.
        response, _ = get_restore_response(
            self.domain, worker, version='2.0', force_cache=True, fail_hard=True,
        )
        try:
            self.assertEqual(response.status_code, 200)
            xml = b''.join(response.streaming_content) if response.streaming else response.content
        finally:
            # Django's test client also disconnects this receiver while closing
            # responses, so request cleanup cannot close the TestCase transaction.
            was_connected = request_finished.disconnect(close_old_connections)
            try:
                response.close()
            finally:
                if was_connected:
                    request_finished.connect(close_old_connections)
        root = etree.fromstring(xml)
        return root.xpath('//*[local-name()="case" and @case_id=$case_id]', case_id=case_id)

    def test_compost_reopening_restores_original_case_and_keeps_registration(self):
        worker = CommCareUser.create(
            self.domain,
            username=normalize_username('plant-qa-' + uuid4().hex[:8], self.domain),
            password=uuid4().hex,
            created_by=None, created_via=None,
        )
        self.addCleanup(worker.delete, self.domain, deleted_by=None)
        self.user_id = worker.user_id
        case_id = uuid4().hex
        case_name = 'QA-COMPOST-01'
        original = self.submit(QA_FORM_XMLNS, f'''
            <case xmlns="{CASE_XMLNS}" case_id="{case_id}" user_id="{self.user_id}"
                  date_modified="2026-12-01T09:00:00Z">
              <create><case_type>compost</case_type><case_name>{case_name}</case_name>
                <owner_id>{self.user_id}</owner_id></create>
              <update><quantity_kg>123</quantity_kg><phase>bagging</phase></update>
            </case>''')
        close = self.submit(reopen_requests.BAGGING_XMLNS, f'''
            <case xmlns="{CASE_XMLNS}" case_id="{case_id}" user_id="{self.user_id}"
                  date_modified="2026-12-01T09:03:00Z">
              <update><phase>finished</phase><kg_bagged_total>123</kg_bagged_total>
                <bags_filled_total>17</bags_filled_total></update><close/></case>
            <bagging><last_material_processed>yes</last_material_processed>
              <phase>finished</phase><new_kg_bagged>123</new_kg_bagged>
              <new_bags_filled>17</new_bags_filled></bagging>''')
        case = CommCareCase.objects.get_case(case_id, self.domain)
        self.assertTrue(case.closed)
        self.assertEqual(case.get_case_property('phase'), 'finished')
        # Prime a full restore while the case is closed. Reopening must invalidate it.
        self.assertEqual(self.restore_cases(worker, case_id), [])
        request_form = self.submit(reopen_requests.COMPOST_REQUEST_XMLNS, f'''
            <existing_batch_name>{case_name}</existing_batch_name>
            <batch_start_date>2026-12-01</batch_start_date><reason>Synthetic QA</reason>''')
        with patch.object(reopen_requests, 'SAFISANA_DOMAIN', self.domain), \
                patch.object(reopen_requests, 'APP_ID', self.app._id):
            pending, _ = reopen_requests.reopen_requests_page(self.domain)
            self.assertIn(request_form.form_id, [row['form_id'] for row in pending])
            candidates = reopen_requests.closed_case_suggestions(self.domain, request_form)
            self.assertEqual([row['case_id'] for row in candidates], [case_id])
            reopen_requests.validate_request_case(request_form, case)
            closing = reopen_requests.closing_form_for_reopen(case)
            self.assertEqual(closing.form_id, close.form_id)
            original_closing_xml = closing.get_xml()
            reopen_requests.edit_compost_closing_form_and_refresh(
                case, closing, self.user_id, hashlib.sha256(original_closing_xml).hexdigest(),
            )
            request_form.archive(user_id=self.user_id)
            handled, _ = reopen_requests.reopen_requests_page(self.domain, 'history')
            self.assertIn(request_form.form_id, [row['form_id'] for row in handled])
        reopened = CommCareCase.objects.get_case(case_id, self.domain)
        self.assertFalse(reopened.closed)
        self.assertEqual(reopened.case_id, case_id)
        self.assertEqual(reopened.name, case_name)
        self.assertEqual(str(reopened.dynamic_case_properties()['quantity_kg']), '123')
        self.assertEqual(XFormInstance.objects.get_form(original.form_id, self.domain).state,
                         XFormInstance.NORMAL)
        self.assertEqual(reopened.get_case_property('phase'), 'bagging')
        self.assertEqual(str(reopened.get_case_property('kg_bagged_total')), '123')
        self.assertEqual(str(reopened.get_case_property('bags_filled_total')), '17')
        active_bagging = XFormInstance.objects.get_form(close.form_id, self.domain)
        self.assertEqual(active_bagging.state, XFormInstance.NORMAL)
        self.assertEqual(str(active_bagging.form_data['bagging']['new_bags_filled']), '17')
        self.assertEqual(str(active_bagging.form_data['bagging']['new_kg_bagged']), '123')
        self.assertEqual(active_bagging.form_data['bagging']['phase'], 'finished')
        self.assertEqual(active_bagging.form_data['bagging']['last_material_processed'], 'yes')
        self.assertTrue(active_bagging.deprecated_form_id)
        previous = XFormInstance.objects.get_form(active_bagging.deprecated_form_id, self.domain)
        self.assertEqual(previous.state, XFormInstance.DEPRECATED)
        self.assertEqual(previous.get_xml(), original_closing_xml)
        restored_cases = self.restore_cases(worker, case_id)
        self.assertEqual(len(restored_cases), 1)
        restored = restored_cases[0]
        self.assertEqual(restored.xpath('.//*[local-name()="phase"]/text()'), ['bagging'])
        self.assertEqual(restored.xpath('.//*[local-name()="kg_bagged_total"]/text()'), ['123'])
        self.assertEqual(restored.xpath('.//*[local-name()="bags_filled_total"]/text()'), ['17'])

    def test_four_air_quality_locations_are_stored_with_all_measurements(self):
        # This exercises real HQ submission and persistence, not client-side
        # XPath evaluation; all values are synthetic and within valid ranges.
        rows = ''.join(f'''
            <air_quality_monitoring><locations>location_{index}</locations>
              <so2>{index}.1</so2><no2>{index}.2</no2>
              <pm10>{index}.3</pm10><pm25>{index}.4</pm25>
            </air_quality_monitoring>''' for index in range(1, 5))
        form = self.submit(AIR_QUALITY_XMLNS, f'''
            <date>2026-12-01</date><number_of_locations>4</number_of_locations>{rows}''')
        data = form.form_data
        self.assertEqual(str(data['number_of_locations']), '4')
        locations = data['air_quality_monitoring']
        self.assertEqual(len(locations), 4)
        for index, row in enumerate(locations, 1):
            self.assertEqual(row['locations'], f'location_{index}')
            for pollutant, fraction in [('so2', 1), ('no2', 2), ('pm10', 3), ('pm25', 4)]:
                self.assertEqual(float(row[pollutant]), float(f'{index}.{fraction}'))
