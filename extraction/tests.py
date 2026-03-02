"""
Test Suite — Data Extraction Service.

1. Seeded Data Tests  (fast, deterministic, no external calls)
2. Real Extraction Tests (skipped unless EXTERNAL_API_TOKEN env var is set)
3. Edge Case Tests (invalid input, state violations, injection attempts)

Run: python manage.py test extraction.tests
"""
import os
import uuid
from datetime import timedelta
from unittest.mock import patch, MagicMock

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework import status

from extraction.models import ExtractionJob, ExtractedRecord, JobStatus
from extraction.utils.validators import is_valid_uuid, is_safe_string, validate_api_token


# ── Fixtures ──────────────────────────────────────────────────────────────────

def make_job(job_status=JobStatus.PENDING, record_count=0, **kwargs) -> ExtractionJob:
    return ExtractionJob.objects.create(
        api_token   = kwargs.pop('api_token', 'test-token-abcd1234'),
        token_hint  = '1234',
        status      = job_status,
        record_count= record_count,
        **kwargs,
    )


def make_records(job: ExtractionJob, n: int = 5):
    ExtractedRecord.objects.bulk_create([
        ExtractedRecord(
            job=job,
            id_from_service=str(i),
            email=f'user{i}@example.com',
            first_name=f'First{i}',
            last_name='Test',
            raw_data={'id': str(i)},
        )
        for i in range(n)
    ])


# =============================================================================
# 1. SEEDED DATA TESTS
# =============================================================================

class SeededJobStatusTests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def test_status_pending(self):
        job = make_job()
        r = self.client.get(f'/api/v1/scan/status/{job.id}')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data['status'], 'pending')

    def test_status_completed_with_metadata(self):
        job = make_job(job_status=JobStatus.COMPLETED, record_count=42)
        job.started_at   = timezone.now() - timedelta(seconds=30)
        job.completed_at = timezone.now()
        job.save()
        r = self.client.get(f'/api/v1/scan/status/{job.id}')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data['status'], 'completed')
        self.assertEqual(r.data['record_count'], 42)
        self.assertIsNotNone(r.data['duration_seconds'])

    def test_status_failed_includes_error(self):
        job = make_job(job_status=JobStatus.FAILED)
        job.error_message = 'Service timeout'
        job.save()
        r = self.client.get(f'/api/v1/scan/status/{job.id}')
        self.assertIn('Service timeout', r.data['error_message'])


class SeededJobResultTests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def test_result_returns_all_records(self):
        job = make_job(job_status=JobStatus.COMPLETED)
        make_records(job, n=5)
        r = self.client.get(f'/api/v1/scan/result/{job.id}')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data['total'], 5)
        self.assertEqual(len(r.data['records']), 5)
        for field in ('email', 'first_name', 'last_name', 'id_from_service'):
            self.assertIn(field, r.data['records'][0])

    def test_result_pagination(self):
        job = make_job(job_status=JobStatus.COMPLETED)
        make_records(job, n=10)
        r = self.client.get(f'/api/v1/scan/result/{job.id}?page=1&page_size=3')
        self.assertEqual(len(r.data['records']), 3)
        self.assertTrue(r.data['has_next'])
        r2 = self.client.get(f'/api/v1/scan/result/{job.id}?page=4&page_size=3')
        self.assertFalse(r2.data['has_next'])

    def test_result_empty_job(self):
        job = make_job(job_status=JobStatus.COMPLETED)
        r = self.client.get(f'/api/v1/scan/result/{job.id}')
        self.assertEqual(r.data['total'], 0)
        self.assertEqual(r.data['records'], [])


class SeededJobListTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        make_job(job_status=JobStatus.PENDING)
        make_job(job_status=JobStatus.COMPLETED)
        make_job(job_status=JobStatus.CANCELLED)

    def test_list_all(self):
        r = self.client.get('/api/v1/jobs/jobs')
        self.assertEqual(r.data['total'], 3)

    def test_filter_by_status(self):
        r = self.client.get('/api/v1/jobs/jobs?status=completed')
        self.assertEqual(r.data['total'], 1)
        self.assertEqual(r.data['jobs'][0]['status'], 'completed')

    def test_pagination(self):
        r = self.client.get('/api/v1/jobs/jobs?page_size=2')
        self.assertEqual(len(r.data['jobs']), 2)
        self.assertTrue(r.data['has_next'])


class SeededStatisticsTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        make_job(job_status=JobStatus.COMPLETED, record_count=10)
        make_job(job_status=JobStatus.COMPLETED, record_count=5)
        make_job(job_status=JobStatus.FAILED)
        make_job(job_status=JobStatus.PENDING)

    def test_counts_and_total_records(self):
        r = self.client.get('/api/v1/jobs/statistics')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data['total'], 4)
        self.assertEqual(r.data['completed'], 2)
        self.assertEqual(r.data['failed'], 1)
        self.assertEqual(r.data['total_records'], 15)


