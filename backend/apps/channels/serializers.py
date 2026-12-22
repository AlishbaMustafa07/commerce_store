from rest_framework import serializers

from .models import ChannelAccount


class ChannelAccountSerializer(serializers.ModelSerializer):
    class Meta:
        model = ChannelAccount
        fields = ["id", "channel", "name", "country", "status", "last_sync"]
        read_only_fields = ["status", "last_sync"]
