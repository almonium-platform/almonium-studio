from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('catalog', '0120_ledger_by_date'),
    ]

    operations = [
        migrations.CreateModel(
            name='PlanOrApi',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('scope', models.CharField(max_length=80, unique=True)),
                ('via', models.CharField(choices=[('plan', 'Plan'), ('api', 'API')], max_length=4)),
            ],
            options={
                'abstract': False,
            },
        ),
    ]
