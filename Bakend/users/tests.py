from datetime import timedelta

from django.core.management import call_command
from django.test import TestCase, override_settings
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIRequestFactory, APIClient, force_authenticate
from unittest.mock import patch

from users.views import ProfileView
from users.models import AdminNotification
from Bakend import settings as backend_settings


class ProfilePhotoTests(TestCase):
    def test_profile_response_returns_absolute_photo_url(self):
        User = get_user_model()
        user = User.objects.create_user(
            username='photo_user',
            email='photo@example.com',
            password='password123',
            is_active=True,
        )
        user.photo = SimpleUploadedFile(
            'avatar.jpg',
            b'fake-image-bytes',
            content_type='image/jpeg',
        )
        user.save()

        factory = APIRequestFactory()
        request = factory.get('/profile/')
        force_authenticate(request, user=user)

        response = ProfileView.as_view()(request)

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data['photo_url'].startswith('http://testserver/'))


class RenderOriginSettingsTests(TestCase):
    def test_build_cors_allowed_origins_adds_loopback_alias_for_local_frontend(self):
        origins = backend_settings.build_cors_allowed_origins(
            frontend_url='http://localhost:8080',
            raw_value='',
            is_render=False,
        )

        self.assertIn('http://localhost:8080', origins)
        self.assertIn('http://127.0.0.1:8080', origins)

    @override_settings(
        CORS_ALLOWED_ORIGINS=['http://127.0.0.1:8080'],
        CORS_ALLOWED_ORIGIN_REGEXES=[],
    )
    def test_registration_preflight_allows_loopback_frontend_origin(self):
        response = self.client.options(
            '/api/users/register/',
            HTTP_ORIGIN='http://127.0.0.1:8080',
            HTTP_ACCESS_CONTROL_REQUEST_METHOD='POST',
            HTTP_ACCESS_CONTROL_REQUEST_HEADERS='content-type',
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Access-Control-Allow-Origin'], 'http://127.0.0.1:8080')

    def test_build_cors_allowed_origins_adds_render_hostnames_when_missing(self):
        origins = backend_settings.build_cors_allowed_origins(
            frontend_url='https://frontend.onrender.com',
            raw_value='',
            is_render=True,
        )

        self.assertIn('https://frontend.onrender.com', origins)
        self.assertIn('https://www.frontend.onrender.com', origins)
        self.assertNotIn('https://*.onrender.com', origins)

    def test_build_cors_allowed_origin_regexes_supports_render_hosts(self):
        regexes = backend_settings.build_cors_allowed_origin_regexes(
            frontend_url='https://frontend.onrender.com',
            raw_value='',
            is_render=True,
        )

        self.assertTrue(any('frontend\.onrender\.com' in regex for regex in regexes))


class RegistrationFailureHandlingTests(TestCase):
    @override_settings(DEBUG=False, EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
    def test_register_succeeds_even_if_plan_creation_fails(self):
        client = APIClient()
        User = get_user_model()

        with patch('users.signals.UserPlan.objects.create', side_effect=Exception('plan-failed')):
            response = client.post('/api/users/register/', {
                'first_name': 'Plan',
                'last_name': 'Failure',
                'email': 'planfailuser@example.com',
                'password': 'Password123!',
                'password2': 'Password123!',
                'accepted_terms': True,
            }, format='json')

        self.assertEqual(response.status_code, 201)
        self.assertTrue(User.objects.filter(email='planfailuser@example.com').exists())

    def test_registration_failure_does_not_return_success_after_transaction_rollback(self):
        client = APIClient()
        User = get_user_model()

        with patch('users.views.RefreshToken.for_user', side_effect=RuntimeError('token-failed')):
            response = client.post('/api/users/register/', {
                'first_name': 'Token',
                'last_name': 'Failure',
                'email': 'tokenfailuser@example.com',
                'password': 'Password123!',
                'password2': 'Password123!',
                'accepted_terms': True,
            }, format='json')

        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.data['code'], 'registration_failed')
        self.assertFalse(User.objects.filter(email='tokenfailuser@example.com').exists())


class RegistrationTests(TestCase):
    def test_register_creates_account_without_wallet_and_allows_email_login(self):
        client = APIClient()
        response = client.post('/api/users/register/', {
            'first_name': 'Ada',
            'last_name': 'Lovelace',
            'email': 'manualverify1@example.com',
            'password': 'Password123!',
            'password2': 'Password123!',
            'accepted_terms': True,
        }, format='json')

        self.assertEqual(response.status_code, 201)
        User = get_user_model()
        user = User.objects.get(email='manualverify1@example.com')
        self.assertEqual(user.first_name, 'Ada')
        self.assertEqual(user.last_name, 'Lovelace')
        self.assertTrue(user.is_active)
        self.assertTrue(user.is_email_verified)
        self.assertIsNotNone(user.terms_accepted_at)
        self.assertEqual(user.terms_version, '1.0')
        self.assertIsNone(user.wallet_address)
        self.assertNotIn('next_step', response.data)
        self.assertEqual(response.data['user']['first_name'], 'Ada')
        self.assertEqual(response.data['user']['last_name'], 'Lovelace')
        self.assertEqual(response.data['user']['full_name'], 'Ada Lovelace')

        login_response = client.post('/api/users/login/', {
            'email': 'manualverify1@example.com',
            'password': 'Password123!',
        }, format='json')
        self.assertEqual(login_response.status_code, 200)
        self.assertEqual(login_response.data['user']['full_name'], 'Ada Lovelace')

        client.force_authenticate(user=user)
        profile_response = client.get('/api/users/profile/')
        self.assertEqual(profile_response.status_code, 200)
        self.assertEqual(profile_response.data['first_name'], 'Ada')
        self.assertEqual(profile_response.data['last_name'], 'Lovelace')
        self.assertEqual(profile_response.data['full_name'], 'Ada Lovelace')

    def test_register_rejects_password_confirmation_mismatch(self):
        response = APIClient().post('/api/users/register/', {
            'first_name': 'Test',
            'last_name': 'User',
            'email': 'mismatch@example.com',
            'password': 'Password123!',
            'password2': 'Different123!',
            'accepted_terms': True,
        }, format='json')

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data.get('code'), 'password_mismatch')

    def test_register_requires_terms_acceptance(self):
        response = APIClient().post('/api/users/register/', {
            'first_name': 'No',
            'last_name': 'Consent',
            'email': 'termsmissing@example.com',
            'password': 'Password123!',
            'password2': 'Password123!',
            'accepted_terms': False,
        }, format='json')

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data.get('code'), 'terms_not_accepted')
        self.assertFalse(get_user_model().objects.filter(email='termsmissing@example.com').exists())

    def test_register_rejects_missing_terms_acceptance(self):
        response = APIClient().post('/api/users/register/', {
            'first_name': 'Missing',
            'last_name': 'Consent',
            'email': 'termsabsent@example.com',
            'password': 'Password123!',
            'password2': 'Password123!',
        }, format='json')

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data.get('code'), 'terms_not_accepted')
        self.assertFalse(get_user_model().objects.filter(email='termsabsent@example.com').exists())


