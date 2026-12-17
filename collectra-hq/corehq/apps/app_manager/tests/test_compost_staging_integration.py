"""Disposable stored-application acceptance checks for the compost rollout.

Only a generated QA domain and application are used. The command's hard-coded
production identifiers are patched to the generated IDs; its storage, preview,
hash checks, saving, and HQ form rendering are real.
"""
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.core.management.base import CommandError
from django.test import TestCase
from lxml import etree

from corehq.apps.app_manager.compost_registration import FORM_ID, NS, PLANT, XMLNS
from corehq.apps.app_manager.dbaccessors import get_app
from corehq.apps.app_manager.management.commands import stage_safisana_compost_plant as stage
from corehq.apps.app_manager.models import Application, Module
from corehq.apps.app_manager.models.form_actions import ConditionalCaseUpdate
from corehq.apps.domain.shortcuts import create_domain


class CompostStoredAppAcceptanceTest(TestCase):
    domain = 'collectra-compost-staging-qa'

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.project = create_domain(cls.domain)

    @classmethod
    def tearDownClass(cls):
        cls.project.delete()
        super().tearDownClass()

    def test_preview_apply_and_render_keep_form_identity_and_mapping(self):
        fixture = (Path(__file__).resolve().parents[5]
                   / 'deploy/local-testing/recovery/processing-plant/processing-plant-form-recovery.json')
        forms = json.loads(fixture.read_text(encoding='utf-8'))['forms']
        original = next(form['xml'] for form in forms if form['form_id'] == FORM_ID)
        other = next(form for form in forms if form['form_id'] != FORM_ID)

        app = Application.new_app(self.domain, 'Isolated Processing - Plant QA')
        module = app.add_module(Module.new_module('Compost QA', 'en'))
        module.case_type = 'compost_batch'
        compost = app.new_form(module.id, 'Compost batch registration', 'en', attachment=original)
        compost.requires = 'none'
        compost.actions.open_case.condition.type = 'always'
        compost.actions.open_case.name_update = ConditionalCaseUpdate(question_path='/data/naming/batch_number')
        compost.actions.update_case.condition.type = 'always'
        compost.actions.update_case.update = {
            'source_name': ConditionalCaseUpdate(question_path='/data/src_1/name'),
            'source_kg': ConditionalCaseUpdate(question_path='/data/src_1/src_1_quantity'),
        }
        sentinel = app.new_form(module.id, other['form_name'], 'en', attachment=other['xml'])
        app.save()
        app_id, form_id, other_id = app._id, compost.unique_id, sentinel.unique_id

        def read():
            return get_app(self.domain, app_id)

        def case_binds(form):
            result = form.render_xform()
            root = etree.fromstring(result.encode('utf-8') if isinstance(result, str) else result)
            return root, {
                node.get('nodeset'): (node.get('calculate'), node.get('relevant'))
                for node in root.xpath('//x:bind', namespaces=NS)
                if '/case/' in node.get('nodeset', '')
            }

        initial = read()
        before_xml = initial.fetch_attachment(form_id + '.xml')
        other_xml = initial.fetch_attachment(other_id + '.xml')
        before_actions = initial.get_form(form_id).actions.to_json()
        _, old_case_binds = case_binds(initial.get_form(form_id))
        self.assertTrue(old_case_binds)
        original_sha = hashlib.sha256(before_xml).hexdigest()

        def qa_get_app(domain, requested_app_id):
            self.assertEqual(domain, 'safisana')  # command's intended production domain
            self.assertEqual(requested_app_id, app_id)
            return read()  # deliberately redirect to the generated QA domain

        with TemporaryDirectory() as directory, \
                patch.object(stage, 'APP_ID', app_id), patch.object(stage, 'FORM_ID', form_id), \
                patch.object(stage, 'get_app', side_effect=qa_get_app):
            stage.Command().handle(output_dir=directory)
            self.assertEqual(read()._rev, initial._rev)
            self.assertEqual(read().fetch_attachment(form_id + '.xml'), before_xml)
            backup = Path(directory) / f'{app_id}-{form_id}-{original_sha}-original.xml'
            self.assertEqual(backup.read_bytes(), before_xml)
            with self.assertRaisesRegex(CommandError, 'changed or no reviewed hash'):
                stage.Command().handle(output_dir=directory, apply=True, expected_sha256='wrong-hash')
            self.assertEqual(read()._rev, initial._rev)
            stage.Command().handle(output_dir=directory, apply=True, expected_sha256=original_sha)

            revised = read()
            self.assertNotEqual(revised._rev, initial._rev)
            self.assertEqual(revised._id, app_id)
            self.assertEqual(revised.get_form(form_id).unique_id, form_id)
            self.assertEqual(revised.fetch_attachment(other_id + '.xml'), other_xml)
            self.assertEqual(revised.get_form(form_id).actions.to_json(), before_actions)
            self.assertEqual(len(list(revised.get_module(0).get_forms())), 2)
            root, new_case_binds = case_binds(revised.get_form(form_id))
            self.assertEqual(old_case_binds, new_case_binds)
            data = root.xpath('//x:model/x:instance[not(@id)]/*', namespaces=NS)[0]
            self.assertEqual(etree.QName(data).namespace, XMLNS)
            self.assertTrue(root.xpath('//x:bind[@nodeset=$path]', namespaces=NS, path=PLANT))

            with self.assertRaisesRegex(CommandError, 'already present'):
                stage.Command().handle(output_dir=directory, apply=True, expected_sha256=original_sha)
            self.assertEqual(read()._rev, revised._rev)
