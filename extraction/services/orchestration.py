"""
Orchestration Service — manages the full job lifecycle.
All imports of Django models happen inside methods to avoid AppRegistryNotReady.
"""
import logging
from typing import Optional, Dict, Any

from django.db import transaction
from django.db.models import Count, Sum
from django.db.models.functions import Coalesce

from extraction.utils.exceptions import (
    JobNotFoundError, JobStateError, AuthenticationError,
)

logger = logging.getLogger(__name__)


class ExtractionOrchestrationService:

    def __init__(self):
        # Deferred import — safe because Django is fully loaded by the time
        # any view is called.
        from extraction.services.external_api import ExternalApiService
        self.external_api = ExternalApiService()

    # ── Public API ──────────────────────────────────────────────────────────────

    def start_job(self, api_token: str):
        from extraction.models import ExtractionJob

        if not self.external_api.validate_token(api_token):
            raise AuthenticationError(
                "The provided API token is invalid or has insufficient permissions."
            )

        with transaction.atomic():
            job = ExtractionJob.objects.create(
                api_token  = api_token,
                token_hint = api_token[-4:] if len(api_token) >= 4 else api_token,
            )

        logger.info("Created extraction job %s", job.id)

        from extraction.tasks import run_extraction_task
        run_extraction_task.delay(str(job.id))
        return job

    def get_job_status(self, job_id: str):
        return self._get_or_404(job_id)

    def get_job_result(self, job_id: str, page: int = 1, page_size: int = 20) -> dict:
        from extraction.models import JobStatus
        job = self._get_or_404(job_id)

        if job.status != JobStatus.COMPLETED:
            raise JobStateError(
                f"Results are only available for completed jobs. "
                f"Current status: {job.status}"
            )

        offset = (page - 1) * page_size
        records_qs = job.records.all()[offset: offset + page_size]
        total = job.records.count()

        return {
            'job_id':    str(job.id),
            'total':     total,
            'page':      page,
            'page_size': page_size,
            'has_next':  (offset + page_size) < total,
            'records':   list(records_qs.values(
                'id', 'id_from_service', 'email', 'first_name', 'last_name', 'created_at'
            )),
        }

    def cancel_job(self, job_id: str):
        job = self._get_or_404(job_id)
        if job.is_terminal:
            raise JobStateError(
                f"Cannot cancel a job with status '{job.status}'. "
                "Only pending or running jobs can be cancelled."
            )
        job.mark_cancelled()
        logger.info("Job %s cancelled.", job.id)
        return job

    def remove_job(self, job_id: str) -> None:
        job = self._get_or_404(job_id)
        with transaction.atomic():
            count = job.records.count()
            job.records.all().delete()
            job.delete()
        logger.info("Deleted job %s and %d records.", job_id, count)

    def list_jobs(self, status: Optional[str] = None, page: int = 1, page_size: int = 20) -> dict:
        from extraction.models import ExtractionJob
        qs = ExtractionJob.objects.all()
        if status:
            qs = qs.filter(status=status)
        total  = qs.count()
        offset = (page - 1) * page_size
        return {
            'total':     total,
            'page':      page,
            'page_size': page_size,
            'has_next':  (offset + page_size) < total,
            'jobs':      list(qs[offset: offset + page_size]),
        }

    def get_statistics(self) -> Dict[str, Any]:
        from extraction.models import ExtractionJob, JobStatus
        from django.db.models import Q, F, ExpressionWrapper, fields as dj_fields

        qs = ExtractionJob.objects.all()
        stats = qs.aggregate(
            total      = Count('id'),
            pending    = Count('id', filter=Q(status=JobStatus.PENDING)),
            running    = Count('id', filter=Q(status=JobStatus.RUNNING)),
            completed  = Count('id', filter=Q(status=JobStatus.COMPLETED)),
            failed     = Count('id', filter=Q(status=JobStatus.FAILED)),
            cancelled  = Count('id', filter=Q(status=JobStatus.CANCELLED)),
            total_records = Coalesce(Sum('record_count'), 0),
        )

        completed_qs = qs.filter(
            status=JobStatus.COMPLETED,
            started_at__isnull=False,
            completed_at__isnull=False,
        ).annotate(
            duration=ExpressionWrapper(
                F('completed_at') - F('started_at'),
                output_field=dj_fields.DurationField(),
            )
        )

        avg_duration = None
        if completed_qs.exists():
            total_secs = sum(j.duration.total_seconds() for j in completed_qs)
            avg_duration = round(total_secs / completed_qs.count(), 2)

        stats['avg_duration_seconds'] = avg_duration
        return stats

    # ── Internals ───────────────────────────────────────────────────────────────

    @staticmethod
    def _get_or_404(job_id: str):
        from extraction.models import ExtractionJob
        try:
            return ExtractionJob.objects.get(pk=job_id)
        except (ExtractionJob.DoesNotExist, ValueError):
            raise JobNotFoundError(f"Job '{job_id}' not found.")
