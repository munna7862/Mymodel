"""Restrict research disclosure on the unauthenticated local chat API."""

from starlette.requests import HTTPConnection


def local_chat(connection: HTTPConnection) -> bool:
    client = connection.client
    if not client or client.host not in {"127.0.0.1", "::1", "testclient"}:
        return False
    origin = connection.headers.get("origin")
    if origin is None:
        return True
    scheme = "https" if connection.url.scheme in {"https", "wss"} else "http"
    return (connection.url.hostname in {"127.0.0.1", "localhost", "::1"}
            and origin == f"{scheme}://{connection.url.netloc}")
