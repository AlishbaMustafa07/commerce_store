from rest_framework import serializers

from .models import ChannelAccount

SETTING_KEYS = ("buffer", "max_shown", "locations", "write_location", "marketplace", "fulfillment_policy_id",
                "payment_policy_id", "return_policy_id", "merchant_location_key", "leadtime_to_ship")


class ChannelAccountSerializer(serializers.ModelSerializer):
    settings = serializers.SerializerMethodField()

    class Meta:
        model = ChannelAccount
        fields = ["id", "channel", "name", "country", "external_key", "status", "last_error", "last_sync", "settings"]
        read_only_fields = fields

    def get_settings(self, obj):
        return {k: obj.settings.get(k) for k in SETTING_KEYS}


class ConfigureSerializer(serializers.Serializer):
    buffer = serializers.IntegerField(min_value=0, max_value=100000, required=False)
    max_shown = serializers.IntegerField(min_value=1, max_value=1000000, required=False, allow_null=True)
    locations = serializers.ListField(child=serializers.CharField(max_length=255), required=False, max_length=50)
    write_location = serializers.CharField(max_length=255, required=False, allow_blank=True)
    name = serializers.CharField(max_length=200, required=False)
    fulfillment_policy_id = serializers.CharField(max_length=100, required=False, allow_blank=True)
    payment_policy_id = serializers.CharField(max_length=100, required=False, allow_blank=True)
    return_policy_id = serializers.CharField(max_length=100, required=False, allow_blank=True)
    merchant_location_key = serializers.CharField(max_length=100, required=False, allow_blank=True)
    leadtime_to_ship = serializers.IntegerField(min_value=0, max_value=365, required=False, allow_null=True)