class HealthCheckTests(TestCase):
    def test_health_ok(self):
        r = self.client.get('/api/v1/health')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data['status'], 'ok')
        self.assertEqual(r.data['database'], 'ok')


class SeededCancelTests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def test_cancel_pending(self):
        job = make_job()
        r = self.client.post(f'/api/v1/scan/cancel/{job.id}')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data['status'], 'cancelled')
        # Confirm persisted
        r2 = self.client.get(f'/api/v1/scan/status/{job.id}')
        self.assertEqual(r2.data['status'], 'cancelled')

    def test_cancel_running(self):
        job = make_job(job_status=JobStatus.RUNNING)
        r = self.client.post(f'/api/v1/scan/cancel/{job.id}')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data['status'], 'cancelled')


class SeededRemoveTests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def test_remove_job_and_records(self):
        job = make_job(job_status=JobStatus.COMPLETED)
        make_records(job, n=3)
        job_id = job.id

        r = self.client.delete(f'/api/v1/scan/remove/{job.id}')
        self.assertEqual(r.status_code, 204)
        # Records gone
        self.assertEqual(ExtractedRecord.objects.filter(job_id=job_id).count(), 0)
        # Job gone → 404
        r2 = self.client.get(f'/api/v1/scan/status/{job.id}')
        self.assertEqual(r2.status_code, 404)


# =============================================================================
# 2. REAL EXTRACTION TESTS
# =============================================================================

REAL_TOKEN = os.environ.get('EXTERNAL_API_TOKEN')


class RealExtractionTests(TestCase):
    def setUp(self):
        if not REAL_TOKEN:
            self.skipTest("EXTERNAL_API_TOKEN not set — skipping real extraction tests.")
        self.client = APIClient()

    def test_full_lifecycle(self):
        import time
        r = self.client.post('/api/v1/scan/start', {'api_token': REAL_TOKEN}, format='json')
        self.assertEqual(r.status_code, 202)
        job_id = r.data['id']

        for _ in range(30):
            sr = self.client.get(f'/api/v1/scan/status/{job_id}')
            if sr.data['status'] in ('completed', 'failed'):
                break
            time.sleep(5)

        self.assertEqual(sr.data['status'], 'completed')

        rr = self.client.get(f'/api/v1/scan/result/{job_id}')
        self.assertEqual(rr.status_code, 200)
        if rr.data['records']:
            self.assertIn('email', rr.data['records'][0])

        dr = self.client.delete(f'/api/v1/scan/remove/{job_id}')
        self.assertEqual(dr.status_code, 204)
        self.assertEqual(self.client.get(f'/api/v1/scan/status/{job_id}').status_code, 404)


# =============================================================================
# 3. EDGE CASE TESTS
# =============================================================================

class EdgeCaseInvalidJobId(TestCase):
    def setUp(self):
        self.client = APIClient()

    MALFORMED = [
        'not-a-uuid', '123', '../etc/passwd',
        "'; DROP TABLE extraction_extractionjob; --",
        '<script>alert(1)</script>', 'a' * 300, '0x000',
    ]

    def _assert_bad(self, url_fn, method='get'):
        for bad in self.MALFORMED:
            with self.subTest(job_id=bad):
                fn = getattr(self.client, method)
                r  = fn(url_fn(bad))
                self.assertIn(r.status_code, [400, 404, 405],
                              f"id={bad!r} → {r.status_code}")

    def test_status(self):
        self._assert_bad(lambda jid: f'/api/v1/scan/status/{jid}')

    def test_cancel(self):
        self._assert_bad(lambda jid: f'/api/v1/scan/cancel/{jid}', method='post')

    def test_remove(self):
        self._assert_bad(lambda jid: f'/api/v1/scan/remove/{jid}', method='delete')

    def test_nonexistent_uuid_404(self):
        r = self.client.get(f'/api/v1/scan/status/{uuid.uuid4()}')
        self.assertEqual(r.status_code, 404)


class EdgeCaseStateTransitions(TestCase):
    def setUp(self):
        self.client = APIClient()

    def test_cannot_cancel_completed(self):
        job = make_job(job_status=JobStatus.COMPLETED)
        self.assertEqual(self.client.post(f'/api/v1/scan/cancel/{job.id}').status_code, 409)

    def test_cannot_cancel_failed(self):
        job = make_job(job_status=JobStatus.FAILED)
        self.assertEqual(self.client.post(f'/api/v1/scan/cancel/{job.id}').status_code, 409)

    def test_cannot_cancel_already_cancelled(self):
        job = make_job(job_status=JobStatus.CANCELLED)
        self.assertEqual(self.client.post(f'/api/v1/scan/cancel/{job.id}').status_code, 409)

    def test_result_requires_completed(self):
        for s in [JobStatus.PENDING, JobStatus.RUNNING, JobStatus.FAILED]:
            with self.subTest(status=s):
                job = make_job(job_status=s)
                r   = self.client.get(f'/api/v1/scan/result/{job.id}')
                self.assertEqual(r.status_code, 409)


