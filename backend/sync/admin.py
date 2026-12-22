from django.contrib import admin

from .models import SyncJob


@admin.register(SyncJob)
class SyncJobAdmin(admin.ModelAdmin):
    list_display = ["id", "channel_account", "type", "status", "attempts"]
    list_filter = ["status", "type"]
