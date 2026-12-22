from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.workspaces.mixins import WorkspaceScopedMixin
from apps.workspaces.models import Role

from .models import ChannelAccount, ConnectionStatus
from .serializers import ChannelAccountSerializer


class ChannelAccountViewSet(WorkspaceScopedMixin, viewsets.ModelViewSet):
    queryset = ChannelAccount.objects.all()
    serializer_class = ChannelAccountSerializer
    write_roles = {Role.OWNER, Role.ADMIN}  # only Owner/Admin manage channels

    @action(detail=True, methods=["post"])
    def disconnect(self, request, pk=None):
        """AC-6: stop syncing, leave live listings untouched."""
        acct = self.get_object()
        acct.status = ConnectionStatus.DISCONNECTED
        acct.save(update_fields=["status"])
        return Response(self.get_serializer(acct).data)
