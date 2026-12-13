from __future__ import annotations

import logging
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from contextlib import suppress
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, unquote, urlparse

from app_support.pcloud.api import PCloudRefused
from app_support.pcloud.fetching import BEING_READ, CHUNK_BYTES, Entry, Fetcher, NotInPCloud
from app_support.pcloud.spans import asked_span
from app_support.threading_utils import start_daemon_thread

logger = logging.getLogger(__name__)

READ_AHEAD_CHUNKS = 8
FILES_READ_AHEAD_AT_ONCE = 8
AN_UNREACHABLE_PCLOUD_IS_ASKED_AGAIN_EVERY_S = 0.5
AN_UNREACHABLE_PCLOUD_IS_WAITED_FOR_S = 30
_A_LOCAL_COPY_IS_SENT_THIS_MUCH_AT_A_TIME = 1024 * 1024
_MEGABYTE = 1024 * 1024
_ThePlayerLeft = ConnectionError


class LoopbackServer:
    def __init__(self, fetcher: Fetcher, *, chunk_bytes: int = CHUNK_BYTES,
                 local_copy_of: Callable[[str], Path | None] = lambda _cloud_path: None,
                 now: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep) -> None:
        self._fetcher, self._chunk_bytes, self._local_copy_of = fetcher, chunk_bytes, local_copy_of
        self._now, self._sleep = now, sleep
        self._read_ahead: OrderedDict[str, None] = OrderedDict()
        self._lock = threading.Lock()
        self._server = ThreadingHTTPServer(("127.0.0.1", 0), _handler_for(self))
        self._server.daemon_threads = True

    def __enter__(self) -> LoopbackServer:
        start_daemon_thread(target=self._server.serve_forever, kwargs={"poll_interval": 0.05}, name="pcloud-loopback")
        return self

    def __exit__(self, *_exc) -> None:
        self._server.shutdown()
        self._server.server_close()

    def url_for(self, cloud_path: str) -> str:
        return f"http://127.0.0.1:{self._server.server_port}/{quote(cloud_path.lstrip('/'))}"

    def answer(self, handler: BaseHTTPRequestHandler, cloud_path: str) -> None:
        with suppress(_ThePlayerLeft):
            self._answer(handler, cloud_path)

    def _answer(self, handler: BaseHTTPRequestHandler, cloud_path: str) -> None:
        began = self._now()
        try:
            entry = self._entry_once_pcloud_is_reached(cloud_path, give_up_at=began + AN_UNREACHABLE_PCLOUD_IS_WAITED_FOR_S)
        except NotInPCloud:
            self._answer_from_this_computer(handler, self._local_copy_of(cloud_path))
            return
        except PCloudRefused as refused:
            handler.send_error(502, str(refused))
            return
        except OSError as unreached:
            logger.warning("Could not reach pCloud to open %s for its player: %s", cloud_path, unreached)
            handler.send_error(503, "pCloud could not be reached")
            return
        start, stop = _begun(handler, entry.size)
        sent = {True: 0, False: 0}
        first_byte_after_s = None
        for index in entry.chunks_holding(start, stop, self._chunk_bytes):
            begins = index * self._chunk_bytes
            self._plan_what_follows(entry, index)
            held = self._fetcher.holds(entry, index)
            try:
                data = self._fetcher.chunk(entry, index)
            except OSError as failed:
                logger.warning("Could not fetch %s for its player: %s", entry.path, failed)
                return
            piece = data[max(start, begins) - begins:min(stop, begins + len(data)) - begins]
            handler.wfile.write(piece)
            if first_byte_after_s is None:
                first_byte_after_s = self._now() - began
            sent[held] += len(piece)
        logger.info("pCloud gave %s bytes %d-%d: %.1f MB from the cache, %.1f MB fetched, the first byte after %d ms",
                    entry.path.rsplit("/", 1)[-1], start, stop - 1, sent[True] / _MEGABYTE, sent[False] / _MEGABYTE,
                    round((first_byte_after_s or 0.0) * 1000))

    def _entry_once_pcloud_is_reached(self, cloud_path: str, *, give_up_at: float) -> Entry:
        while True:
            try:
                return self._fetcher.entry(cloud_path)
            except OSError:
                if self._now() >= give_up_at:
                    raise
                self._sleep(AN_UNREACHABLE_PCLOUD_IS_ASKED_AGAIN_EVERY_S)

    @staticmethod
    def _answer_from_this_computer(handler: BaseHTTPRequestHandler, local: Path | None) -> None:
        if local is None or not local.is_file():
            handler.send_error(404, "pCloud has no such file")
            return
        start, stop = _begun(handler, local.stat().st_size)
        with local.open("rb") as file:
            file.seek(start)
            while start < stop:
                piece = file.read(min(_A_LOCAL_COPY_IS_SENT_THIS_MUCH_AT_A_TIME, stop - start))
                handler.wfile.write(piece)
                start += len(piece)

    def _plan_what_follows(self, entry: Entry, index: int) -> None:
        owner = f"reading {entry.key}"
        following = entry.chunks_holding((index + 1) * self._chunk_bytes, (index + 1 + READ_AHEAD_CHUNKS) * self._chunk_bytes,
                                         self._chunk_bytes)
        self._fetcher.plan(owner, [(entry, later) for later in following], urgency=BEING_READ)
        with self._lock:
            self._read_ahead[owner] = None
            self._read_ahead.move_to_end(owner)
            dropped = [self._read_ahead.popitem(last=False)[0]
                       for _ in range(len(self._read_ahead) - FILES_READ_AHEAD_AT_ONCE)]
        for stale in dropped:
            self._fetcher.plan(stale, [])


def _begun(handler: BaseHTTPRequestHandler, size: int) -> tuple[int, int]:
    asked = handler.headers.get("Range")
    start, stop = asked_span(asked, size)
    handler.send_response(206 if asked else 200)
    handler.send_header("Accept-Ranges", "bytes")
    handler.send_header("Content-Length", str(stop - start))
    if asked:
        handler.send_header("Content-Range", f"bytes {start}-{stop - 1}/{size}")
    handler.end_headers()
    return start, stop


def _handler_for(server: LoopbackServer) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            server.answer(self, "/" + unquote(urlparse(self.path).path.lstrip("/")))

        def log_message(self, *_args) -> None:
            pass

    return Handler
