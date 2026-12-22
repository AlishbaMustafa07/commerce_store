from django.contrib import admin

from .models import Listing, ListingVariant

admin.site.register([Listing, ListingVariant])
