from django.db import migrations


MIN_REFERRALS_BY_PLAN = {
    'Free': 7,
    'Starter': 5,
    'Pro': 3,
    'Elite': 0,
    'Max': 0,
}


def set_referral_thresholds(apps, schema_editor):
    PlanDefinition = apps.get_model('plan', 'PlanDefinition')
    for plan_name, minimum in MIN_REFERRALS_BY_PLAN.items():
        PlanDefinition.objects.filter(name=plan_name).update(min_referrals=minimum)


def restore_referral_thresholds(apps, schema_editor):
    PlanDefinition = apps.get_model('plan', 'PlanDefinition')
    PlanDefinition.objects.filter(name__in=MIN_REFERRALS_BY_PLAN).update(min_referrals=10)


class Migration(migrations.Migration):

    dependencies = [
        ('plan', '0009_video_and_survey_tasks_only'),
    ]

    operations = [
        migrations.RunPython(set_referral_thresholds, restore_referral_thresholds),
    ]
