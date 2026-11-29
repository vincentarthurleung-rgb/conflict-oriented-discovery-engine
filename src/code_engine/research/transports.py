"""Explicit replay of external transport bytes, never precomputed scientific stages."""
from pathlib import Path
import base64, http.client, io, json
from .storage import digest

class RecordedTransport:
    fixture = True
    offline = True
    def __init__(self, path):
        self.path = Path(path).resolve(); self.data = json.loads(self.path.read_text())
        if self.data.get("schema_version") != "research_transport_recording_v1":
            raise ValueError("explicit_external_transport_recording_required")
    def search_page(self, query, *, cursor, page_size):
        key = digest({"query": query, "cursor": cursor, "page_size": page_size})
        return self.data["search_pages"][key]
    def metadata(self, record):
        return self.data["metadata"][digest(record)]
    def send(self, provider, body):
        key = digest({"provider": provider.casefold(), "body": body})
        return self.data["model_responses"][key]
    def open(self, url, *, timeout):
        raw = base64.b64decode(self.data["http_responses"][url], validate=True)
        class Socket:
            def makefile(self, mode): return io.BytesIO(raw)
        response = http.client.HTTPResponse(Socket()); response.begin()
        return response
