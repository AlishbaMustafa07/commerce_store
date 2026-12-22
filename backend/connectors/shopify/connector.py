from connectors.base import BaseConnector


class Connector(BaseConnector):
    channel = "shopify"

    def connect(self, *a, **k):
        raise NotImplementedError("shopify.connect")

    def disconnect(self, *a, **k):
        raise NotImplementedError("shopify.disconnect")

    def import_products(self, *a, **k):
        raise NotImplementedError("shopify.import_products")

    def publish(self, *a, **k):
        raise NotImplementedError("shopify.publish")

    def update_price(self, *a, **k):
        raise NotImplementedError("shopify.update_price")

    def update_stock(self, *a, **k):
        raise NotImplementedError("shopify.update_stock")

    def import_orders(self, *a, **k):
        raise NotImplementedError("shopify.import_orders")

    def send_tracking(self, *a, **k):
        raise NotImplementedError("shopify.send_tracking")
