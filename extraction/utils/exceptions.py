"""Custom exceptions and DRF exception handler."""
import logging
from rest_framework.views import exception_handler
from rest_framework.response import Response
from rest_framework import status

logger = logging.getLogger(__name__)


# ── Domain Exceptions ──────────────────────────────────────────────────────────

class ServiceBaseError(Exception):
    """Base for all service-layer errors."""


class JobNotFoundError(ServiceBaseError):
    """Job ID does not exist."""


class JobStateError(ServiceBaseError):
    """Operation invalid for the job's current state."""


class AuthenticationError(ServiceBaseError):
    """External service rejected the credentials."""


class ExternalServiceError(ServiceBaseError):
    """Transient or unexpected failure from the external service."""


class RateLimitError(ExternalServiceError):
    """External service is rate-limiting us."""
    retry_after: int = 60


# ── DRF Custom Exception Handler ───────────────────────────────────────────────

_DOMAIN_MAP = {
    JobNotFoundError:     (status.HTTP_404_NOT_FOUND,          'not_found'),
    JobStateError:        (status.HTTP_409_CONFLICT,           'invalid_state'),
    AuthenticationError:  (status.HTTP_401_UNAUTHORIZED,       'authentication_error'),
    ExternalServiceError: (status.HTTP_502_BAD_GATEWAY,        'external_service_error'),
}


def custom_exception_handler(exc, context):
    for exc_class, (http_status, error_code) in _DOMAIN_MAP.items():
        if isinstance(exc, exc_class):
            logger.warning("%s: %s", type(exc).__name__, exc)
            return Response(
                {'error': error_code, 'message': str(exc)},
                status=http_status,
            )

    response = exception_handler(exc, context)
    if response is not None:
        original = response.data
        response.data = {
            'error': 'api_error',
            'message': _flatten(original),
            'details': original,
        }
    return response


def _flatten(data) -> str:
    if isinstance(data, dict):
        return '; '.join(f"{k}: {_flatten(v)}" for k, v in data.items())
    if isinstance(data, list):
        return '; '.join(_flatten(v) for v in data)
    return str(data)
