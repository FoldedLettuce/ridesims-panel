"""Loopback server the native-host relay connects to (Qt side of the sim link)."""

import json
from typing import List

from PySide6.QtCore import QObject, Signal
from PySide6.QtNetwork import QHostAddress, QTcpServer, QTcpSocket

from .nmhost import PORT


class SimLinkServer(QObject):
    message = Signal(dict)       # one JSON message from the add-on
    clients_changed = Signal(int)

    def __init__(self, parent=None, port: int = PORT) -> None:
        super().__init__(parent)
        self.port = port
        self._server = QTcpServer(self)
        self._server.newConnection.connect(self._accept)
        self._clients: List[QTcpSocket] = []
        self._buf = {}
        self.error = ""

    def start(self) -> bool:
        if self._server.isListening():
            return True
        ok = self._server.listen(QHostAddress.LocalHost, self.port)
        self.error = "" if ok else self._server.errorString()
        return ok

    def stop(self) -> None:
        for c in list(self._clients):
            c.abort()
        self._server.close()

    @property
    def client_count(self) -> int:
        return len(self._clients)

    def send(self, msg: dict) -> None:
        data = (json.dumps(msg) + "\n").encode()
        for c in self._clients:
            c.write(data)

    def _accept(self) -> None:
        while self._server.hasPendingConnections():
            c = self._server.nextPendingConnection()
            self._clients.append(c)
            self._buf[c] = b""
            c.readyRead.connect(lambda c=c: self._read(c))
            c.disconnected.connect(lambda c=c: self._gone(c))
            self.clients_changed.emit(len(self._clients))

    def _read(self, c: QTcpSocket) -> None:
        self._buf[c] = self._buf.get(c, b"") + bytes(c.readAll())
        *lines, self._buf[c] = self._buf[c].split(b"\n")
        for line in lines:
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            if isinstance(msg, dict):
                self.message.emit(msg)

    def _gone(self, c: QTcpSocket) -> None:
        if c in self._clients:
            self._clients.remove(c)
            self._buf.pop(c, None)
            c.deleteLater()
            self.clients_changed.emit(len(self._clients))
