from abc import ABC, abstractmethod


class BaseConnector(ABC):
    """Every connector exposes the same interface. Connectors only talk to the channel: they return plain
    data and never save anything. The core services save it.

    Normalized product:  {external_id, title, description, brand, images, tags,
                          variants: [{external_id, inventory_item_id, sku, gtin, price, quantity, options, weight}]}
    Normalized order:    {external_id, number, status (new|shipped|cancelled|refunded), ordered_at, currency, total,
                          lines: [{external_id, sku, quantity, price, tax}]}
    """
    channel: str = ""

    def __init__(self, account):
        self.account = account

    @abstractmethod
    def connect(self, **params) -> str:
        """Start connecting. Returns the address to send the seller to for approval."""

    def finish_connect(self, **params):
        raise NotImplementedError

    @abstractmethod
    def disconnect(self): ...

    @abstractmethod
    def import_products(self) -> list: ...

    @abstractmethod
    def publish(self, listing): ...

    @abstractmethod
    def update_price(self, listing_variant_id, price): ...

    @abstractmethod
    def update_stock(self, listing_variant_id, quantity): ...

    @abstractmethod
    def import_orders(self, since=None) -> dict:
        """Returns {"orders": [...], "cursor": "<ISO time to continue from>"}."""

    @abstractmethod
    def send_tracking(self, external_order_id, carrier, tracking, **kwargs): ...
