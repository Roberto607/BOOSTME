from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from users.models import UserPlan
from .models import PlanDefinition


class PlanDefinitionTests(TestCase):
    def test_plan_definition_can_be_created_with_admin_like_fields(self):
        plan = PlanDefinition.objects.create(
            name='Starter',
            slug='starter',
            price=50,
            is_free=False,
            recommended=True,
            description='Plan de crecimiento',
            features=['Más tareas', 'Bonos mejorados'],
            daily_tasks=15,
            bonus_percentage=10,
            weekly_withdrawal_limit=10,
            min_referrals=5,
            commission_percentage=10,
            is_active=True,
        )

        self.assertEqual(plan.name, 'Starter')
        self.assertEqual(plan.daily_tasks, 15)
        self.assertTrue(plan.recommended)


class UserPlanAdminDashboardTests(TestCase):
    def test_user_plan_admin_renders_dashboard_and_database_counts(self):
        User = get_user_model()
        admin_user = User.objects.create_superuser(
            username='planadmin',
            email='planadmin@example.com',
            password='Password123!',
        )
        free_user = User.objects.create_user(
            username='freeplan',
            email='freeplan@example.com',
            password='Password123!',
        )
        premium_user = User.objects.create_user(
            username='premiumplan',
            email='premiumplan@example.com',
            password='Password123!',
        )
        premium_user.user_plan.plan_name = 'Pro'
        premium_user.user_plan.save(update_fields=['plan_name'])
        self.client.force_login(admin_user)

        response = self.client.get(reverse('admin:users_userplan_changelist'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Gestión de planes de usuarios')
        self.assertContains(response, 'Total de usuarios')
        self.assertEqual(response.context['plan_dashboard_stats']['users'], User.objects.count())
        self.assertEqual(
            response.context['plan_dashboard_stats']['free'],
            UserPlan.objects.filter(plan_name='Free').count(),
        )
        self.assertEqual(
            response.context['plan_dashboard_stats']['premium'],
            UserPlan.objects.exclude(plan_name='Free').count(),
        )
        self.assertEqual(
            response.context['plan_dashboard_stats']['active'],
            UserPlan.objects.filter(is_active=True).count(),
        )
