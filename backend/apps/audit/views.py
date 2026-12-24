from datetime import datetime, time, timedelta

from django.utils import timezone
from rest_framework import mixins, serializers, viewsets
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from apps.workspaces.mixins import WorkspaceScopedMixin
from apps.workspaces.models import Role

from .models import AuditLog

READERS = {Role.OWNER, Role.ADMIN, Role.MANAGER}

# Plain-words names for the machine action codes.
LABELS = {
    "listing.create": "Created a listing", "listing.update": "Edited a listing", "listing.publish": "Published a listing",
    "listing.end": "Ended a listing", "listing.transfer": "Copied listings to another channel",
    "approval.request": "Asked for approval", "approval.approved": "Approved a change", "approval.rejected": "Rejected a change",
    "channel.connected": "Connected a channel", "channel.connect_started": "Started connecting a channel",
    "channel.disconnected": "Disconnected a channel", "price_rule.create": "Created a price rule", "price_rule.apply": "Applied a price rule",
    "repricer.pause": "Paused the repricer", "repricer.resume": "Resumed the repricer", "member.removed": "Removed a team member",
    "member.role_changed": "Changed a role", "invite.created": "Invited someone", "invite.accepted": "Accepted an invite",
    "billing.subscribe": "Chose a plan", "billing.cancel": "Cancelled the plan", "billing.cancel_undo": "Kept the plan",
    "billing.mark_paid": "Marked an invoice paid", "support.grant": "Allowed support access", "support.revoke": "Ended support access",
    "support.access": "Support looked at the workspace", "product.bulk_deleted": "Deleted products", "ai.generate": "Wrote a listing with AI",
    "ai.translate": "Translated a listing with AI",
}


def label(action):
    if action in LABELS:
        return LABELS[action]
    if action.startswith("listing.bulk_"):
        return f"Bulk action: {action.removeprefix('listing.bulk_').replace('_', ' ')}"
    return action.replace(".", " ").replace("_", " ").capitalize()


def changed_keys(before, after):
    """Names of the fields that differ, so the screen can say what changed without showing whole documents."""
    if not isinstance(before, dict) or not isinstance(after, dict):
        return []
    return sorted(k for k in set(before) | set(after) if before.get(k) != after.get(k))


class ActivitySerializer(serializers.ModelSerializer):
    user_email = serializers.SerializerMethodField()
    summary = serializers.SerializerMethodField()
    changed = serializers.SerializerMethodField()

    class Meta:
        model = AuditLog
        fields = ["id", "user", "user_email", "action", "summary", "target_type", "target_id", "changed", "created_at"]

    def get_user_email(self, obj):
        return obj.user.email if obj.user_id else "System"

    def get_summary(self, obj):
        return label(obj.action)

    def get_changed(self, obj):
        return changed_keys(obj.before, obj.after)


class ActivityViewSet(WorkspaceScopedMixin, mixins.ListModelMixin, viewsets.GenericViewSet):
    """AG-6: everything the team and clients did in this workspace, newest first. Filter by person, kind of action and dates."""
    queryset = AuditLog.objects.select_related("user")
    serializer_class = ActivitySerializer

    def list(self, request, *args, **kwargs):
        if request.membership.role not in READERS:
            raise PermissionDenied("Only an Owner, Admin or Manager can see the activity log.")
        return super().list(request, *args, **kwargs)

    def get_queryset(self):
        qs = super().get_queryset().order_by("-created_at", "-id")
        p = self.request.query_params
        if p.get("user"):
            qs = qs.filter(user_id=p["user"]) if p["user"].isdigit() else qs.none()
        if p.get("action"):
            qs = qs.filter(action__startswith=p["action"])  # "listing" matches listing.create, listing.update ...
        if p.get("target_type"):
            qs = qs.filter(target_type=p["target_type"])
        tz = timezone.get_fixed_timezone(0)
        for key, op in (("start", "gte"), ("end", "lt")):
            if p.get(key):
                try:
                    d = datetime.strptime(p[key], "%Y-%m-%d").date()
                except ValueError:
                    raise ValidationError({key: "Use YYYY-MM-DD."})
                d = d + timedelta(days=1) if key == "end" else d
                qs = qs.filter(**{f"created_at__{op}": datetime.combine(d, time.min, tzinfo=tz)})
        return qs