class EdgeCaseStartJob(TestCase):
    def setUp(self):
        self.client = APIClient()

    def test_missing_token(self):
        self.assertEqual(self.client.post('/api/v1/scan/start', {}, format='json').status_code, 400)

    def test_empty_token(self):
        self.assertEqual(self.client.post('/api/v1/scan/start', {'api_token': ''}, format='json').status_code, 400)

    def test_short_token(self):
        self.assertEqual(self.client.post('/api/v1/scan/start', {'api_token': 'abc'}, format='json').status_code, 400)

    def test_malformed_json(self):
        r = self.client.post('/api/v1/scan/start', data='not json', content_type='application/json')
        self.assertEqual(r.status_code, 400)

    @patch('extraction.services.orchestration.ExternalApiService')
    def test_bad_token_returns_401(self, MockApi):
        MockApi.return_value.validate_token.return_value = False
        r = self.client.post('/api/v1/scan/start', {'api_token': 'badtoken1234'}, format='json')
        self.assertEqual(r.status_code, 401)

    @patch('extraction.tasks.run_extraction_task')
    @patch('extraction.services.orchestration.ExternalApiService')
    def test_good_token_returns_202(self, MockApi, mock_task):
        MockApi.return_value.validate_token.return_value = True
        mock_task.delay = MagicMock()
        r = self.client.post('/api/v1/scan/start', {'api_token': 'validtoken-xyz'}, format='json')
        self.assertEqual(r.status_code, 202)
        self.assertIn('id', r.data)


class EdgeCasePagination(TestCase):
    def setUp(self):
        self.client = APIClient()

    def test_negative_page(self):
        self.assertEqual(self.client.get('/api/v1/jobs/jobs?page=-1').status_code, 400)

    def test_page_size_too_large(self):
        self.assertEqual(self.client.get('/api/v1/jobs/jobs?page_size=9999').status_code, 400)

    def test_non_integer_page(self):
        self.assertEqual(self.client.get('/api/v1/jobs/jobs?page=abc').status_code, 400)


# =============================================================================
# Validator unit tests
# =============================================================================

class ValidatorTests(TestCase):
    def test_valid_uuid(self):
        self.assertTrue(is_valid_uuid(str(uuid.uuid4())))

    def test_invalid_uuids(self):
        for v in ['not-uuid', '12345', '', None]:
            self.assertFalse(is_valid_uuid(v))

    def test_safe_string_ok(self):
        self.assertTrue(is_safe_string('hello-world_123'))

    def test_safe_string_rejects_sql(self):
        self.assertFalse(is_safe_string("'; DROP TABLE jobs; --"))

    def test_validate_token_valid(self):
        self.assertEqual(validate_api_token('  valid-token-1234  '), 'valid-token-1234')

    def test_validate_token_too_short(self):
        with self.assertRaises(ValueError):
            validate_api_token('abc')

    def test_validate_token_none(self):
        with self.assertRaises(ValueError):
            validate_api_token(None)


# =============================================================================
# Model helper unit tests
# =============================================================================

class ModelHelperTests(TestCase):
    def test_mark_running(self):
        job = make_job()
        job.mark_running()
        job.refresh_from_db()
        self.assertEqual(job.status, JobStatus.RUNNING)
        self.assertIsNotNone(job.started_at)

    def test_mark_completed(self):
        job = make_job(job_status=JobStatus.RUNNING)
        job.mark_completed(50)
        job.refresh_from_db()
        self.assertEqual(job.status, JobStatus.COMPLETED)
        self.assertEqual(job.record_count, 50)
        self.assertEqual(job.progress, 100)

    def test_mark_failed(self):
        job = make_job(job_status=JobStatus.RUNNING)
        job.mark_failed('oops')
        job.refresh_from_db()
        self.assertEqual(job.status, JobStatus.FAILED)
        self.assertEqual(job.error_message, 'oops')

    def test_is_terminal(self):
        for s in [JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED]:
            self.assertTrue(make_job(job_status=s).is_terminal)

    def test_not_terminal(self):
        for s in [JobStatus.PENDING, JobStatus.RUNNING]:
            self.assertFalse(make_job(job_status=s).is_terminal)

    def test_duration_seconds(self):
        job = make_job()
        job.started_at   = timezone.now() - timedelta(seconds=60)
        job.completed_at = timezone.now()
        job.save()
        self.assertAlmostEqual(job.duration_seconds, 60, delta=2)
