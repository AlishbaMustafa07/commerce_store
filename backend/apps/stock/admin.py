from django.contrib import admin

from .models import StockLevel, StockMovement

admin.site.register([StockLevel, StockMovement])
