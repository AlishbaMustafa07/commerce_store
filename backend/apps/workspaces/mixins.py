from .permissions import WorkspaceRolePermission


class WorkspaceScopedMixin:
    """Every business record carries a workspace ID; queries are always filtered by it."""
    permission_classes = [WorkspaceRolePermission]

    def get_queryset(self):
        return super().get_queryset().filter(workspace=self.request.workspace)

    def perform_create(self, serializer):
        serializer.save(workspace=self.request.workspace)
