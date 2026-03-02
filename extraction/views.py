"""
API Views — all 8 endpoints for the Data Extraction Service.
"""
import logging
from django.db import connection
from django.utils import timezone
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from drf_yasg.utils import swagger_auto_schema
from drf_yasg import openapi

from extraction.serializers import (
    StartExtractionSerializer, ExtractionJobSerializer,
    ExtractedRecordSerializer, PaginationQuerySerializer, JobListQuerySerializer,
)
from extraction.services.orchestration import ExtractionOrchestrationService
from extraction.utils.validators import is_valid_uuid

logger = logging.getLogger(__name__)


def _bad_job_id():
    return Response(
        {'error': 'invalid_job_id', 'message': 'job_id must be a valid UUID.'},
        status=status.HTTP_400_BAD_REQUEST,
    )


# ── Scan / Job lifecycle ───────────────────────────────────────────────────────

class StartExtractionView(APIView):
    @swagger_auto_schema(
        operation_summary="Start Extraction Job",
        request_body=StartExtractionSerializer,
        responses={202: ExtractionJobSerializer, 400: 'Validation error', 401: 'Bad token'},
        tags=['Scan'],
    )
    def post(self, request):
        s = StartExtractionSerializer(data=request.data)
        if not s.is_valid():
            return Response({'error': 'validation_error', 'details': s.errors},
                            status=status.HTTP_400_BAD_REQUEST)
        svc = ExtractionOrchestrationService()
        job = svc.start_job(s.validated_data['api_token'])
        return Response(ExtractionJobSerializer(job).data, status=status.HTTP_202_ACCEPTED)


class JobStatusView(APIView):
    @swagger_auto_schema(
        operation_summary="Get Job Status",
        manual_parameters=[openapi.Parameter('job_id', openapi.IN_PATH, type=openapi.TYPE_STRING)],
        responses={200: ExtractionJobSerializer, 400: 'Bad UUID', 404: 'Not found'},
        tags=['Scan'],
    )
    def get(self, request, job_id):
        if not is_valid_uuid(job_id):
            return _bad_job_id()
        svc = ExtractionOrchestrationService()
        job = svc.get_job_status(job_id)
        return Response(ExtractionJobSerializer(job).data)


class JobResultView(APIView):
    @swagger_auto_schema(
        operation_summary="Get Job Results",
        manual_parameters=[
            openapi.Parameter('job_id',    openapi.IN_PATH,  type=openapi.TYPE_STRING),
            openapi.Parameter('page',      openapi.IN_QUERY, type=openapi.TYPE_INTEGER),
            openapi.Parameter('page_size', openapi.IN_QUERY, type=openapi.TYPE_INTEGER),
        ],
        responses={200: 'Paginated records', 404: 'Not found', 409: 'Not completed'},
        tags=['Scan'],
    )
    def get(self, request, job_id):
        if not is_valid_uuid(job_id):
            return _bad_job_id()
        qs = PaginationQuerySerializer(data=request.query_params)
        if not qs.is_valid():
            return Response({'error': 'validation_error', 'details': qs.errors},
                            status=status.HTTP_400_BAD_REQUEST)
        svc    = ExtractionOrchestrationService()
        result = svc.get_job_result(job_id, **qs.validated_data)
        return Response(result)


class CancelJobView(APIView):
    @swagger_auto_schema(
        operation_summary="Cancel Job",
        manual_parameters=[openapi.Parameter('job_id', openapi.IN_PATH, type=openapi.TYPE_STRING)],
        responses={200: ExtractionJobSerializer, 404: 'Not found', 409: 'Already terminal'},
        tags=['Scan'],
    )
    def post(self, request, job_id):
        if not is_valid_uuid(job_id):
            return _bad_job_id()
        svc = ExtractionOrchestrationService()
        job = svc.cancel_job(job_id)
        return Response(ExtractionJobSerializer(job).data)


class RemoveJobView(APIView):
    @swagger_auto_schema(
        operation_summary="Remove Job Data",
        manual_parameters=[openapi.Parameter('job_id', openapi.IN_PATH, type=openapi.TYPE_STRING)],
        responses={204: 'Deleted', 404: 'Not found'},
        tags=['Scan'],
    )
    def delete(self, request, job_id):
        if not is_valid_uuid(job_id):
            return _bad_job_id()
        svc = ExtractionOrchestrationService()
        svc.remove_job(job_id)
        return Response(status=status.HTTP_204_NO_CONTENT)


# ── Job management ─────────────────────────────────────────────────────────────

class JobListView(APIView):
    @swagger_auto_schema(
        operation_summary="List All Jobs",
        manual_parameters=[
            openapi.Parameter('status',    openapi.IN_QUERY, type=openapi.TYPE_STRING),
            openapi.Parameter('page',      openapi.IN_QUERY, type=openapi.TYPE_INTEGER),
            openapi.Parameter('page_size', openapi.IN_QUERY, type=openapi.TYPE_INTEGER),
        ],
        tags=['Jobs'],
    )
    def get(self, request):
        qs = JobListQuerySerializer(data=request.query_params)
        if not qs.is_valid():
            return Response({'error': 'validation_error', 'details': qs.errors},
                            status=status.HTTP_400_BAD_REQUEST)
        svc    = ExtractionOrchestrationService()
        result = svc.list_jobs(
            status    = qs.validated_data.get('status'),
            page      = qs.validated_data['page'],
            page_size = qs.validated_data['page_size'],
        )
        result['jobs'] = ExtractionJobSerializer(result['jobs'], many=True).data
        return Response(result)


class JobStatisticsView(APIView):
    @swagger_auto_schema(operation_summary="Get Statistics", tags=['Jobs'])
    def get(self, request):
        svc = ExtractionOrchestrationService()
        return Response(svc.get_statistics())


# ── Health ─────────────────────────────────────────────────────────────────────

class HealthCheckView(APIView):
    @swagger_auto_schema(operation_summary="Health Check", tags=['Health'])
    def get(self, request):
        db_ok = True
        try:
            connection.ensure_connection()
        except Exception as exc:
            logger.error("DB health check failed: %s", exc)
            db_ok = False

        http_status = status.HTTP_200_OK if db_ok else status.HTTP_503_SERVICE_UNAVAILABLE
        return Response({
            'status':    'ok' if db_ok else 'degraded',
            'database':  'ok' if db_ok else 'error',
            'timestamp': timezone.now(),
        }, status=http_status)
