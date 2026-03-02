"""Initial migration — creates ExtractionJob and ExtractedRecord tables."""
from django.db import migrations, models
import django.db.models.deletion
import uuid


class Migration(migrations.Migration):

    initial = True

    dependencies = []

    operations = [
        migrations.CreateModel(
            name='ExtractionJob',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('status', models.CharField(
                    choices=[
                        ('pending', 'Pending'), ('running', 'Running'),
                        ('completed', 'Completed'), ('failed', 'Failed'), ('cancelled', 'Cancelled'),
                    ],
                    db_index=True, default='pending', max_length=20,
                )),
                ('api_token', models.CharField(max_length=512)),
                ('token_hint', models.CharField(blank=True, max_length=8)),
                ('created_at', models.DateTimeField(auto_now_add=True, db_index=True)),
                ('started_at', models.DateTimeField(blank=True, null=True)),
                ('completed_at', models.DateTimeField(blank=True, null=True)),
                ('record_count', models.PositiveIntegerField(default=0)),
                ('progress', models.PositiveSmallIntegerField(default=0)),
                ('error_message', models.TextField(blank=True)),
            ],
            options={'ordering': ['-created_at']},
        ),
        migrations.CreateModel(
            name='ExtractedRecord',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('job', models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name='records', to='extraction.extractionjob',
                )),
                ('id_from_service', models.CharField(db_index=True, max_length=255)),
                ('email', models.EmailField(blank=True)),
                ('first_name', models.CharField(blank=True, max_length=255)),
                ('last_name', models.CharField(blank=True, max_length=255)),
                ('raw_data', models.JSONField(default=dict)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
            ],
            options={'ordering': ['created_at']},
        ),
        migrations.AddIndex(
            model_name='extractionjob',
            index=models.Index(fields=['status', 'created_at'], name='extraction__status_created_idx'),
        ),
        migrations.AddIndex(
            model_name='extractedrecord',
            index=models.Index(fields=['job', 'id_from_service'], name='extraction__record_job_idx'),
        ),
    ]
