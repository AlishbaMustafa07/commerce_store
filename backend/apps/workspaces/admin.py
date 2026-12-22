from django.contrib import admin

from .models import Invite, Membership, Workspace

admin.site.register([Workspace, Membership, Invite])
