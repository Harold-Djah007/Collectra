from unittest.mock import patch
from uuid import uuid4

from django.test import SimpleTestCase

from corehq.apps.app_manager.exceptions import XFormValidationFailed
from corehq.apps.app_manager.tests.app_factory import AppFactory
from corehq.apps.app_manager.tests.util import get_simple_form


class ReleaseValidationCacheTests(SimpleTestCase):
    def setUp(self):
        super().setUp()
        self.cache_scope = uuid4().hex

    def make_form(self, app_id, source, origin_id=None, form_id=None, domain='release-cache'):
        factory = AppFactory(f'{domain}-{self.cache_scope}')
        _, form = factory.new_basic_module('module', 'case')
        if form_id is not None:
            form.unique_id = form_id
        factory.app._id = app_id
        factory.app.copy_of = origin_id
        # Stage the source as make_build does, preserving the editor's validation result.
        factory.app.lazy_put_attachment(source, f'{form.unique_id}.xml')
        return form

    @patch('corehq.apps.app_manager.models.forms.validate_xform')
    def test_editor_and_releases_reuse_validation_only_for_identical_source(self, validate):
        source = get_simple_form(xmlns='original')
        editor = self.make_form('editor', source)
        editor.validate_form()
        for build_id in ('release-1', 'release-2'):
            self.make_form(build_id, source, 'editor', editor.unique_id).validate_form()
        assert validate.call_count == 1

        edited = self.make_form('release-3', get_simple_form(xmlns='edited'), 'editor', editor.unique_id)
        edited.validate_form()
        assert validate.call_count == 2

        other = self.make_form('release-4', source, 'editor', editor.unique_id, domain='other-domain')
        other.validate_form()
        assert validate.call_count == 3

        unrelated = self.make_form('release-5', source, 'another-editor', editor.unique_id)
        unrelated.validate_form()
        assert validate.call_count == 4

    @patch('corehq.apps.app_manager.models.forms.validate_xform')
    def test_formplayer_failure_is_retried(self, validate):
        validate.side_effect = [XFormValidationFailed('Service timed out'), None]
        form = self.make_form('editor', get_simple_form(xmlns='retry'))
        with self.assertRaises(XFormValidationFailed):
            form.validate_form()
        form.validate_form()
        assert validate.call_count == 2

    @patch('corehq.apps.app_manager.models.forms.validate_xform')
    def test_formplayer_generation_change_invalidates_shared_result(self, validate):
        form = self.make_form('editor', get_simple_form(xmlns='generation'))
        with self.settings(FORMPLAYER_VALIDATION_CACHE_GENERATION='first'):
            form.validate_form()
            form.validate_form()
        with self.settings(FORMPLAYER_VALIDATION_CACHE_GENERATION='second'):
            form.validate_form()
        assert validate.call_count == 2

    @patch('corehq.apps.app_manager.models.forms.validate_xform')
    def test_release_validator_refuses_to_continue_after_formplayer_failure(self, validate):
        form = self.make_form('release', get_simple_form(xmlns='outage'), origin_id='editor')
        validate.side_effect = [XFormValidationFailed('Service timed out'), None]
        questions = [{'value': '/data/question1', 'tag': 'input'}]
        with patch.object(type(form), 'cached_get_questions', return_value=questions):
            with self.assertRaises(XFormValidationFailed):
                form.validate_for_build()
            assert form.validate_for_build() == []
        assert validate.call_count == 2

    @patch('corehq.apps.app_manager.models.forms.validate_xform')
    def test_explicit_clear_invalidates_release_cache_entry(self, validate):
        source = get_simple_form(xmlns='clear-cache')
        editor = self.make_form('editor', source)
        release = self.make_form('release', source, 'editor', editor.unique_id)
        editor.validate_form()
        release.validate_form()
        assert validate.call_count == 1

        editor.clear_validation_cache()
        release.validate_form()
        assert validate.call_count == 2
