"""Celery application for async task processing."""
import os
from celery import Celery

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'core.settings')

app = Celery('data_extraction_service')
app.config_from_object('django.conf:settings', namespace='CELERY')
app.autodiscover_tasks(['extraction'])
