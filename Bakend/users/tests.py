from datetime import timedelta
from io import BytesIO
from types import SimpleNamespace

from django.core.management import call_command
from django.test import TestCase, override_settings
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone
from PIL import Image
from tronpy import Tron
from rest_framework.test import APIRequestFactory, APIClient, force_authenticate
from unittest.mock import patch

from users.views import ProfileView
from users.models import (
    AdminNotification,
    PlanPaymentInvoice,
    Transaction,
    UserPlan,
)
from users.plan_payments import (
    InvalidPaymentTransaction,
    TRANSFER_TOPIC,
    _activate_paid_plan,
    _log_matches_invoice,
    check_plan_payment,
    submit_plan_payment_transaction,
)
from plan.models import PlanDefinition
from referrals.models import ReferralSystem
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
        self.assertEqual(response.cookies['access']['max-age'], 60 * 60)
        self.assertEqual(response.cookies['refresh']['max-age'], 30 * 24 * 60 * 60)


class GoogleAuthViewTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.claims = {
            'sub': 'google-subject-123',
            'email': 'google.user@example.com',
            'email_verified': True,
            'given_name': 'Google',
            'family_name': 'User',
        }

    @override_settings(GOOGLE_OAUTH_CLIENT_ID='')
    def test_google_auth_returns_service_unavailable_without_client_id(self):
        response = self.client.post('/api/users/google-auth/', {
            'credential': 'valid-google-token',
            'intent': 'login',
        }, format='json')

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.data['code'], 'google_auth_not_configured')

    @override_settings(GOOGLE_OAUTH_CLIENT_ID='test-client-id')
    @patch('users.views.id_token.verify_oauth2_token')
    def test_google_registration_requires_terms_acceptance(self, verify_token):
        verify_token.return_value = self.claims

        response = self.client.post('/api/users/google-auth/', {
            'credential': 'valid-google-token',
            'intent': 'register',
            'accepted_terms': False,
        }, format='json')

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data['code'], 'terms_not_accepted')
        self.assertFalse(get_user_model().objects.filter(email=self.claims['email']).exists())

    @override_settings(GOOGLE_OAUTH_CLIENT_ID='test-client-id')
    @patch('users.views.id_token.verify_oauth2_token')
    def test_google_registration_creates_verified_account_and_session(self, verify_token):
        verify_token.return_value = self.claims

        response = self.client.post('/api/users/google-auth/', {
            'credential': 'valid-google-token',
            'intent': 'register',
            'accepted_terms': True,
        }, format='json')

        self.assertEqual(response.status_code, 200, response.data)
        self.assertTrue(response.data['created'])
        self.assertIn('access', response.data)
        self.assertEqual(response.cookies['access']['httponly'], True)
        self.assertEqual(response.cookies['refresh']['httponly'], True)
        user = get_user_model().objects.get(email=self.claims['email'])
        self.assertTrue(user.is_email_verified)
        self.assertIsNotNone(user.terms_accepted_at)
        self.assertFalse(user.has_usable_password())

    @override_settings(GOOGLE_OAUTH_CLIENT_ID='test-client-id')
    @patch('users.views.id_token.verify_oauth2_token')
    def test_google_login_uses_existing_verified_email_account(self, verify_token):
        verify_token.return_value = self.claims
        user = get_user_model().objects.create_user(
            username='existing-google-user',
            email=self.claims['email'],
            password='Password123!',
            is_active=True,
            is_email_verified=False,
        )

        response = self.client.post('/api/users/google-auth/', {
            'credential': 'valid-google-token',
            'intent': 'login',
        }, format='json')

        self.assertEqual(response.status_code, 200, response.data)
        self.assertFalse(response.data['created'])
        user.refresh_from_db()
        self.assertTrue(user.is_email_verified)

    @override_settings(GOOGLE_OAUTH_CLIENT_ID='test-client-id')
    @patch('users.views.id_token.verify_oauth2_token')
    def test_google_login_does_not_create_new_account_without_registration_intent(self, verify_token):
        verify_token.return_value = self.claims

        response = self.client.post('/api/users/google-auth/', {
            'credential': 'valid-google-token',
            'intent': 'login',
        }, format='json')

        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.data['code'], 'google_account_not_found')

    @override_settings(GOOGLE_OAUTH_CLIENT_ID='test-client-id')
    @patch('users.views.id_token.verify_oauth2_token')
    def test_google_auth_rejects_unverified_email(self, verify_token):
        verify_token.return_value = {**self.claims, 'email_verified': False}

        response = self.client.post('/api/users/google-auth/', {
            'credential': 'valid-google-token',
            'intent': 'register',
            'accepted_terms': True,
        }, format='json')

        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.data['code'], 'unverified_google_email')


