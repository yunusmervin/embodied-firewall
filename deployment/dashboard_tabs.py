"""Pair local administrator tabs without passing credentials across origins."""
from urllib.parse import urlsplit

from playwright.sync_api import Error


def pair_tabs(simulation, onboard):
    if simulation.context is not onboard.context:
        raise ValueError("expected the same isolated Edge context")
    urls = [page.url for page in (simulation, onboard)]
    for url in urls:
        parts = urlsplit(url)
        if (parts.scheme != "http" or parts.hostname != "127.0.0.1" or not parts.port
                or parts.path != "/" or parts.username or parts.password or parts.query or parts.fragment):
            raise ValueError("expected a loopback dashboard")
    if urls[0] == urls[1]:
        raise ValueError("expected two dashboard origins")

    def bind(page, target):
        source_url, target_url = page.url, target.url

        def focus(source):
            if (source["frame"] != page.main_frame or page.url != source_url
                    or target.is_closed() or target.url != target_url):
                return False
            try:
                target.bring_to_front()
                return True
            except Error:
                return False

        page.expose_binding("efwFocusPeer", focus)

    bind(simulation, onboard)
    bind(onboard, simulation)
