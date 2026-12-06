from django.db import migrations, models


def forwards_map_statuses(apps, schema_editor):
    Appointment = apps.get_model('appointments', 'Appointment')
    Quotation = apps.get_model('quotations', 'Quotation')

    # Old workflow statuses ? new set
    Appointment.objects.filter(status='in_progress').update(status='scheduled')

    completed_ids = list(
        Appointment.objects.filter(status='completed').values_list('id', flat=True)
    )
    quoted_ids = set(
        Quotation.objects.filter(appointment_id__in=completed_ids)
        .exclude(appointment_id=None)
        .values_list('appointment_id', flat=True)
    )
    Appointment.objects.filter(id__in=quoted_ids, status='completed').update(status='quoted')
    Appointment.objects.filter(status='completed').exclude(id__in=quoted_ids).update(
        status='scheduled'
    )


def backwards_map_statuses(apps, schema_editor):
    Appointment = apps.get_model('appointments', 'Appointment')
    Appointment.objects.filter(status='quoted').update(status='completed')


class Migration(migrations.Migration):

    dependencies = [
        ('appointments', '0001_initial'),
        ('quotations', '0003_remove_quotation_quotations_custome_bf8f6b_idx_and_more'),
    ]

    operations = [
        migrations.RunPython(forwards_map_statuses, backwards_map_statuses),
        migrations.AlterField(
            model_name='appointment',
            name='status',
            field=models.CharField(
                choices=[
                    ('pending', 'Pending'),
                    ('scheduled', 'Scheduled'),
                    ('rescheduled', 'Rescheduled'),
                    ('cancelled', 'Cancelled'),
                    ('quoted', 'Quoted'),
                ],
                default='pending',
                max_length=20,
            ),
        ),
    ]
