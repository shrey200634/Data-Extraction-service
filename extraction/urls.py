"""URL patterns — mounted at /api/v1/ by core/urls.py"""
from django.urls import path
from extraction.views import (
    StartExtractionView, JobStatusView, JobResultView,
    CancelJobView, RemoveJobView, JobListView,
    JobStatisticsView, HealthCheckView,
)

urlpatterns = [
    # Scan / job lifecycle
    path('scan/start',               StartExtractionView.as_view(), name='scan-start'),
    path('scan/status/<str:job_id>', JobStatusView.as_view(),       name='scan-status'),
    path('scan/result/<str:job_id>', JobResultView.as_view(),       name='scan-result'),
    path('scan/cancel/<str:job_id>', CancelJobView.as_view(),       name='scan-cancel'),
    path('scan/remove/<str:job_id>', RemoveJobView.as_view(),       name='scan-remove'),
    # Job management
    path('jobs/jobs',       JobListView.as_view(),       name='jobs-list'),
    path('jobs/statistics', JobStatisticsView.as_view(), name='jobs-statistics'),
    # Health
    path('health', HealthCheckView.as_view(), name='health'),
]
