from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..client import IBWebClient


class Service:
    """A group of endpoints. `http` is the shared Session; `client` gives access to sibling services."""

    def __init__(self, client: IBWebClient) -> None:
        self.client, self.http = client, client.session

    def __repr__(self) -> str:
        return f"{type(self).__name__}()"
