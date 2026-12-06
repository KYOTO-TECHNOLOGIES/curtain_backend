from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("quotations", "0003_remove_quotation_quotations_custome_bf8f6b_idx_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="surfacespec",
            name="selected_charge_ids",
            field=models.JSONField(blank=True, default=list),
        ),
    ]