class LogoutViewTests(TestCase):
    def test_logout_clears_auth_cookies_without_an_active_access_token(self):
        client = APIClient()
        client.cookies['access'] = 'expired-access-token'
        client.cookies['refresh'] = 'stale-refresh-token'

        response = client.post('/api/users/logout/', {}, format='json')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.cookies['access']['max-age'], 0)
        self.assertEqual(response.cookies['refresh']['max-age'], 0)


class WithdrawalRulesTests(TestCase):
    def setUp(self):
        self.User = get_user_model()
        self.user = self.User.objects.create_user(
            username='withdrawaluser',
            email='withdrawal@example.com',
            password='Password123!',
            is_email_verified=False,
            has_financial_activation=True,
        )
        self.user.earned_boost = 601
        self.user.boost_balance = 601
        self.user.weekly_limit = 600
        self.user.save()
        self.user.user_plan.weekly_withdrawal_limit = 600
        self.user.user_plan.save(update_fields=['weekly_withdrawal_limit'])
        self.client = APIClient()
        self.client.force_authenticate(self.user)
        self.withdrawal_data = {
            'boost_amount': 100,
            'wallet_address': '0x' + ('1' * 40),
            'network': 'polygon',
        }

    def add_referrals(self, count):
        for index in range(count):
            referred_user = self.User.objects.create_user(
                username=f'withdrawalref{index}',
                email=f'withdrawalref{index}@example.com',
                password='Password123!',
            )
            ReferralSystem.objects.create(user=referred_user, referred_by=self.user)

    def test_withdrawal_requires_more_than_600_earned_rise(self):
        self.user.earned_boost = 600
        self.user.save(update_fields=['earned_boost'])

        response = self.client.post('/api/users/withdraw/', self.withdrawal_data, format='json')

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data['code'], 'minimum_earned_balance')

    def test_weekly_withdrawal_limit_is_600_for_every_plan(self):
        for plan_name, _ in UserPlan.PLAN_CHOICES:
            self.user.user_plan.plan_name = plan_name
            self.user.user_plan.weekly_withdrawal_limit = 1500
            self.assertEqual(self.user.weekly_withdrawal_cap, 600)

    def test_withdrawal_cannot_exceed_600_rise_per_week(self):
        self.add_referrals(10)
        self.user.earned_boost = 1000
        self.user.boost_balance = 1000
        self.user.save(update_fields=['earned_boost', 'boost_balance'])
        self.withdrawal_data['boost_amount'] = 601

        response = self.client.post('/api/users/withdraw/', self.withdrawal_data, format='json')

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data['code'], 'weekly_limit_exceeded')

    def test_withdrawal_of_600_rise_is_allowed(self):
        self.add_referrals(10)
        self.user.earned_boost = 1000
        self.user.boost_balance = 1000
        self.user.save(update_fields=['earned_boost', 'boost_balance'])
        self.withdrawal_data['boost_amount'] = 600

        def complete_withdrawal(transaction):
            transaction.usdt_amount = transaction.convert_boost_to_usdt()
            transaction.tx_hash = '0x' + ('c' * 64)
            transaction.tx_status = 'pending_blockchain'
            return True

        with patch.object(Transaction, 'complete_withdrawal', complete_withdrawal), patch('users.views.Thread'):
            response = self.client.post('/api/users/withdraw/', self.withdrawal_data, format='json')

        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['withdrawn_boost'], 600)
        self.assertEqual(response.data['received_usdt'], 1.5)

    def test_weekly_withdrawal_total_resets_at_the_start_of_a_new_week(self):
        old_withdrawal = Transaction.objects.create(
            user=self.user,
            transaction_type='withdrawal',
            boost_amount=100,
            tx_status='confirmed',
        )
        old_withdrawal.created_at = timezone.now() - timedelta(days=7)
        old_withdrawal.save(update_fields=['created_at'])
        self.user.current_week_withdrawn = 100
        self.user.save(update_fields=['current_week_withdrawn'])

        self.assertEqual(self.user.current_week_withdrawal_total, 0)
        self.assertTrue(self.user.can_withdraw)

    def test_withdrawal_requires_ten_new_referrals_after_last_withdrawal(self):
        self.add_referrals(10)
        Transaction.objects.create(
            user=self.user,
            transaction_type='withdrawal',
            boost_amount=100,
            tx_hash='0x' + ('a' * 64),
            tx_status='pending_blockchain',
        )

        response = self.client.post('/api/users/withdraw/', self.withdrawal_data, format='json')

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data['code'], 'insufficient_new_referrals')

    def test_withdrawal_does_not_require_verified_email_and_uses_updated_conversion(self):
        self.add_referrals(10)

        def complete_withdrawal(transaction):
            transaction.usdt_amount = transaction.convert_boost_to_usdt()
            transaction.tx_hash = '0x' + ('b' * 64)
            transaction.tx_status = 'pending_blockchain'
            return True

        with patch.object(Transaction, 'complete_withdrawal', complete_withdrawal), patch('users.views.Thread'):
            response = self.client.post('/api/users/withdraw/', self.withdrawal_data, format='json')

        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['received_usdt'], 0.25)
        self.assertFalse(self.user.is_email_verified)

    def test_conversion_is_400_rise_per_usdt(self):
        transaction = Transaction(boost_amount=100)

        self.assertEqual(transaction.convert_boost_to_usdt(), 0.25)

    def test_paid_plan_activation_is_paused_until_backend_payment_verification(self):
        response = self.client.post(
            '/api/users/activate-plan/',
            {'plan': 'Max'},
            format='json',
        )

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.data['code'], 'payment_verification_required')
        self.assertEqual(self.user.user_plan.plan_name, 'Free')


