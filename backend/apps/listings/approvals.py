from django.utils import timezone
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from apps.audit import services as audit
from apps.audit.models import AuditLog
from apps.workspaces.mixins import WorkspaceScopedMixin
from apps.workspaces.models import Role
from apps.workspaces.permissions import EDIT_ROLES

from .models import Approval, Listing
from .serializers import ListingSerializer

PROPOSERS = EDIT_ROLES | {Role.WRITER}
APPROVERS = {Role.OWNER, Role.ADMIN, Role.CLIENT_APPROVER}


class ApprovalSerializer(serializers.ModelSerializer):
    title = serializers.SerializerMethodField()
    channel = serializers.CharField(source="listing.channel_account.channel", read_only=True)
    requested_by_email = serializers.CharField(source="requested_by.email", read_only=True, default=None)
    decided_by_email = serializers.CharField(source="decided_by.email", read_only=True, default=None)

    class Meta:
        model = Approval
        fields = ["id", "listing", "title", "channel", "proposed", "live", "note", "status", "requested_by_email", "requested_at",
                  "decided_by_email", "decided_at", "comment"]
        read_only_fields = ["id", "live", "status", "requested_at", "decided_at", "comment"]

    def get_title(self, a):
        return (a.listing.content or {}).get("title") or a.listing.product.title

    def validate_listing(self, listing):
        if listing.workspace_id != self.context["request"].workspace.id:
            raise serializers.ValidationError("Listing not in this workspace.")
        return listing

    def validate_proposed(self, value):
        if not isinstance(value, dict) or not value:
            raise serializers.ValidationError("Send the content you want to change.")
        return ListingSerializer().validate_content(value)  # the same checks as a normal edit


class ApprovalViewSet(WorkspaceScopedMixin, mixins.CreateModelMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    queryset = Approval.objects.select_related("listing__product", "listing__channel_account", "requested_by", "decided_by")
    serializer_class = ApprovalSerializer
    write_roles = PROPOSERS | APPROVERS

    def get_queryset(self):
        qs = super().get_queryset()
        if self.request.query_params.get("status"):
            qs = qs.filter(status=self.request.query_params["status"])
        return qs

    def create(self, request, *args, **kwargs):
        if request.membership.role not in PROPOSERS:
            raise PermissionDenied("Your role cannot propose changes.")
        return super().create(request, *args, **kwargs)

    def perform_create(self, serializer):
        listing = serializer.validated_data["listing"]
        if Approval.objects.filter(listing=listing, status=Approval.Status.PENDING).exists():
            raise ValidationError("This listing already has a change waiting for approval.")
        a = serializer.save(workspace=self.request.workspace, requested_by=self.request.user, live=dict(listing.content or {}))
        audit.log(self.request.user, self.request.workspace, "approval.request", listing, before=a.live, after=a.proposed)

    def _decide(self, request, status):
        if request.membership.role not in APPROVERS:
            raise PermissionDenied("Only an Owner, Admin or Client approver can decide.")
        a = self.get_object()
        if a.status != Approval.Status.PENDING:
            raise ValidationError("This request has been decided already.")
        comment = request.data.get("comment", "")
        if not isinstance(comment, str) or len(comment) > 500:
            raise ValidationError({"comment": "Up to 500 characters."})
        if status == Approval.Status.REJECTED and not comment.strip():
            raise ValidationError({"comment": "Say why, so the writer can fix it."})
        listing = a.listing
        before = dict(listing.content or {})
        a.status, a.decided_by, a.decided_at, a.comment = status, request.user, timezone.now(), comment.strip()
        a.save(update_fields=["status", "decided_by", "decided_at", "comment"])
        if status == Approval.Status.APPROVED:
            listing.content = {**before, **a.proposed}
            listing.save(update_fields=["content"])
        audit.log(request.user, request.workspace, f"approval.{status}", listing, before=before, after=listing.content)
        return Response(self.get_serializer(a).data)

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        """Applies the proposed text to the listing. Publishing is a separate step (AG-4 logs it)."""
        return self._decide(request, Approval.Status.APPROVED)

    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        return self._decide(request, Approval.Status.REJECTED)


def listing_history(request, listing):
    """AG-4: who changed, approved and published a listing, and what changed."""
    rows = AuditLog.objects.filter(workspace=request.workspace, target_type="Listing", target_id=str(listing.pk)).select_related("user")[:200]
    return [{"id": r.pk, "action": r.action, "user": r.user.email if r.user else None, "at": r.created_at, "before": r.before, "after": r.after} for r in rows]
