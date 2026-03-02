"""Celery tasks for async extraction processing."""
import logging
from celery import shared_task

logger = logging.getLogger(__name__)


@shared_task(bind=True, max_retries=3, default_retry_delay=30)
def run_extraction_task(self, job_id: str):
    """
    Background task that runs the full extraction pipeline for a job.
    All model imports are deferred so Django is fully loaded before use.
    """
    from extraction.models import ExtractionJob, ExtractedRecord, JobStatus
    from extraction.services.external_api import ExternalApiService
    from extraction.utils.exceptions import AuthenticationError, ExternalServiceError

    try:
        job = ExtractionJob.objects.get(pk=job_id)
    except ExtractionJob.DoesNotExist:
        logger.error("Task for unknown job %s — aborting.", job_id)
        return

    if job.status == JobStatus.CANCELLED:
        logger.info("Job %s was cancelled before task started.", job_id)
        return

    job.mark_running()
    logger.info("Job %s started.", job_id)

    def _progress(fetched, total):
        if total > 0:
            pct = min(int(fetched / total * 95), 95)
            ExtractionJob.objects.filter(pk=job_id).update(progress=pct, record_count=fetched)

    try:
        api     = ExternalApiService()
        records = api.fetch_all_records(job.api_token, progress_callback=_progress)

        job.refresh_from_db()
        if job.status == JobStatus.CANCELLED:
            logger.info("Job %s cancelled during extraction. Discarding results.", job_id)
            return

        objs = [
            ExtractedRecord(
                job=job,
                id_from_service=r['id_from_service'],
                email=r['email'],
                first_name=r['first_name'],
                last_name=r['last_name'],
                raw_data=r['raw_data'],
            )
            for r in records
        ]
        for i in range(0, len(objs), 500):
            ExtractedRecord.objects.bulk_create(objs[i: i + 500])

        job.mark_completed(len(records))
        logger.info("Job %s completed with %d records.", job_id, len(records))

    except AuthenticationError as exc:
        job.mark_failed(f"Authentication error: {exc}")

    except ExternalServiceError as exc:
        try:
            raise self.retry(exc=exc)
        except self.MaxRetriesExceededError:
            job.mark_failed(f"External service error after retries: {exc}")

    except Exception as exc:
        logger.exception("Job %s failed unexpectedly.", job_id)
        job.mark_failed(f"Unexpected error: {exc}")
        raise
