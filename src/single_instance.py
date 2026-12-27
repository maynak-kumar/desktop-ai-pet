"""One running pet per Windows account. A second launch only brings the first one forward."""
import hashlib

from PySide6.QtCore import QLockFile
from PySide6.QtNetwork import QLocalServer, QLocalSocket

from src.config import get_settings_path


class SingleInstance:
    def __init__(self, folder=None):
        base = get_settings_path(folder).parent
        self.name = "DesktopPetAI-" + hashlib.sha256(str(base.resolve()).encode()).hexdigest()[:16]
        self.lock = QLockFile(str(base / "pet.lock"))
        # Never expire by age. Qt still replaces the lock of a process that has died.
        self.lock.setStaleLockTime(0)
        self.server = None

    def acquire(self, wait_ms=1500):
        """False only when another pet is running. Waits briefly for one that is quitting."""
        if self.lock.tryLock(wait_ms):
            return True
        # An unwritable folder must not stop the app from opening.
        return self.lock.error() != QLockFile.LockError.LockFailedError

    def notify(self):
        """Ask the running pet to show itself."""
        socket = QLocalSocket()
        socket.connectToServer(self.name)
        found = socket.waitForConnected(1000)
        if found:
            socket.disconnectFromServer()
        return found

    def listen(self, callback):
        QLocalServer.removeServer(self.name)
        self.server = QLocalServer()

        def connected():
            while (client := self.server.nextPendingConnection()) is not None:
                client.disconnected.connect(client.deleteLater)
                client.disconnectFromServer()
                callback()
        self.server.newConnection.connect(connected)
        return self.server.listen(self.name)

    def release(self):
        if self.server is not None:
            self.server.close()
        self.lock.unlock()