class RegisterReferralTests(TestCase):
    def test_registration_link_records_the_referrer(self):
        User = get_user_model()
        referrer = User.objects.create_user(
            username='registration-referrer',
            email='registration-referrer@example.com',
            password='Password123!',
        )
        referral_system = ReferralSystem.objects.create(user=referrer)
        client = APIClient()

        response = client.post('/api/users/register/', {
            'first_name': 'New',
            'last_name': 'Member',
            'email': 'new-member@example.com',
            'password': 'Password123!',
            'password2': 'Password123!',
            'accepted_terms': True,
            'referral_code': referral_system.referral_code,
        }, format='json')

        self.assertEqual(response.status_code, 201)
        referred_user = User.objects.get(email='new-member@example.com')
        self.assertEqual(referred_user.referral_system.referred_by, referrer)
        referral_system.refresh_from_db()
        self.assertEqual(referral_system.referral_count, 1)


class PaidPlanAccessTests(TestCase):
    def setUp(self):
        self.User = get_user_model()
        self.user = self.User.objects.create_user(
            username='robertocarlosvaldes4',
            email='paid-plan-exempt@example.com',
            password='Password123!',
        )
        self.user.paid_plan_access_exempt = True
        self.user.save(update_fields=['paid_plan_access_exempt'])
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def test_only_the_exempt_account_can_activate_a_paid_plan_without_payment(self):
        response = self.client.post(
            '/api/users/activate-plan/',
            {'plan': 'Max'},
            format='json',
        )

        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['user']['plan_name'], 'Max')
        self.assertTrue(response.data['user']['can_access_paid_plans'])
        self.assertFalse(Transaction.objects.filter(user=self.user).exists())

    def test_superusers_do_not_receive_the_paid_plan_exemption(self):
        admin = self.User.objects.create_superuser(
            username='paid-plan-admin',
            email='paid-plan-admin@example.com',
            password='Password123!',
        )
        admin.paid_plan_access_exempt = True
        admin.save(update_fields=['paid_plan_access_exempt'])
        self.client.force_authenticate(admin)

        response = self.client.post(
            '/api/users/activate-plan/',
            {'plan': 'Pro'},
            format='json',
        )

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.data['code'], 'payment_verification_required')

        staff_user = self.User.objects.create_user(
            username='paid-plan-staff',
            email='paid-plan-staff@example.com',
            password='Password123!',
            is_staff=True,
        )
        staff_user.paid_plan_access_exempt = True
        staff_user.save(update_fields=['paid_plan_access_exempt'])
        self.client.force_authenticate(staff_user)

        response = self.client.post(
            '/api/users/activate-plan/',
            {'plan': 'Pro'},
            format='json',
        )

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.data['code'], 'payment_verification_required')


