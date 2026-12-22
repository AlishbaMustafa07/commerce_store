from rest_framework import serializers

from .models import Invite, Membership, Role, Workspace


class WorkspaceSerializer(serializers.ModelSerializer):
    role = serializers.SerializerMethodField()

    class Meta:
        model = Workspace
        fields = ["id", "name", "currency", "time_zone", "plan", "role", "created_at"]
        read_only_fields = ["plan", "created_at"]

    def get_role(self, obj):
        m = Membership.objects.filter(workspace=obj, user=self.context["request"].user).first()
        return m.role if m else None


class MemberSerializer(serializers.ModelSerializer):
    user_id = serializers.IntegerField(source="user.id", read_only=True)
    email = serializers.EmailField(source="user.email", read_only=True)

    class Meta:
        model = Membership
        fields = ["user_id", "email", "role"]


class RoleSerializer(serializers.Serializer):
    role = serializers.ChoiceField(choices=Role.choices)


class InviteSerializer(serializers.ModelSerializer):
    class Meta:
        model = Invite
        fields = ["id", "email", "role", "created_at", "accepted_at"]
        read_only_fields = ["created_at", "accepted_at"]


class AcceptInviteSerializer(serializers.Serializer):
    token = serializers.CharField()
