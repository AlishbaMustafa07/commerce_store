"""eBay allows about 250 revisions per listing per day. We stop at a safe margin and wait for the next UTC day."""
from datetime import datetime, timedelta, timezone

from django.db import transaction

DAILY_LIMIT = 240


def _today():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def seconds_to_reset():
    now = datetime.now(timezone.utc)
    tomorrow = (now + timedelta(days=1)).replace(hour=0, minute=0, second=5, microsecond=0)
    return int((tomorrow - now).total_seconds())


def used_today(account, listing_id) -> int:
    rev = account.settings.get("revisions") or {}
    return int((rev.get("counts") or {}).get(str(listing_id), 0)) if rev.get("day") == _today() else 0


def record(account, listing_id):
    from apps.channels.models import ChannelAccount
    with transaction.atomic():
        a = ChannelAccount.objects.select_for_update().get(pk=account.pk)
        rev = a.settings.get("revisions") or {}
        if rev.get("day") != _today():
            rev = {"day": _today(), "counts": {}}
        rev["counts"][str(listing_id)] = int(rev["counts"].get(str(listing_id), 0)) + 1
        a.settings["revisions"] = rev
        a.save(update_fields=["settings"])
        account.settings = a.settings
