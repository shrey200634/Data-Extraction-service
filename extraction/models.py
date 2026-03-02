"""
Models for the Data Extraction Service.

ExtractionJob    – tracks the full lifecycle of an extraction job.
ExtractedRecord  – stores individual records produced by a completed job.
"""
import uuid
from django.db import models
from django.utils import timezone


class JobStatus(models.TextChoices):
    PENDING   = 'pending',   'Pending'
    RUNNING   = 'running',   'Running'
    COMPLETED = 'completed', 'Completed'
    FAILED    = 'failed',    'Failed'
    CANCELLED = 'cancelled', 'Cancelled'


class ExtractionJob(models.Model):
    """
    Represents a single data extraction job.
    Lifecycle: pending → running → completed | failed | cancelled
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    status = models.CharField(
        max_length=20,
        choices=JobStatus.choices,
        default=JobStatus.PENDING,
        db_index=True,
    )
    api_token  = models.CharField(max_length=512)
    token_hint = models.CharField(max_length=8, blank=True)

    created_at   = models.DateTimeField(auto_now_add=True, db_index=True)
    started_at   = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    record_count  = models.PositiveIntegerField(default=0)
    progress      = models.PositiveSmallIntegerField(default=0)
    error_message = models.TextField(blank=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['status', 'created_at']),
        ]

    def __str__(self):
        return f"Job {self.id} [{self.status}]"

    # ------------------------------------------------------------------ helpers
    def mark_running(self):
        self.status     = JobStatus.RUNNING
        self.started_at = timezone.now()
        self.progress   = 0
        self.save(update_fields=['status', 'started_at', 'progress'])

    def mark_completed(self, record_count: int):
        self.status       = JobStatus.COMPLETED
        self.completed_at = timezone.now()
        self.record_count = record_count
        self.progress     = 100
        self.save(update_fields=['status', 'completed_at', 'record_count', 'progress'])

    def mark_failed(self, error: str):
        self.status        = JobStatus.FAILED
        self.completed_at  = timezone.now()
        self.error_message = error
        self.save(update_fields=['status', 'completed_at', 'error_message'])

    def mark_cancelled(self):
        self.status       = JobStatus.CANCELLED
        self.completed_at = timezone.now()
        self.save(update_fields=['status', 'completed_at'])

    @property
    def duration_seconds(self):
        if self.started_at and self.completed_at:
            return round((self.completed_at - self.started_at).total_seconds(), 2)
        return None

    @property
    def is_terminal(self):
        return self.status in (
            JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED
        )


class ExtractedRecord(models.Model):
    """A single record extracted from the external service."""
    id              = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    job             = models.ForeignKey(ExtractionJob, on_delete=models.CASCADE, related_name='records')
    id_from_service = models.CharField(max_length=255, db_index=True)
    email           = models.EmailField(blank=True)
    first_name      = models.CharField(max_length=255, blank=True)
    last_name       = models.CharField(max_length=255, blank=True)
    raw_data        = models.JSONField(default=dict)
    created_at      = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at']
        indexes = [
            models.Index(fields=['job', 'id_from_service']),
        ]

    def __str__(self):
        return f"Record {self.id_from_service} (job={self.job_id})"
