from django.db import migrations


def restrict_plan_task_types(apps, schema_editor):
    PlanDefinition = apps.get_model('plan', 'PlanDefinition')
    PlanDefinition.objects.using(schema_editor.connection.alias).all().update(
        task_types='video\nsurvey',
    )


class Migration(migrations.Migration):

    dependencies = [
        ('plan', '0008_uniform_weekly_withdrawal_limit'),
    ]

    operations = [
        migrations.RunPython(restrict_plan_task_types, migrations.RunPython.noop),
    ]
