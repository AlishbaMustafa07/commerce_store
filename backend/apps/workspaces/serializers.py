from rest_framework import serializers

from .models import Workspace


class WorkspaceSerializer(serializers.ModelSerializer):
    class Meta:
        model = Workspace
        fields = ["id", "name", "currency", "time_zone", "plan", "created_at"]
        read_only_fields = ["plan", "created_at"]
