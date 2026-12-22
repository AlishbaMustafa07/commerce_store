from rest_framework import viewsets

from .models import Membership, Role, Workspace
from .serializers import WorkspaceSerializer


class WorkspaceViewSet(viewsets.ModelViewSet):
    """A user only sees workspaces they belong to; creator becomes Owner."""
    serializer_class = WorkspaceSerializer

    def get_queryset(self):
        return Workspace.objects.filter(memberships__user=self.request.user)

    def perform_create(self, serializer):
        ws = serializer.save()
        Membership.objects.create(user=self.request.user, workspace=ws, role=Role.OWNER)