class LoginViewTests(TestCase):
    def test_login_returns_access_and_refresh_tokens_for_verified_user(self):
        User = get_user_model()
        user = User.objects.create_user(
            username='loginuser',
            email='loginuser@example.com',
            password='Password123!',
            is_active=True,
            is_email_verified=True,
        )

        client = APIClient()
        response = client.post('/api/users/login/', {
            'username': 'loginuser',
            'password': 'Password123!',
        }, format='json')

        self.assertEqual(response.status_code, 200)
        self.assertIn('access', response.data)
        self.assertIn('refresh', response.data)
        self.assertEqual(response.data['user']['email'], user.email)


class LogoutViewTests(TestCase):
    def test_logout_clears_auth_cookies_without_an_active_access_token(self):
        client = APIClient()
        client.cookies['access'] = 'expired-access-token'
        client.cookies['refresh'] = 'stale-refresh-token'

        response = client.post('/api/users/logout/', {}, format='json')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.cookies['access']['max-age'], 0)
        self.assertEqual(response.cookies['refresh']['max-age'], 0)


class AdminNotificationTests(TestCase):
    def setUp(self):
        self.User = get_user_model()

    def test_new_user_registration_creates_notification(self):
        user = self.User.objects.create_user(
            username='newmember',
            email='newmember@example.com',
            password='Password123!',
        )

        notification = AdminNotification.objects.get(
            event_type='user_registered',
            user=user,
        )
        self.assertIn(user.username, notification.message)
        self.assertFalse(notification.is_read)

    def test_plan_activation_creates_notification(self):
        user = self.User.objects.create_user(
            username='planmember',
            email='planmember@example.com',
            password='Password123!',
        )
        plan = user.user_plan
        plan.plan_name = 'Starter'
        plan.save()

        notification = AdminNotification.objects.get(
            event_type='plan_activated',
            user=user,
        )
        self.assertIn('Starter', notification.message)

    def test_expired_plan_notification_is_created_only_once(self):
        user = self.User.objects.create_user(
            username='expiredmember',
            email='expiredmember@example.com',
            password='Password123!',
        )
        user.plan_name = 'Pro'
        user.plan_expiry_date = timezone.now() - timedelta(days=1)
        user.save(update_fields=['plan_name', 'plan_expiry_date'])

        call_command('notify_expired_plans', stdout=None)
        call_command('notify_expired_plans', stdout=None)

        self.assertEqual(
            AdminNotification.objects.filter(
                event_type='plan_expired',
                user=user,
            ).count(),
            1,
        )

    def test_admin_index_shows_notifications_panel(self):
        user = self.User.objects.create_superuser(
            username='adminmember',
            email='adminmember@example.com',
            password='Password123!',
        )
        self.client.force_login(user)

        response = self.client.get('/admin/')

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Notificaciones de RiseMe')
        self.assertContains(
            response,
            reverse('admin:users_adminnotification_changelist'),
        )
