from connectors.base import BaseConnector


class Connector(BaseConnector):
    channel = "amazon"

    def connect(self, *a, **k):
        raise NotImplementedError("amazon.connect")

    def disconnect(self, *a, **k):
        raise NotImplementedError("amazon.disconnect")

    def import_products(self, *a, **k):
        raise NotImplementedError("amazon.import_products")

    def publish(self, *a, **k):
        raise NotImplementedError("amazon.publish")

    def update_price(self, *a, **k):
        raise NotImplementedError("amazon.update_price")

    def update_stock(self, *a, **k):
        raise NotImplementedError("amazon.update_stock")

    def import_orders(self, *a, **k):
        raise NotImplementedError("amazon.import_orders")

    def send_tracking(self, *a, **k):
        raise NotImplementedError("amazon.send_tracking")
