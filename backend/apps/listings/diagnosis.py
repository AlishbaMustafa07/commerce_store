"""Why isn't this listing live? (Operations: the real reason, and what to do about it.)

Everything here comes from what we already hold: the listing, its channel connection, our own checks, the
messages the channel sent back when it rejected something, stock, and recent sync jobs. We do not poll a channel's own
"issues" service, so a problem that exists only on the channel and was never reported back to us cannot appear here."""
import re
from datetime import timedelta

from django.utils import timezone

from apps.channels.models import ConnectionStatus
from sync.models import SyncJob

from .models import Approval, ListingStatus
from .validation import local_problems

STUCK_AFTER = timedelta(minutes=30)

# (pattern in the channel's message, code, plain-words cause, what to do)
CHANNEL_HINTS = [
    (r"suppress", "suppressed", "The channel has hidden this listing from shoppers (suppressed).",
     "Open the channel's listing quality page for the reason, fix the listed fields here and publish again."),
    (r"(brand|trademark).*(approv|gated|restrict|authori[sz])|(approv|gated|restrict|authori[sz]).*(brand|category)",
     "gated", "The brand or category needs the channel's approval before you can sell it.",
     "Apply for approval in the channel's seller account, or sell a product you already have approval for."),
    (r"gtin|upc|ean|isbn|barcode|product id|product identifier", "barcode", "The barcode / product ID is missing or not accepted.",
     "Enter a valid UPC/EAN on the variant, or ask the channel for a barcode exemption."),
    (r"image|photo|picture", "image", "The channel did not accept an image.",
     "Use a public https image that meets the channel's size rules (run the photo check)."),
    (r"categor|product type|item type", "category", "The category or product type is wrong or missing.",
     "Choose the right category / product type in the listing and publish again."),
    (r"price", "price", "The channel did not accept the price.", "Set a price above zero and inside the channel's allowed range."),
    (r"required|missing|attribute|aspect|specific", "attributes", "A required detail is missing.",
     "Fill in the required attributes / item specifics the channel asks for."),
    (r"expired|unauthori[sz]ed|token|forbidden|access", "access", "The channel stopped accepting our connection.",
     "Reconnect the channel from the Channels page."),
]


def _reason(code, severity, message, fix, source):
    return {"code": code, "severity": severity, "message": message, "fix": fix, "source": source}


def _hint(text):
    for pattern, code, cause, fix in CHANNEL_HINTS:
        if re.search(pattern, text, re.I):
            return code, cause, fix
    return "channel_rejected", "The channel rejected this listing.", "Read the channel's message below, change the listing and publish again."


def diagnose(listing):
    """Returns {"live": bool, "headline": str, "reasons": [...]}, most important first."""
    acct = listing.channel_account
    reasons = []
    st = listing.status

    if acct.status != ConnectionStatus.CONNECTED:
        detail = f" ({acct.last_error})" if acct.last_error else ""
        reasons.append(_reason("channel_down", "blocker", f"The {acct.get_channel_display()} connection is not working{detail}.",
                               "Reconnect the channel from the Channels page. Nothing can be sent until then.", "connection"))

    if st == ListingStatus.AWAITING_APPROVAL or Approval.objects.filter(listing=listing, status=Approval.Status.PENDING).exists():
        reasons.append(_reason("awaiting_approval", "blocker", "A change is waiting for a client or approver to decide.",
                               "Ask an approver to open Approvals. The listing is updated as soon as they approve.", "approval"))

    if st == ListingStatus.PUBLISHING:
        job = SyncJob.objects.filter(channel_account=acct, type="publish", payload__listing_id=listing.pk).order_by("-id").first()
        if job is None or (job.status in (SyncJob.Status.PENDING, SyncJob.Status.RETRYING, SyncJob.Status.RUNNING)
                           and timezone.now() - job.updated_at > STUCK_AFTER):
            reasons.append(_reason("stuck", "blocker", "Publishing has been waiting for a long time.",
                                   "Check the Channels page for sync problems; publishing again is safe.", "sync"))

    if st == ListingStatus.IN_REVIEW:
        reasons.append(_reason("in_review", "info", "The channel is reviewing this listing before it goes on sale.",
                               "Nothing to do. Most channels finish within a day; we update the status when they do.", "channel"))

    if st == ListingStatus.ENDED:
        reasons.append(_reason("ended", "blocker", "This listing was ended.", "Publish it again to put it back on sale.", "listing"))

    if st in (ListingStatus.DRAFT, ListingStatus.ERROR):
        for msg in local_problems(listing):  # our own checks, in plain words (LI-6)
            reasons.append(_reason("incomplete", "blocker", msg, "Fix this in the listing editor.", "listing"))
        if st == ListingStatus.DRAFT and not reasons:
            reasons.append(_reason("not_published", "blocker", "This listing has not been published yet.", "Press Publish.", "listing"))

    for msg in listing.errors or []:
        text = msg if isinstance(msg, str) else str(msg.get("message") or msg)
        code, cause, fix = _hint(text)
        r = _reason(code, "blocker", cause, fix, "channel")
        r["channel_message"] = text
        reasons.append(r)

    failed = SyncJob.objects.filter(channel_account=acct, status=SyncJob.Status.FAILED, type__in=("publish", "end_listing", "check_listing"),
                                    payload__listing_id=listing.pk).order_by("-id").first()
    if failed is not None and failed.last_error and not (listing.errors or []):
        code, cause, fix = _hint(failed.last_error)
        r = _reason(code, "blocker", cause, fix, "sync")
        r["channel_message"] = failed.last_error
        reasons.append(r)

    if st == ListingStatus.LIVE:  # live, but a shopper may still not be able to buy it
        from apps.stock.models import StockLevel
        lvs = list(listing.variants.select_related("variant"))
        counts = {s.variant_id: s.available for s in StockLevel.objects.filter(variant_id__in=[lv.variant_id for lv in lvs])}
        out = [lv.channel_sku or lv.variant.sku for lv in lvs if counts.get(lv.variant_id) == 0]
        if lvs and len(out) == len(lvs):
            reasons.append(_reason("no_stock", "warning", "It is live, but every variant is out of stock, so shoppers cannot buy it.",
                                   "Add stock on the Stock page; the channel is updated automatically.", "stock"))
        elif out:
            reasons.append(_reason("some_no_stock", "info", f"Out of stock: {', '.join(out)}.", "Add stock on the Stock page.", "stock"))

    order = {"blocker": 0, "warning": 1, "info": 2}
    reasons.sort(key=lambda r: order[r["severity"]])
    blockers = [r for r in reasons if r["severity"] == "blocker"]
    live = st == ListingStatus.LIVE and not blockers
    if live and not reasons:
        headline = "Live and selling."
    elif live:
        headline = "Live, with something to look at."
    elif blockers:
        headline = blockers[0]["message"]
    else:
        headline = reasons[0]["message"] if reasons else "Not live yet."
    return {"live": live, "status": st, "headline": headline, "reasons": reasons}
