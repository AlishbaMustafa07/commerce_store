from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.workspaces.mixins import WorkspaceScopedMixin

from .models import Notification


class NotificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Notification
        fields = ["id", "kind", "message", "count", "read", "created_at", "updated_at"]


class NotificationViewSet(WorkspaceScopedMixin, mixins.ListModelMixin, viewsets.GenericViewSet):
    queryset = Notification.objects.all()
    serializer_class = NotificationSerializer
    write_roles = {"owner", "admin", "manager", "writer", "client_approver", "viewer"}  # anyone may mark as read

    @action(detail=False, methods=["post"], url_path="read-all")
    def read_all(self, request):
        n = self.get_queryset().filter(read=False).update(read=True)
        return Response({"updated": n})
