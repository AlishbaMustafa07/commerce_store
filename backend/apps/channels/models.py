from django.db import models

from apps.workspaces.models import Workspace


class Channel(models.TextChoices):
    EBAY = "ebay"
    WOOCOMMERCE = "woocommerce"
    AMAZON = "amazon"
    SHOPIFY = "shopify"
    BESTBUY = "bestbuy"


class ConnectionStatus(models.TextChoices):
    CONNECTED = "connected", "Connected"
    NEEDS_ATTENTION = "needs_attention", "Needs attention"
    DISCONNECTED = "disconnected", "Disconnected"


class ChannelAccount(models.Model):
    workspace = models.ForeignKey(Workspace, on_delete=models.CASCADE, related_name="channel_accounts")
    channel = models.CharField(max_length=20, choices=Channel.choices)
    name = models.CharField(max_length=200, blank=True)
    country = models.CharField(max_length=2, default="US")
    credentials_encrypted = models.BinaryField(blank=True, default=b"")  # never exposed in API or logs
    status = models.CharField(max_length=20, choices=ConnectionStatus.choices, default=ConnectionStatus.DISCONNECTED)
    last_sync = models.DateTimeField(null=True, blank=True)

    def set_credentials(self, data: dict):
        from .crypto import encrypt
        self.credentials_encrypted = encrypt(data)

    def get_credentials(self) -> dict:
        from .crypto import decrypt
        return decrypt(bytes(self.credentials_encrypted)) if self.credentials_encrypted else {}
