"""Shared HTTP helper for connectors. Turns channel problems into a few clear error types."""
import ipaddress
import socket
from urllib.parse import urlparse

import requests


class ChannelError(Exception):
    """A problem talking to a channel. Retried with increasing waits unless retryable is False."""
    retryable = True


class ChannelAuthError(ChannelError):
    """The channel no longer accepts our access. The seller must reconnect."""
    retryable = False


class ChannelRequestError(ChannelError):
    """The channel refused this request as it is. Trying again will not help."""
    retryable = False
    status_code = None
    body = ""  # the channel's own answer, so a connector can read its error list


class RateLimited(ChannelError):
    def __init__(self, message="The channel asked us to slow down.", retry_after=30):
        super().__init__(message)
        self.retry_after = retry_after


def assert_public_https_url(url: str):
    """Sellers give us a store address and we call it from our server, so only public https
    addresses are allowed (never localhost or private networks)."""
    p = urlparse(url)
    if p.scheme != "https" or not p.hostname:
        raise ChannelRequestError("The store address must start with https://")
    try:
        infos = socket.getaddrinfo(p.hostname, p.port or 443, proto=socket.IPPROTO_TCP)
    except socket.gaierror:
        raise ChannelRequestError("We could not find that store address.")
    for info in infos:
        if not ipaddress.ip_address(info[4][0]).is_global:
            raise ChannelRequestError("That store address is not allowed.")


def call(method, url, *, timeout=(5, 30), **kwargs):
    kwargs.setdefault("allow_redirects", False)
    try:
        r = requests.request(method, url, timeout=timeout, **kwargs)
    except requests.exceptions.SSLError:
        raise ChannelRequestError("The store's security certificate is invalid or has expired.")
    except requests.exceptions.Timeout:
        raise ChannelError("The store took too long to answer.")
    except requests.exceptions.ConnectionError:
        raise ChannelError("We could not reach the store.")
    code = r.status_code
    if code == 401:
        raise ChannelAuthError("The channel rejected our access. Please reconnect.")
    if code == 403:
        raise ChannelAuthError("The channel blocked the request. Check permissions, or a firewall or security plugin on the store.")
    if code == 429:
        raise RateLimited(retry_after=int(r.headers.get("Retry-After", 30) or 30))
    if 300 <= code < 400:
        raise ChannelRequestError("The store redirected the request. Use the exact https address of the store.")
    if 400 <= code < 500:
        err = ChannelRequestError(f"The channel refused the request ({code}): {r.text[:200]}")
        err.status_code, err.body = code, r.text
        raise err
    if code >= 500:
        raise ChannelError(f"The channel had a problem ({code}).")
    return r
