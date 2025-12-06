from django.db import migrations

class Migration(migrations.Migration):

    dependencies = [
        ('attendance_app', '<<ULTIMA_MIGRACION>>'),
    ]

    operations = [
        migrations.AlterUniqueTogether(
            name='attendancerecord',
            unique_together={('student', 'date', 'course')},
        ),
    ]
