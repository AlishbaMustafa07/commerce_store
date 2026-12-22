from django.contrib import admin

from .models import Order, OrderLine, Shipment

admin.site.register([Order, OrderLine, Shipment])
