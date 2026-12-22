from django.contrib import admin

from .models import ChannelAccount


@admin.register(ChannelAccount)
class ChannelAccountAdmin(admin.ModelAdmin):
    list_display = ["channel", "name", "workspace", "status", "last_sync"]
    exclude = ["credentials_encrypted"]  # credentials are never shown
