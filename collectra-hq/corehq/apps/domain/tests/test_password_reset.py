import re
from urllib.parse import urlsplit
from unittest.mock import Mock, patch

from django.contrib.auth.tokens import default_token_generator

from django.test import TestCase, override_settings

from corehq import privileges

from corehq.apps.domain.auth import get_active_users_by_email
from corehq.apps.domain.forms import send_password_reset_email
from corehq.apps.domain.shortcuts import create_domain
from corehq.apps.users.models import WebUser, CommCareUser
from corehq.apps.users.util import generate_mobile_username
from corehq.util.test_utils import privilege_enabled


class PasswordResetTest(TestCase):
    domain = 'password-reset-test'

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.project = create_domain(cls.domain)

    @classmethod
    def tearDownClass(cls):
        cls.project.delete()
        super().tearDownClass()

    def test_missing(self):
        self.assertEqual(0, len(list(get_active_users_by_email('missing@example.com'))))

    def test_web_user_lookup(self):
        email = 'web-user@example.com'
        web_user = WebUser.create(self.domain, email, 's3cr3t', None, None)
        self.addCleanup(web_user.delete, self.domain, deleted_by=None)
        results = list(get_active_users_by_email(email))
        self.assertEqual(1, len(results))
        self.assertEqual(web_user.username, results[0].username)

    def test_web_user_by_email(self):
        email = 'web-user-email@example.com'
        web_user = WebUser.create(self.domain, 'web-user2@example.com', 's3cr3t', None, None, email=email)
        self.addCleanup(web_user.delete, self.domain, deleted_by=None)
        self.assertEqual(0, len(list(get_active_users_by_email(email))))

    def test_mobile_worker_excluded(self):
        email = 'mw-excluded@example.com'
        mobile_worker = CommCareUser.create(self.domain, 'mw-excluded', 's3cr3t', None, None, email=email)
        self.addCleanup(mobile_worker.delete, self.domain, deleted_by=None)
        results = list(get_active_users_by_email(email))
        self.assertEqual(0, len(results))

    @privilege_enabled(privileges.TWO_STAGE_MOBILE_WORKER_ACCOUNT_CREATION)
    def test_mobile_worker_included_with_flag(self):
        email = 'mw-included@example.com'
        mobile_worker = CommCareUser.create(self.domain, 'mw-included', 's3cr3t', None, None, email=email)
        self.addCleanup(mobile_worker.delete, self.domain, deleted_by=None)
        results = list(get_active_users_by_email(email))
        self.assertEqual(1, len(results))
        self.assertEqual(mobile_worker.username, results[0].username)

    def test_mobile_worker_lookup(self):
        chosen_username = 'active-user'
        email = 'mw-included@example.com'
        mobile_system_username = generate_mobile_username(chosen_username, self.domain, False)
        active_user = CommCareUser.create(self.domain, mobile_system_username, 's3cr3t', None, None, email=email)
        self.addCleanup(active_user.delete, self.domain, deleted_by=None)
        results = list(get_active_users_by_email(mobile_system_username))
        self.assertEqual(1, len(results))
        self.assertEqual(active_user.username, results[0].username)

    @privilege_enabled(privileges.TWO_STAGE_MOBILE_WORKER_ACCOUNT_CREATION)
    def test_domain_limited_mobile_worker_lookup(self):
        other_domain = 'other-domain'
        email = 'active-user@example.com'

        web_user = WebUser.create(self.domain, email, 's3cr3t', None, None)
        included_mobile_worker = CommCareUser.create(self.domain, 'included-user',
                                                     's3cr3t', None, None, email=email)
        excluded_user = CommCareUser.create(other_domain, 'excluded-user', 's3cr3t', None, None, email=email)

        self.addCleanup(excluded_user.delete, other_domain, deleted_by=None)
        self.addCleanup(included_mobile_worker.delete, self.domain, deleted_by=None)
        self.addCleanup(web_user.delete, self.domain, deleted_by=None)

        results = list(get_active_users_by_email(email, self.domain))
        self.assertEqual(2, len(results))
        results_usernames = [user.username for user in results]
        self.assertIn(included_mobile_worker.username, results_usernames)
        self.assertIn(web_user.username, results_usernames)

    @override_settings(IS_SAAS_ENVIRONMENT=False, BASE_ADDRESS='collectra.test', DEFAULT_PROTOCOL='https')
    def test_reset_email_uses_configured_public_address(self):
        user = Mock(pk=1)
        user.has_usable_password.return_value = True
        prefix = 'corehq.apps.domain.forms.'
        with patch(prefix + 'get_request') as request, \
                patch(prefix + 'get_current_site') as site, \
                patch(prefix + 'CouchUser.from_django_user') as couch_user, \
                patch(prefix + 'default_token_generator.make_token', return_value='test-token'), \
                patch(prefix + 'project_logo_emails_context', return_value={}), \
                patch(prefix + 'render_to_string', return_value='message') as render, \
                patch(prefix + 'send_html_email_async.delay'):
            request.return_value.is_secure.return_value = False
            site.return_value.domain = 'example.com'
            couch_user.return_value.get_email.return_value = 'worker@example.com'
            send_password_reset_email([user])
            self.assertEqual(render.call_count, 3)
            for call in render.call_args_list:
                context = call.args[1]
                self.assertEqual(context['domain'], 'collectra.test')
                self.assertEqual(context['protocol'], 'https')

    @override_settings(IS_SAAS_ENVIRONMENT=False, BASE_ADDRESS='collectra.test', DEFAULT_PROTOCOL='https')
    def test_rendered_self_hosted_reset_email_link(self):
        user = Mock(pk=1, username='worker@example.test')
        user.has_usable_password.return_value = True
        user.get_username.return_value = user.username
        prefix = 'corehq.apps.domain.forms.'
        with patch(prefix + 'get_request') as request, \
                patch(prefix + 'get_current_site') as site, \
                patch(prefix + 'CouchUser.from_django_user') as couch_user, \
                patch(prefix + 'default_token_generator.make_token', return_value='abc-testtoken'), \
                patch(prefix + 'project_logo_emails_context', return_value={}), \
                patch(prefix + 'send_html_email_async.delay') as send:
            request.return_value.is_secure.return_value = False
            site.return_value.domain = 'example.com'
            site.return_value.name = 'Collectra'
            couch_user.return_value.get_email.return_value = user.username
            send_password_reset_email([user])

        send.assert_called_once()
        self.assertEqual(send.call_args.args[1], user.username)
        for body in (send.call_args.args[2], send.call_args.kwargs['text_content']):
            self.assertIn('https://collectra.test/', body)
            self.assertIn('abc-testtoken', body)
            self.assertNotIn('http://example.com/', body)
            self.assertNotIn('https://example.com/', body)

    @override_settings(IS_SAAS_ENVIRONMENT=True, BASE_ADDRESS='collectra.test', DEFAULT_PROTOCOL='https',
                       COLLECTRA_USE_CONFIGURED_PASSWORD_RESET_ORIGIN=False)
    def test_saas_reset_email_preserves_request_site(self):
        user = Mock(pk=1)
        user.has_usable_password.return_value = True
        prefix = 'corehq.apps.domain.forms.'
        with patch(prefix + 'get_request') as request, \
                patch(prefix + 'get_current_site') as site, \
                patch(prefix + 'CouchUser.from_django_user') as couch_user, \
                patch(prefix + 'default_token_generator.make_token', return_value='abc-testtoken'), \
                patch(prefix + 'project_logo_emails_context', return_value={}), \
                patch(prefix + 'render_to_string', return_value='message') as render, \
                patch(prefix + 'send_html_email_async.delay'):
            request.return_value.is_secure.return_value = False
            site.return_value.domain = 'saas.test'
            couch_user.return_value.get_email.return_value = 'worker@example.test'
            send_password_reset_email([user])
            for call in render.call_args_list:
                self.assertEqual(call.args[1]['domain'], 'saas.test')
                self.assertEqual(call.args[1]['protocol'], 'http')


    @override_settings(IS_SAAS_ENVIRONMENT=True, BASE_ADDRESS='collectra.test', DEFAULT_PROTOCOL='https',
                       COLLECTRA_USE_CONFIGURED_PASSWORD_RESET_ORIGIN=True)
    def test_collectra_production_environment_uses_configured_origin(self):
        user = Mock(pk=1)
        user.has_usable_password.return_value = True
        prefix = 'corehq.apps.domain.forms.'
        with patch(prefix + 'get_request') as request, \
                patch(prefix + 'get_current_site') as site, \
                patch(prefix + 'CouchUser.from_django_user') as couch_user, \
                patch(prefix + 'default_token_generator.make_token', return_value='abc-testtoken'), \
                patch(prefix + 'project_logo_emails_context', return_value={}), \
                patch(prefix + 'render_to_string', return_value='message') as render, \
                patch(prefix + 'send_html_email_async.delay'):
            request.return_value.is_secure.return_value = False
            site.return_value.domain = 'example.com'
            couch_user.return_value.get_email.return_value = 'worker@example.test'
            send_password_reset_email([user])
            self.assertEqual(render.call_count, 3)
            for call in render.call_args_list:
                self.assertEqual(call.args[1]['domain'], 'collectra.test')
                self.assertEqual(call.args[1]['protocol'], 'https')

    @override_settings(IS_SAAS_ENVIRONMENT=True, BASE_ADDRESS='collectra.test', DEFAULT_PROTOCOL='https',
                       COLLECTRA_USE_CONFIGURED_PASSWORD_RESET_ORIGIN=True,
                       ALLOWED_HOSTS=['testserver', 'collectra.test'])
    def test_collectra_rendered_link_resets_real_test_user_password_once(self):
        email = 'reset-lifecycle@example.test'
        web_user = WebUser.create(self.domain, email, 'Before-Reset-Password-51!', None, None)
        self.addCleanup(web_user.delete, self.domain, deleted_by=None)
        user = next(iter(get_active_users_by_email(email)))
        prefix = 'corehq.apps.domain.forms.'
        # Deliberately simulate a stale Sites row and insecure reverse-proxy request.
        # Capture the real rendered email without delivering it or mocking its token.
        with patch(prefix + 'get_request') as request, \
                patch(prefix + 'get_current_site') as site, \
                patch(prefix + 'project_logo_emails_context', return_value={}), \
                patch(prefix + 'send_html_email_async.delay') as send:
            request.return_value.is_secure.return_value = False
            site.return_value.domain = 'example.com'
            site.return_value.name = 'Collectra'
            send_password_reset_email([user])

        send.assert_called_once()
        body = send.call_args.kwargs['text_content']
        match = re.search(
            r'https://collectra\.test(/accounts/password_reset_confirm/[A-Za-z0-9_-]+/[A-Za-z0-9_-]+/)',
            body,
        )
        self.assertIsNotNone(match, 'Actual reset email must contain the public HTTPS reset URL')
        path = match.group(1)
        token = path.rstrip('/').split('/')[-1]
        self.assertTrue(default_token_generator.check_token(user, token))
        response = self.client.get(path, secure=True, HTTP_HOST='collectra.test')
        self.assertEqual(response.status_code, 302)
        confirm_path = urlsplit(response['Location']).path
        self.assertIn('/set-password/', confirm_path)
        password = 'After-Reset-Password-84!'
        with patch('corehq.apps.domain.views.settings.send_html_email_async.delay'):
            response = self.client.post(
                confirm_path,
                {'new_password1': password, 'new_password2': password},
                secure=True, HTTP_HOST='collectra.test',
            )
        self.assertEqual(response.status_code, 302)
        user.refresh_from_db()
        self.assertTrue(user.check_password(password))
        self.assertFalse(user.check_password('Before-Reset-Password-51!'))
        self.assertFalse(default_token_generator.check_token(user, token))
