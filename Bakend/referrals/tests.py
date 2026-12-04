from django.test import TestCase
from django.contrib.auth import get_user_model
from referrals.models import ReferralSystem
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
