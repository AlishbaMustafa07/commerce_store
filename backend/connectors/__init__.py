from importlib import import_module

# Connectors that are built. The others fail clearly instead of half-working.
IMPLEMENTED = ("woocommerce", "shopify", "ebay", "amazon", "bestbuy")


def get_connector(channel: str):
    """Core services never call a channel directly; they go through its connector."""
    return import_module(f"connectors.{channel}").Connector
