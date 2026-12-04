from django.db import migrations, models


PLANS = [
    {
        'name': 'Free',
        'slug': 'free',
        'description': 'Acceso de inicio durante 30 días.',
        'price': '0.00',
        'is_free': True,
        'recommended': False,
        'daily_tasks': 3,
        'bonus_percentage': 0,
        'weekly_withdrawal_limit': '5.00',
        'min_referrals': 10,
        'commission_percentage': 0,
        'task_types': 'video\nsurvey\nreferral\ndashboard',
        'features': '3 tareas diarias\nVideos breves\nVigencia de 30 días',
    },
    {
        'name': 'Starter',
        'slug': 'starter',
        'description': 'Plan mensual Starter con prioridad en tareas de video.',
        'price': '7.00',
        'is_free': False,
        'recommended': False,
        'daily_tasks': 5,
        'bonus_percentage': 5,
        'weekly_withdrawal_limit': '50.00',
        'min_referrals': 10,
        'commission_percentage': 10,
        'task_types': 'video\nsurvey\nreferral\nreview',
        'features': '5 tareas diarias\n3 videos al día\nVigencia de 30 días',
    },
    {
        'name': 'Pro',
        'slug': 'pro',
        'description': 'Plan mensual Pro con más tareas y videos diarios.',
        'price': '16.99',
        'is_free': False,
        'recommended': True,
        'daily_tasks': 8,
        'bonus_percentage': 10,
        'weekly_withdrawal_limit': '200.00',
        'min_referrals': 10,
        'commission_percentage': 15,
        'task_types': 'video\nsurvey\nreferral\nreview\ndashboard',
        'features': '8 tareas diarias\n5 videos al día\nVigencia de 30 días',
    },
    {
        'name': 'Elite',
        'slug': 'elite',
        'description': 'Plan mensual Elite con una alta cantidad de tareas de video.',
        'price': '23.99',
        'is_free': False,
        'recommended': False,
        'daily_tasks': 12,
        'bonus_percentage': 20,
        'weekly_withdrawal_limit': '1000.00',
        'min_referrals': 10,
        'commission_percentage': 20,
        'task_types': 'video\nsurvey\nreferral\nreview\ndashboard',
        'features': '12 tareas diarias\n8 videos al día\nVigencia de 30 días',
    },
    {
        'name': 'Max',
        'slug': 'max',
        'description': 'Plan mensual Max con el mayor volumen de tareas de video.',
        'price': '30.99',
        'is_free': False,
        'recommended': False,
        'daily_tasks': 16,
        'bonus_percentage': 25,
        'weekly_withdrawal_limit': '1500.00',
        'min_referrals': 10,
        'commission_percentage': 25,
        'task_types': 'video\nsurvey\nreferral\nreview\ndashboard',
        'features': '16 tareas diarias\n10 videos al día\nVigencia de 30 días',
    },
]


def seed_monthly_plans(apps, schema_editor):
    PlanDefinition = apps.get_model('plan', 'PlanDefinition')
    for plan in PLANS:
        PlanDefinition.objects.update_or_create(
            name=plan['name'],
            defaults=plan,
        )


class Migration(migrations.Migration):

    dependencies = [
        ('plan', '0005_plandefinition_task_types_alter_plandefinition_name'),
    ]

    operations = [
        migrations.AlterField(
            model_name='plandefinition',
            name='name',
            field=models.CharField(
                choices=[
                    ('Free', 'Free'),
                    ('Starter', 'Starter'),
                    ('Pro', 'Pro'),
                    ('Elite', 'Elite'),
                    ('Max', 'Max'),
                ],
                max_length=50,
                unique=True,
            ),
        ),
        migrations.RunPython(seed_monthly_plans, migrations.RunPython.noop),
    ]
