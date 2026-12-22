from connectors.base import BaseConnector


class Connector(BaseConnector):
    channel = "woocommerce"

    def connect(self, *a, **k):
        raise NotImplementedError("woocommerce.connect")

    def disconnect(self, *a, **k):
        raise NotImplementedError("woocommerce.disconnect")

    def import_products(self, *a, **k):
        raise NotImplementedError("woocommerce.import_products")

    def publish(self, *a, **k):
        raise NotImplementedError("woocommerce.publish")

    def update_price(self, *a, **k):
        raise NotImplementedError("woocommerce.update_price")

    def update_stock(self, *a, **k):
        raise NotImplementedError("woocommerce.update_stock")

    def import_orders(self, *a, **k):
        raise NotImplementedError("woocommerce.import_orders")

    def send_tracking(self, *a, **k):
        raise NotImplementedError("woocommerce.send_tracking")
