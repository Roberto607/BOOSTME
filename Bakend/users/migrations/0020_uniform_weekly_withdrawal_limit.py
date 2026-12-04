from decimal import Decimal

from django.db import migrations, models


PLAN_WITHDRAWAL_LIMITS = {
    'Free': Decimal('5.00'),
    'Starter': Decimal('50.00'),
    'Pro': Decimal('200.00'),
    'Elite': Decimal('1000.00'),
    'Max': Decimal('1500.00'),
}


def set_uniform_weekly_limit(apps, schema_editor):
    UserPlan = apps.get_model('users', 'UserPlan')
    UserPlan.objects.using(schema_editor.connection.alias).all().update(
        weekly_withdrawal_limit=Decimal('600.00'),
    )


def restore_plan_weekly_limits(apps, schema_editor):
    UserPlan = apps.get_model('users', 'UserPlan')
    for plan_name, limit in PLAN_WITHDRAWAL_LIMITS.items():
        UserPlan.objects.using(schema_editor.connection.alias).filter(
            plan_name=plan_name,
        ).update(weekly_withdrawal_limit=limit)


class Migration(migrations.Migration):

    dependencies = [
        ('plan', '0008_uniform_weekly_withdrawal_limit'),
        ('users', '0019_user_paid_plan_access_exempt'),
    ]

    operations = [
        migrations.AlterField(
            model_name='userplan',
            name='weekly_withdrawal_limit',
            field=models.DecimalField(
                decimal_places=2,
                default=Decimal('600.00'),
                max_digits=12,
            ),
        ),
        migrations.AlterField(
            model_name='user',
            name='weekly_limit',
            field=models.DecimalField(
                decimal_places=2,
                default=Decimal('600.00'),
                max_digits=12,
            ),
        ),
        migrations.RunPython(set_uniform_weekly_limit, restore_plan_weekly_limits),
    ]
