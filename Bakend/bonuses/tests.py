from django.test import TestCase
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from users.models import AdminNotification
from .models import BonusType, UserBonus


class BonusTypesApiTests(TestCase):
    def test_bonus_types_are_accessible_without_authentication(self):
        BonusType.objects.create(
            name='Bono de prueba',
            description='Disponible para todos',
            bonus_type='tasks',
            value='15.00',
            requirement_value=10,
            is_active=True,
        )

        client = APIClient()
        response = client.get('/api/bonuses/bonus-types/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()), 1)
        self.assertEqual(response.json()[0]['name'], 'Bono de prueba')

    def test_claiming_bonus_creates_admin_notification(self):
        user = get_user_model().objects.create_user(
            username='bonususer',
            email='bonususer@example.com',
            password='Password123!',
        )
        bonus_type = BonusType.objects.create(
            name='Bono de prueba',
            description='Disponible para todos',
            bonus_type='tasks',
            value='15.00',
            requirement_value=10,
            is_active=True,
        )
        bonus = UserBonus.objects.create(
            user=user,
            bonus_type=bonus_type,
            amount='15.00',
        )

        bonus.status = 'claimed'
        bonus.save(update_fields=['status'])

        notification = AdminNotification.objects.get(
            event_type='bonus_claimed',
            user=user,
        )
        self.assertIn(bonus_type.name, notification.message)

    def test_selecting_bonus_creates_admin_notification(self):
        user = get_user_model().objects.create_user(
            username='bonusselector',
            email='bonusselector@example.com',
            password='Password123!',
        )
        bonus_type = BonusType.objects.create(
            name='Bono seleccionado',
            description='Disponible para todos',
            bonus_type='tasks',
            value='15.00',
            requirement_value=10,
            is_active=True,
        )
        client = APIClient()
        client.force_authenticate(user=user)

        response = client.post(
            '/api/bonuses/user-bonuses/select_bonus/',
            {'bonus_id': bonus_type.id},
            format='json',
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(
            AdminNotification.objects.filter(
                event_type='bonus_selected',
                user=user,
            ).exists()
        )
