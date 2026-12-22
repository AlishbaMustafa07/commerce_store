from rest_framework.permissions import SAFE_METHODS, BasePermission

from .models import Membership, Role

EDIT_ROLES = {Role.OWNER, Role.ADMIN, Role.MANAGER}


def get_membership(request):
    """Workspace is taken from the X-Workspace header; role is looked up on the server."""
    ws_id = request.headers.get("X-Workspace")
    if not ws_id or not request.user.is_authenticated:
        return None
    return Membership.objects.filter(user=request.user, workspace_id=ws_id).first()


class WorkspaceRolePermission(BasePermission):
    """Checks workspace membership and role on every request.
    Safe methods: any member. Writes: Owner/Admin/Manager (Writer may edit drafts at view level)."""

    def has_permission(self, request, view):
        m = get_membership(request)
        if m is None:
            return False
        request.membership = m
        request.workspace = m.workspace
        if request.method in SAFE_METHODS:
            return True
        allowed = getattr(view, "write_roles", EDIT_ROLES)
        return m.role in allowed
