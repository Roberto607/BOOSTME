from django.db import migrations, models


PLAN_WITHDRAWAL_LIMITS = {
    'Free': '5.00',
    'Starter': '50.00',
    'Pro': '200.00',
    'Elite': '1000.00',
    'Max': '1500.00',
}


def set_uniform_weekly_limit(apps, schema_editor):
    PlanDefinition = apps.get_model('plan', 'PlanDefinition')
    PlanDefinition.objects.using(schema_editor.connection.alias).all().update(
        weekly_withdrawal_limit=600,
    )


def restore_plan_weekly_limits(apps, schema_editor):
    PlanDefinition = apps.get_model('plan', 'PlanDefinition')
    for plan_name, limit in PLAN_WITHDRAWAL_LIMITS.items():
        PlanDefinition.objects.using(schema_editor.connection.alias).filter(
            name=plan_name,
        ).update(weekly_withdrawal_limit=limit)


class Migration(migrations.Migration):

    dependencies = [
        ('plan', '0007_add_daily_image_likes'),
    ]

    operations = [
        migrations.AlterField(
            model_name='plandefinition',
            name='weekly_withdrawal_limit',
            field=models.DecimalField(decimal_places=2, default=600, max_digits=12),
        ),
        migrations.RunPython(set_uniform_weekly_limit, restore_plan_weekly_limits),
    ]
