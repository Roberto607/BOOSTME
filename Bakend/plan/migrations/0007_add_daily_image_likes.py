from django.db import migrations


def add_image_likes_to_active_plans(apps, schema_editor):
    PlanDefinition = apps.get_model('plan', 'PlanDefinition')
    for plan in PlanDefinition.objects.filter(is_active=True).iterator():
        task_types = [
            line.strip()
            for line in (plan.task_types or '').splitlines()
            if line.strip()
        ]
        if 'like' not in task_types:
            plan.task_types = '\n'.join(['like'] + task_types)
            plan.save(update_fields=['task_types'])


def remove_image_likes_from_active_plans(apps, schema_editor):
    PlanDefinition = apps.get_model('plan', 'PlanDefinition')
    for plan in PlanDefinition.objects.filter(is_active=True).iterator():
        task_types = [
            line.strip()
            for line in (plan.task_types or '').splitlines()
            if line.strip() and line.strip() != 'like'
        ]
        plan.task_types = '\n'.join(task_types)
        plan.save(update_fields=['task_types'])


class Migration(migrations.Migration):

    dependencies = [
        ('plan', '0006_monthly_plan_tiers'),
    ]

    operations = [
        migrations.RunPython(
            add_image_likes_to_active_plans,
            remove_image_likes_from_active_plans,
        ),
    ]