class PlanPaymentInvoiceTests(TestCase):
    def setUp(self):
        self.User = get_user_model()
        self.user = self.User.objects.create_user(
            username='plan-payment-user',
            email='plan-payment-user@example.com',
            password='Password123!',
            wallet_address='0x' + ('1' * 40),
            is_wallet_verified=True,
        )
        self.client = APIClient()
        self.client.force_authenticate(self.user)
        self.tron_client = Tron()
        self.token_address = self.tron_client.to_base58check_address('41' + ('2' * 40))
        self.recipient_address = self.tron_client.to_base58check_address('41' + ('3' * 40))
        self.payer_address = self.tron_client.to_base58check_address('41' + ('4' * 40))
        self.plan = PlanDefinition.objects.filter(name='Starter').first()
        if self.plan:
            self.plan.price = 7
            self.plan.is_free = False
            self.plan.is_active = True
            self.plan.save()
        else:
            self.plan = PlanDefinition.objects.create(
                name='Starter',
                slug='starter-payment-test',
                price=7,
                is_free=False,
                is_active=True,
            )

    def test_deposit_invoice_does_not_require_wallet_verification(self):
        self.user.is_wallet_verified = False
        self.user.save(update_fields=['is_wallet_verified'])
        tron_client = SimpleNamespace(get_latest_block_number=lambda: 12345)
        with (
            patch(
                'users.views.get_tron_payment_client',
                return_value=(
                    tron_client,
                    self.token_address,
                    self.recipient_address,
                ),
            ),
        ):
            response = self.client.post(
                '/api/users/plan-payment-invoices/',
                {
                    'plan': 'Starter',
                    'payment_method': 'deposit',
                },
                format='json',
            )

        self.assertEqual(response.status_code, 201, response.data)
        invoice = PlanPaymentInvoice.objects.get(pk=response.data['id'])
        self.assertEqual(invoice.usdt_amount, self.plan.price)
        self.assertEqual(invoice.payer_address, '')
        self.assertEqual(invoice.recipient_address, self.recipient_address)
        self.assertEqual(invoice.last_scanned_block, 12345)
        self.assertEqual(response.data['network'], 'tron')

    def test_deposit_invoice_requires_screenshot_before_hash_verification(self):
        invoice = PlanPaymentInvoice.objects.create(
            user=self.user,
            plan_name='Starter',
            usdt_amount=7,
            payer_address='',
            recipient_address=self.recipient_address,
            start_block=1,
            last_scanned_block=1,
        )

        with self.assertRaisesMessage(
            InvalidPaymentTransaction,
            'Adjunta la captura del comprobante antes de verificar el pago.',
        ):
            submit_plan_payment_transaction(invoice, 'b' * 64)

    def test_transaction_hash_verifies_sender_and_activates_without_wallet_preverification(self):
        self.user.is_wallet_verified = False
        self.user.save(update_fields=['is_wallet_verified'])
        invoice = PlanPaymentInvoice.objects.create(
            user=self.user,
            plan_name='Starter',
            usdt_amount=7,
            payer_address='',
            recipient_address=self.recipient_address,
            start_block=1,
            last_scanned_block=1,
        )
        invoice.payment_screenshot.name = 'plan_payment_receipts/payment-proof.png'
        invoice.save(update_fields=['payment_screenshot'])

        def address_topic(address):
            return bytes.fromhex(
                self.tron_client.to_hex_address(address)[-40:].rjust(64, '0')
            )

        transfer_log = {
            'address': self.tron_client.to_hex_address(self.token_address),
            'topics': [
                bytes.fromhex(TRANSFER_TOPIC),
                address_topic(self.payer_address),
                address_topic(invoice.recipient_address),
            ],
            'data': (7 * 10**6).to_bytes(32, 'big'),
        }
        receipt = {
            'receipt': {'result': 'SUCCESS'},
            'result': 'SUCCESS',
            'blockNumber': 100,
            'log': [transfer_log],
        }
        tron_client = SimpleNamespace(
            get_latest_block_number=lambda: 120,
            get_transaction_info=lambda _tx_hash: receipt,
            to_hex_address=self.tron_client.to_hex_address,
            to_base58check_address=self.tron_client.to_base58check_address,
        )
        transaction_hash = 'b' * 64

        with patch(
            'users.plan_payments.get_tron_payment_client',
            return_value=(tron_client, self.token_address, invoice.recipient_address),
        ):
            confirmed_invoice = submit_plan_payment_transaction(invoice, transaction_hash)

        self.assertEqual(confirmed_invoice.status, 'confirmed')
        self.assertEqual(confirmed_invoice.payer_address, self.payer_address)
        self.assertEqual(
            UserPlan.objects.get(user=self.user).plan_name,
            'Starter',
        )
        self.assertTrue(
            Transaction.objects.filter(
                user=self.user,
                tx_hash=transaction_hash,
                status='completed',
                blockchain_network='tron',
            ).exists()
        )

    def test_transfer_log_must_match_wallets_and_exact_usdt_amount(self):
        tron_client = self.tron_client
        invoice = PlanPaymentInvoice(
            payer_address=self.payer_address,
            recipient_address=self.recipient_address,
            usdt_amount='7.00',
        )

        def address_topic(address):
            return bytes.fromhex(tron_client.to_hex_address(address)[-40:].rjust(64, '0'))

        log = {
            'address': tron_client.to_hex_address(self.token_address),
            'topics': [
                bytes.fromhex(TRANSFER_TOPIC),
                address_topic(invoice.payer_address),
                address_topic(invoice.recipient_address),
            ],
            'data': (7 * 10**6).to_bytes(32, 'big'),
        }

        self.assertTrue(_log_matches_invoice(log, invoice, self.token_address, tron_client))
        log['data'] = (6 * 10**6).to_bytes(32, 'big')
        self.assertFalse(_log_matches_invoice(log, invoice, self.token_address, tron_client))
        invoice.payer_address = ''
        log['data'] = (7 * 10**6).to_bytes(32, 'big')
        self.assertTrue(_log_matches_invoice(log, invoice, self.token_address, tron_client))

    def test_payment_stays_pending_until_minimum_tron_confirmations(self):
        invoice = PlanPaymentInvoice.objects.create(
            user=self.user,
            plan_name='Starter',
            usdt_amount=7,
            payer_address='',
            recipient_address=self.recipient_address,
            start_block=1,
            last_scanned_block=1,
            submitted_tx_hash='c' * 64,
        )
        invoice.payment_screenshot.name = 'plan_payment_receipts/payment-proof.png'
        invoice.save(update_fields=['payment_screenshot'])
        payer_topic = bytes.fromhex(
            self.tron_client.to_hex_address(self.payer_address)[-40:].rjust(64, '0')
        )
        recipient_topic = bytes.fromhex(
            self.tron_client.to_hex_address(self.recipient_address)[-40:].rjust(64, '0')
        )
        receipt = {
            'receipt': {'result': 'SUCCESS'},
            'blockNumber': 100,
            'log': [{
                'address': self.tron_client.to_hex_address(self.token_address),
                'topics': [bytes.fromhex(TRANSFER_TOPIC), payer_topic, recipient_topic],
                'data': (7 * 10**6).to_bytes(32, 'big'),
            }],
        }
        tron_client = SimpleNamespace(
            get_latest_block_number=lambda: 110,
            get_transaction_info=lambda _tx_hash: receipt,
            to_hex_address=self.tron_client.to_hex_address,
            to_base58check_address=self.tron_client.to_base58check_address,
        )

        with patch(
            'users.plan_payments.get_tron_payment_client',
            return_value=(tron_client, self.token_address, self.recipient_address),
        ):
            updated_invoice = check_plan_payment(invoice)

        self.assertEqual(updated_invoice.status, 'pending')
        self.assertFalse(Transaction.objects.filter(tx_hash=invoice.submitted_tx_hash).exists())
        self.assertEqual(UserPlan.objects.get(user=self.user).plan_name, 'Free')

        invoice.start_block = 100
        invoice.save(update_fields=['start_block'])
        with patch(
            'users.plan_payments.get_tron_payment_client',
            return_value=(tron_client, self.token_address, self.recipient_address),
        ), self.assertRaisesMessage(
            InvalidPaymentTransaction,
            'La transacción ocurrió antes de crear esta factura.',
        ):
            check_plan_payment(invoice)

    def test_confirmed_transaction_cannot_be_reused_by_another_invoice(self):
        second_user = self.User.objects.create_user(
            username='plan-payment-user-2',
            email='plan-payment-user-2@example.com',
            password='Password123!',
        )
        shared_hash = 'a' * 64
        invoice_one = PlanPaymentInvoice.objects.create(
            user=self.user,
            plan_name='Starter',
            usdt_amount=7,
            payer_address=self.payer_address,
            recipient_address=self.recipient_address,
            start_block=1,
            last_scanned_block=1,
        )
        invoice_two = PlanPaymentInvoice.objects.create(
            user=second_user,
            plan_name='Starter',
            usdt_amount=7,
            payer_address=self.payer_address,
            recipient_address=self.recipient_address,
            start_block=1,
            last_scanned_block=1,
        )

        _activate_paid_plan(invoice_one, shared_hash, self.payer_address)

        with self.assertRaises(InvalidPaymentTransaction):
            _activate_paid_plan(invoice_two, shared_hash, self.payer_address)

        invoice_two.refresh_from_db()
        self.assertEqual(invoice_two.status, 'pending')
        self.assertEqual(second_user.user_plan.plan_name, 'Free')

    def test_screenshot_is_uploaded_and_only_available_to_admin(self):
        invoice = PlanPaymentInvoice.objects.create(
            user=self.user,
            plan_name='Starter',
            usdt_amount=7,
            payer_address=self.payer_address,
            recipient_address=self.recipient_address,
            start_block=1,
            last_scanned_block=1,
        )
        image_buffer = BytesIO()
        Image.new('RGB', (2, 2), color='white').save(image_buffer, format='PNG')
        image = SimpleUploadedFile(
            'payment-proof.png',
            image_buffer.getvalue(),
            content_type='image/png',
        )

        response = self.client.post(
            f'/api/users/plan-payment-invoices/{invoice.pk}/receipt/',
            {'screenshot': image},
            format='multipart',
        )

        self.assertEqual(response.status_code, 200, response.data)
        self.assertTrue(response.data['has_receipt'])
        invoice.refresh_from_db()
        self.addCleanup(
            invoice.payment_screenshot.storage.delete,
            invoice.payment_screenshot.name,
        )

        admin_user = self.User.objects.create_superuser(
            username='plan-payment-admin',
            email='plan-payment-admin@example.com',
            password='Password123!',
        )
        admin_client = APIClient()
        admin_client.force_login(admin_user)
        admin_response = admin_client.get(
            f'/admin/users/planpaymentinvoice/{invoice.pk}/receipt/'
        )

        self.assertEqual(admin_response.status_code, 200)
        self.assertEqual(admin_response['Content-Type'], 'image/png')
        self.assertEqual(
            self.client.get(
                f'/admin/users/planpaymentinvoice/{invoice.pk}/receipt/'
            ).status_code,
            302,
        )
        self.assertEqual(
            self.client.get(f'/media/{invoice.payment_screenshot.name}').status_code,
            404,
        )
        admin_response.close()

        other_user = self.User.objects.create_user(
            username='plan-payment-other',
            email='plan-payment-other@example.com',
            password='Password123!',
        )
        other_client = APIClient()
        other_client.force_authenticate(other_user)
        private_response = other_client.post(
            f'/api/users/plan-payment-invoices/{invoice.pk}/receipt/'
        )
        self.assertEqual(private_response.status_code, 404)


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
