from connectors.base import BaseConnector


class Connector(BaseConnector):
    channel = "ebay"

    def connect(self, *a, **k):
        raise NotImplementedError("ebay.connect")

    def disconnect(self, *a, **k):
        raise NotImplementedError("ebay.disconnect")

    def import_products(self, *a, **k):
        raise NotImplementedError("ebay.import_products")

    def publish(self, *a, **k):
        raise NotImplementedError("ebay.publish")

    def update_price(self, *a, **k):
        raise NotImplementedError("ebay.update_price")

    def update_stock(self, *a, **k):
        raise NotImplementedError("ebay.update_stock")

    def import_orders(self, *a, **k):
        raise NotImplementedError("ebay.import_orders")

    def send_tracking(self, *a, **k):
        raise NotImplementedError("ebay.send_tracking")
