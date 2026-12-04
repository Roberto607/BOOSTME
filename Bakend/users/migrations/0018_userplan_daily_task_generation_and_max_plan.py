from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('users', '0017_user_terms_accepted_at_user_terms_version'),
    ]

    operations = [
        migrations.AddField(
            model_name='userplan',
            name='daily_tasks_generated_on',
            field=models.DateField(blank=True, null=True),
        ),
        migrations.AlterField(
            model_name='userplan',
            name='plan_name',
            field=models.CharField(
                choices=[
                    ('Free', 'Free'),
                    ('Starter', 'Starter'),
                    ('Pro', 'Pro'),
                    ('Elite', 'Elite'),
                    ('Max', 'Max'),
                ],
                max_length=50,
            ),
        ),
    ]
