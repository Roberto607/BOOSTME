from decimal import Decimal
from django.test import TestCase
from django.contrib.auth import get_user_model
from plan.models import PlanDefinition
from referrals.models import ReferralEarning, ReferralSystem
from referrals.serializers import ReferralSystemSerializer
from rest_framework.test import APIClient


class ReferralSerializerTests(TestCase):
    def test_can_withdraw_is_safe_for_user_without_custom_can_withdraw(self):
        User = get_user_model()
        user = User.objects.create_user(
            username='referral-user',
            email='referral@example.com',
            password='testpass123'
        )
        referral_system = ReferralSystem.objects.create(user=user)

        serializer = ReferralSystemSerializer(referral_system)
        data = serializer.data

        self.assertIn('can_withdraw', data)
        self.assertIsInstance(data['can_withdraw'], bool)


class ReferralRegistrationTests(TestCase):
    def test_referral_signup_creates_a_referral_record_for_withdrawal_eligibility(self):
        User = get_user_model()
        referrer = User.objects.create_user(
            username='referrer-user',
            email='referrer@example.com',
            password='testpass123',
        )
        referrer_system = ReferralSystem.objects.create(user=referrer)
        client = APIClient()

        response = client.post('/api/referrals/register/', {
            'username': 'new-referred-user',
            'email': 'new-referred@example.com',
            'password': 'testpass123',
            'referral_code': referrer_system.referral_code,
        }, format='json')

        self.assertEqual(response.status_code, 201)
        referred_user = User.objects.get(username='new-referred-user')
        referral = ReferralSystem.objects.get(user=referred_user)
        self.assertEqual(referral.referred_by, referrer)


class ReferralPlanSettingsTests(TestCase):
    def setUp(self):
        self.User = get_user_model()
        self.user = self.User.objects.create_user(
            username='pro-referrer',
            email='pro-referrer@example.com',
            password='testpass123',
            plan_name='Pro',
        )
        self.referral_system = ReferralSystem.objects.create(user=self.user)
        PlanDefinition.objects.update_or_create(
            name='Pro',
            defaults={
                'slug': 'pro',
                'price': 16.99,
                'is_free': False,
                'is_active': True,
                'min_referrals': 3,
                'commission_percentage': 12,
            },
        )
        self.user.user_plan.plan_name = 'Pro'
        self.user.user_plan.is_active = True
        self.user.user_plan.activate_plan()
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def add_referred_user(self, index):
        user = self.User.objects.create_user(
            username=f'pro-referred-{index}',
            email=f'pro-referred-{index}@example.com',
            password='testpass123',
        )
        ReferralSystem.objects.create(user=user, referred_by=self.user)
        return user

    def test_stats_use_active_plan_commission_and_referral_threshold(self):
        referred_user = self.add_referred_user(1)
        self.add_referred_user(2)
        self.add_referred_user(3)
        ReferralEarning.objects.create(
            referral_system=self.referral_system,
            referred_user=referred_user,
            amount=Decimal('4000.00'),
            commission_rate=Decimal('0.12'),
        )

        response = self.client.get('/api/referrals/system/stats/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['total_referrals'], 3)
        self.assertEqual(response.data['plan_name'], 'Pro')
        self.assertEqual(response.data['min_referrals'], 3)
        self.assertEqual(Decimal(response.data['commission_rate']), Decimal('0.1200'))
        self.assertTrue(response.data['can_withdraw'])

    def test_can_withdraw_requires_referral_earnings_minimum_in_rise(self):
        self.add_referred_user(1)
        self.add_referred_user(2)
        self.add_referred_user(3)
        referred_user = self.User.objects.get(username='pro-referred-1')
        earning = ReferralEarning.objects.create(
            referral_system=self.referral_system,
            referred_user=referred_user,
            amount=Decimal('3999.99'),
            commission_rate=Decimal('0.12'),
        )

        self.assertFalse(self.referral_system.can_withdraw)

        earning.amount = Decimal('4000.00')
        earning.save(update_fields=['amount'])
        self.assertTrue(self.referral_system.can_withdraw)
