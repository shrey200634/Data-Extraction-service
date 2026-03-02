"""DRF serializers — request validation and response shaping."""
from rest_framework import serializers
from extraction.models import ExtractionJob, ExtractedRecord, JobStatus
from extraction.utils.validators import validate_api_token


# ── Request serializers ────────────────────────────────────────────────────────

class StartExtractionSerializer(serializers.Serializer):
    api_token = serializers.CharField(required=True, max_length=512)

    def validate_api_token(self, value):
        try:
            return validate_api_token(value)
        except ValueError as exc:
            raise serializers.ValidationError(str(exc))


class PaginationQuerySerializer(serializers.Serializer):
    page      = serializers.IntegerField(min_value=1, default=1, required=False)
    page_size = serializers.IntegerField(min_value=1, max_value=100, default=20, required=False)


class JobListQuerySerializer(PaginationQuerySerializer):
    status = serializers.ChoiceField(choices=JobStatus.choices, required=False, allow_blank=True)


# ── Response serializers ───────────────────────────────────────────────────────

class ExtractionJobSerializer(serializers.ModelSerializer):
    duration_seconds = serializers.ReadOnlyField()

    class Meta:
        model  = ExtractionJob
        fields = [
            'id', 'status', 'token_hint', 'record_count', 'progress',
            'created_at', 'started_at', 'completed_at',
            'duration_seconds', 'error_message',
        ]
        read_only_fields = fields


class ExtractedRecordSerializer(serializers.ModelSerializer):
    class Meta:
        model  = ExtractedRecord
        fields = ['id', 'id_from_service', 'email', 'first_name', 'last_name', 'created_at']
        read_only_fields = fields
