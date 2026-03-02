"""
External API Service — all communication with the third-party data source.
Handles auth, pagination, retries, and rate-limit back-off.
"""
import logging
import time
from typing import List, Dict, Any, Optional

import requests
from django.conf import settings

from extraction.utils.exceptions import (
    ExternalServiceError, AuthenticationError, RateLimitError,
)

logger = logging.getLogger(__name__)


class ExternalApiService:
    def __init__(self):
        self.base_url    = settings.EXTERNAL_API_BASE_URL
        self.timeout     = settings.EXTERNAL_API_TIMEOUT
        self.max_retries = settings.MAX_RETRIES
        self.batch_size  = settings.BATCH_SIZE

    def validate_token(self, token: str) -> bool:
        try:
            resp = self._get('/auth/validate', token=token)
            return resp.get('valid', False)
        except AuthenticationError:
            return False
        except ExternalServiceError as e:
            logger.warning("Token validation failed: %s", e)
            return False

    def fetch_all_records(self, token: str, progress_callback=None) -> List[Dict[str, Any]]:
        all_records: List[Dict[str, Any]] = []
        page = 1
        total: Optional[int] = None

        while True:
            payload = self._get('/contacts', token=token,
                                params={'page': page, 'limit': self.batch_size})
            records = payload.get('results', [])
            if total is None:
                total = payload.get('total', 0)

            all_records.extend(self._normalize(r) for r in records)

            if progress_callback:
                progress_callback(len(all_records), total or len(all_records))

            has_next = payload.get('has_next', len(records) == self.batch_size)
            if not has_next or not records:
                break
            page += 1

        logger.info("Fetched %d records from external service.", len(all_records))
        return all_records

    # ── internals ───────────────────────────────────────────────────────────────

    def _get(self, path: str, token: str, params: dict = None) -> dict:
        url = f"{self.base_url.rstrip('/')}{path}"
        headers = {'Authorization': f'Bearer {token}', 'Accept': 'application/json'}
        return self._request('GET', url, headers=headers, params=params or {})

    def _request(self, method: str, url: str, **kwargs) -> dict:
        last_exc = None
        for attempt in range(1, self.max_retries + 1):
            try:
                resp = requests.request(method, url, timeout=self.timeout, **kwargs)
                return self._handle_response(resp)
            except RateLimitError as exc:
                wait = getattr(exc, 'retry_after', 60)
                logger.warning("Rate limited (attempt %d). Waiting %ds.", attempt, wait)
                time.sleep(wait)
                last_exc = exc
            except requests.exceptions.Timeout:
                logger.warning("Timeout attempt %d: %s", attempt, url)
                last_exc = ExternalServiceError("Request timed out")
                time.sleep(2 ** attempt)
            except requests.exceptions.ConnectionError as exc:
                logger.warning("Connection error attempt %d: %s", attempt, exc)
                last_exc = ExternalServiceError(f"Connection error: {exc}")
                time.sleep(2 ** attempt)
        raise last_exc or ExternalServiceError("Max retries exceeded")

    @staticmethod
    def _handle_response(resp: requests.Response) -> dict:
        if resp.status_code == 401:
            raise AuthenticationError("Invalid or expired API token")
        if resp.status_code == 429:
            exc = RateLimitError("Rate limit exceeded")
            exc.retry_after = int(resp.headers.get('Retry-After', 60))
            raise exc
        if resp.status_code >= 500:
            raise ExternalServiceError(f"External service HTTP {resp.status_code}")
        if not resp.ok:
            raise ExternalServiceError(f"Unexpected HTTP {resp.status_code}")
        return resp.json()

    @staticmethod
    def _normalize(raw: dict) -> dict:
        return {
            'id_from_service': str(raw.get('id', '')),
            'email':           raw.get('email', ''),
            'first_name':      raw.get('firstname') or raw.get('first_name', ''),
            'last_name':       raw.get('lastname')  or raw.get('last_name', ''),
            'raw_data':        raw,
        }
