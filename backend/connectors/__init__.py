from importlib import import_module


def get_connector(channel: str):
    """Core services never call a channel directly; they go through its connector."""
    return import_module(f"connectors.{channel}").Connector
