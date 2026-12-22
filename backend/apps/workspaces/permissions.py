from rest_framework.permissions import SAFE_METHODS, BasePermission

from .models import Membership, Role

EDIT_ROLES = {Role.OWNER, Role.ADMIN, Role.MANAGER}


def get_membership(request):
    """Workspace is taken from the X-Workspace header; role is looked up on the server."""
    ws_id = request.headers.get("X-Workspace")
    if not ws_id or not request.user.is_authenticated:
        return None
    m = Membership.objects.filter(user=request.user, workspace_id=ws_id).first()
    if m is None and request.user.is_staff and str(ws_id).isdigit():
        m = _support_membership(request, int(ws_id))
    return m


def _support_membership(request, ws_id):
    """AD-5: platform support can look into a workspace only while its Owner has allowed it. Read-only, and logged."""
    from apps.audit import services as audit
    from apps.billing.services import active_grant
    from .models import Workspace
    ws = Workspace.objects.filter(pk=ws_id).first()
    if ws is None or active_grant(ws) is None:
        return None
    audit.log(request.user, ws, "support.access", after={"method": request.method, "path": request.path})
    return Membership(user=request.user, workspace=ws, role=Role.VIEWER)


class WorkspaceRolePermission(BasePermission):
    """Checks workspace membership and role on every request.
    Safe methods: any member. Writes: Owner/Admin/Manager (Writer may edit drafts at view level)."""

    def has_permission(self, request, view):
        m = get_membership(request)
        if m is None:
            return False
        request.membership = m
        request.workspace = m.workspace
        if request.method not in SAFE_METHODS and not getattr(view, "allow_when_ended", False):
            from apps.billing.services import WorkspaceEnded, is_read_only
            if is_read_only(m.workspace):  # AD-3: a workspace whose plan ended is read-only until a plan is chosen
                raise WorkspaceEnded()
        if request.method in SAFE_METHODS:
            return True
        allowed = getattr(view, "write_roles", EDIT_ROLES)
        return m.role in allowed
