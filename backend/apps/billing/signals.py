from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver

from apps.catalog.models import Variant
from apps.channels.models import ChannelAccount
from apps.workspaces.models import Membership, Workspace

from . import services


@receiver(post_save, sender=Workspace)
def trial_for_new_workspace(sender, instance, created, **kw):
    if created:
        services.start_trial(instance)


# AD-2: the plan's limits are checked wherever the record is created, so no screen or import can go around them.
@receiver(pre_save, sender=Variant)
def limit_skus(sender, instance, **kw):
    if instance._state.adding and not kw.get("raw"):
        services.check_limit(instance.workspace, "skus")


@receiver(pre_save, sender=ChannelAccount)
def limit_channels(sender, instance, **kw):
    if instance._state.adding and not kw.get("raw"):
        services.check_limit(instance.workspace, "channels")


@receiver(pre_save, sender=Membership)
def limit_users(sender, instance, **kw):
    if instance._state.adding and not kw.get("raw"):
        services.check_limit(instance.workspace, "users")
