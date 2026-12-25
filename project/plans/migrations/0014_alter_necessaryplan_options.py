from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("plans", "0013_alter_dayplan_month_alter_dayplan_price_and_more"),
    ]

    operations = [
        migrations.AlterModelOptions(
            name="necessaryplan",
            options={"ordering": ["year", "expense_type", "title", "month"]},
        ),
    ]
