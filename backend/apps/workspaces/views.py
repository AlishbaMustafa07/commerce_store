from datetime import timedelta

from django.conf import settings
from django.core.mail import send_mail
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from apps.audit import services as audit

from .models import Invite, Membership, Role, Workspace
from .serializers import (AcceptInviteSerializer, InviteSerializer, MemberSerializer, RoleSerializer,
                          WorkspaceSerializer)

MANAGERS = {Role.OWNER, Role.ADMIN}


class WorkspaceViewSet(viewsets.ModelViewSet):
    """A user only sees workspaces they belong to; the creator becomes Owner."""
    serializer_class = WorkspaceSerializer

    def get_queryset(self):
        return Workspace.objects.filter(memberships__user=self.request.user).order_by("id")

    def _my_role(self, ws):
        m = Membership.objects.filter(workspace=ws, user=self.request.user).first()
        if not m:
            raise PermissionDenied()
        return m.role

    def _require(self, ws, roles):
        role = self._my_role(ws)
        if role not in roles:
            raise PermissionDenied("Your role cannot do this.")
        return role

    def perform_create(self, serializer):
        ws = serializer.save()
        Membership.objects.create(user=self.request.user, workspace=ws, role=Role.OWNER)

    def perform_update(self, serializer):
        self._require(serializer.instance, MANAGERS)
        serializer.save()

    def perform_destroy(self, instance):
        self._require(instance, {Role.OWNER})
        instance.delete()

    # ---- members ----
    @action(detail=True, methods=["get"], url_path="members")
    def members(self, request, pk=None):
        ws = self.get_object()
        qs = Membership.objects.filter(workspace=ws).select_related("user").order_by("user__email")
        return Response(MemberSerializer(qs, many=True).data)

    @action(detail=True, methods=["patch", "delete"], url_path=r"members/(?P<user_id>\d+)")
    def member(self, request, pk=None, user_id=None):
        ws = self.get_object()
        my_role = self._require(ws, MANAGERS)
        target = get_object_or_404(Membership, workspace=ws, user_id=user_id)
        if target.role == Role.OWNER and my_role != Role.OWNER:
            raise PermissionDenied("Only an Owner can change an Owner.")
        owners_left = Membership.objects.filter(workspace=ws, role=Role.OWNER).exclude(pk=target.pk).count()
        if request.method == "DELETE":
            if target.role == Role.OWNER and owners_left == 0:
                raise ValidationError("A workspace needs at least one Owner.")
            audit.log(request.user, ws, "member.removed", target, before={"role": target.role})
            target.delete()
            return Response(status=204)
        ser = RoleSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        new_role = ser.validated_data["role"]
        if new_role == Role.OWNER and my_role != Role.OWNER:
            raise PermissionDenied("Only an Owner can make another Owner.")
        if target.role == Role.OWNER and new_role != Role.OWNER and owners_left == 0:
            raise ValidationError("A workspace needs at least one Owner.")
        old = target.role
        target.role = new_role
        target.save(update_fields=["role"])
        audit.log(request.user, ws, "member.role_changed", target, before={"role": old}, after={"role": new_role})
        return Response(MemberSerializer(target).data)

    # ---- invites ----
    @action(detail=True, methods=["get", "post"], url_path="invites")
    def invites(self, request, pk=None):
        ws = self.get_object()
        my_role = self._require(ws, MANAGERS)
        if request.method == "GET":
            qs = Invite.objects.filter(workspace=ws, accepted_at__isnull=True)
            return Response(InviteSerializer(qs, many=True).data)
        ser = InviteSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        if ser.validated_data["role"] == Role.OWNER and my_role != Role.OWNER:
            raise PermissionDenied("Only an Owner can invite an Owner.")
        invite = ser.save(workspace=ws, invited_by=request.user, email=ser.validated_data["email"].lower())
        url = f"{settings.FRONTEND_URL}/accept-invite?token={invite.token}"
        send_mail(f"You are invited to {ws.name}", f"Join {ws.name} as {invite.role}:\n{url}",
                  settings.DEFAULT_FROM_EMAIL, [invite.email])
        audit.log(request.user, ws, "invite.created", invite, after={"email": invite.email, "role": invite.role})
        return Response(InviteSerializer(invite).data, status=201)

    @action(detail=False, methods=["post"], url_path="invites/accept")
    def accept_invite(self, request):
        ser = AcceptInviteSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        invite = Invite.objects.filter(token=ser.validated_data["token"], accepted_at__isnull=True).first()
        expired = invite and invite.created_at < timezone.now() - timedelta(days=settings.INVITE_DAYS)
        if not invite or expired or invite.email != request.user.email.lower():
            raise ValidationError("This invite is invalid, expired or for another email address.")
        Membership.objects.update_or_create(user=request.user, workspace=invite.workspace, defaults={"role": invite.role})
        invite.accepted_at = timezone.now()
        invite.save(update_fields=["accepted_at"])
        audit.log(request.user, invite.workspace, "invite.accepted", invite)
        return Response({"workspace": invite.workspace_id, "role": invite.role})
