from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication

from src.ui import LobbyWindow


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("程式架構互動教學平台")

    lobby = LobbyWindow()
    lobby.show()

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
