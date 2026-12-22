from rest_framework import serializers

from .models import PriceChange, PriceRule
from .services import minimum_price


class PriceRuleSerializer(serializers.ModelSerializer):
    channel = serializers.CharField(source="channel_account.channel", read_only=True)
    sku = serializers.CharField(source="variant.sku", read_only=True, default=None)
    effective_minimum = serializers.SerializerMethodField()

    class Meta:
        model = PriceRule
        fields = ["id", "channel_account", "channel", "variant", "sku", "adjustment", "adjustment_value", "rounding",
                  "minimum", "maximum", "fee_percent", "fixed_fee", "target_margin", "effective_minimum",
                  "repricer_enabled", "repricer_step", "ignore_sellers", "ignore_amazon"]
        read_only_fields = ["id"]
        validators = []  # uniqueness is checked below with a readable message

    def get_effective_minimum(self, rule):
        value = minimum_price(rule, rule.variant) if rule.variant_id else rule.minimum
        return None if value is None else str(value)

    def validate_ignore_sellers(self, value):
        if not isinstance(value, list) or len(value) > 100 or not all(isinstance(v, str) and 0 < len(v) <= 40 for v in value):
            raise serializers.ValidationError("A list of seller IDs (up to 100).")
        return value

    def validate(self, attrs):
        ws = self.context["request"].workspace
        def get(k):
            if k in attrs:
                return attrs[k]
            return getattr(self.instance, k) if self.instance else PriceRule._meta.get_field(k).get_default()
        account, variant = get("channel_account"), get("variant")
        if account.workspace_id != ws.id:
            raise serializers.ValidationError({"channel_account": "Channel not in this workspace."})
        if variant is not None and variant.workspace_id != ws.id:
            raise serializers.ValidationError({"variant": "Variant not in this workspace."})
        if self.instance and (account != self.instance.channel_account or variant != self.instance.variant):
            raise serializers.ValidationError("A rule cannot move to another channel or variant.")
        clash = PriceRule.objects.filter(channel_account=account, variant=variant).exclude(pk=getattr(self.instance, "pk", None))
        if clash.exists():
            raise serializers.ValidationError("There is already a rule for this channel and variant.")
        lo, hi = get("minimum"), get("maximum")
        if lo is not None and hi is not None and lo > hi:
            raise serializers.ValidationError({"maximum": "Maximum must not be lower than the minimum."})
        if get("fee_percent") + get("target_margin") >= 100:
            raise serializers.ValidationError({"target_margin": "Fees and margin together must be under 100%."})
        if get("repricer_step") <= 0:
            raise serializers.ValidationError({"repricer_step": "The step must be above zero."})
        if get("repricer_enabled"):
            if account.channel != "amazon":
                raise serializers.ValidationError({"repricer_enabled": "The repricer works on Amazon only."})
            if lo is None and not (get("fee_percent") or get("target_margin") or get("fixed_fee")):
                raise serializers.ValidationError({"minimum": "Set a minimum price (or fees and margin) before turning the repricer on."})
        return attrs


class PriceChangeSerializer(serializers.ModelSerializer):
    sku = serializers.CharField(source="variant.sku", read_only=True)
    channel = serializers.CharField(source="channel_account.channel", read_only=True)
    user_email = serializers.CharField(source="user.email", read_only=True, default=None)

    class Meta:
        model = PriceChange
        fields = ["id", "channel_account", "channel", "variant", "sku", "old_price", "new_price", "source", "reason",
                  "user_email", "created_at"]
