from connectors.base import BaseConnector


class Connector(BaseConnector):
    channel = "bestbuy"

    def connect(self, *a, **k):
        raise NotImplementedError("bestbuy.connect")

    def disconnect(self, *a, **k):
        raise NotImplementedError("bestbuy.disconnect")

    def import_products(self, *a, **k):
        raise NotImplementedError("bestbuy.import_products")

    def publish(self, *a, **k):
        raise NotImplementedError("bestbuy.publish")

    def update_price(self, *a, **k):
        raise NotImplementedError("bestbuy.update_price")

    def update_stock(self, *a, **k):
        raise NotImplementedError("bestbuy.update_stock")

    def import_orders(self, *a, **k):
        raise NotImplementedError("bestbuy.import_orders")

    def send_tracking(self, *a, **k):
        raise NotImplementedError("bestbuy.send_tracking")
