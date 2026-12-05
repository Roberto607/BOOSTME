from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from users.models import UserPlan
from django.utils import timezone
from .models import PlanDefinition


class PlanDefinitionTests(TestCase):
    def test_plan_definition_can_be_created_with_admin_like_fields(self):
        plan, _ = PlanDefinition.objects.update_or_create(
            name='Starter',
            defaults={
                'slug': 'starter',
                'price': 50,
                'is_free': False,
                'recommended': True,
                'description': 'Plan de crecimiento',
                'features': 'Más tareas\nBonos mejorados',
                'daily_tasks': 15,
                'bonus_percentage': 10,
                'weekly_withdrawal_limit': 10,
                'min_referrals': 5,
                'commission_percentage': 10,
                'is_active': True,
            },
        )

        self.assertEqual(plan.name, 'Starter')
        self.assertEqual(plan.daily_tasks, 15)
        self.assertTrue(plan.recommended)

    def test_monthly_plan_catalog_has_the_requested_prices_and_task_quotas(self):
        expected = {
            'Starter': ('7.00', 5),
            'Pro': ('16.99', 8),
            'Elite': ('23.99', 12),
            'Max': ('30.99', 16),
        }

        for name, (price, daily_tasks) in expected.items():
            plan = PlanDefinition.objects.get(name=name)
            self.assertEqual(str(plan.price), price)
            self.assertEqual(plan.daily_tasks, daily_tasks)
            self.assertIn('Vigencia de 30 días', plan.features)
            self.assertEqual(
                set(plan.task_types.splitlines()),
                {'video', 'survey'},
            )

        free_plan = PlanDefinition.objects.get(name='Free')
        self.assertEqual(set(free_plan.task_types.splitlines()), {'video', 'survey'})
        self.assertEqual(
            PlanDefinition.objects.get(name='Max').weekly_withdrawal_limit,
            600,
        )

    def test_plans_only_offer_video_and_survey_task_types_in_admin(self):
        self.assertEqual(
            PlanDefinition.TASK_TYPE_CHOICES,
            [('video', 'Ver Video'), ('survey', 'Encuesta')],
        )

    def test_max_plan_activation_sets_the_monthly_task_quota_and_price(self):
        User = get_user_model()
        user = User.objects.create_user(
            username='maxplanuser',
            email='maxplan@example.com',
            password='Password123!',
        )
        user_plan = user.user_plan
        user_plan.plan_name = 'Max'
        user_plan.is_active = True
        user_plan.activate_plan()
        user.refresh_from_db()
        user_plan.refresh_from_db()

        self.assertEqual(user_plan.daily_tasks, 16)
        self.assertEqual(str(user_plan.price), '30.99')
        self.assertEqual(user_plan.weekly_withdrawal_limit, 600)
        self.assertEqual(user.plan_name, 'Max')
        self.assertGreater(user.plan_expiry_date, timezone.now())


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
