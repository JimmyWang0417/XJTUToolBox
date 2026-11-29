"""Exercise a QFluentWidgets menu tooltip on an actual Qt window backend."""

import argparse
import importlib.util
import json
import os
from pathlib import Path
import platform
import signal
import struct
import subprocess
import sys


RESULT_PREFIX = "NATIVE_TOOLTIP_RESULT "
COMPATIBILITY_MODULE = Path(__file__).resolve().parents[1] / "app/utils/linux_compat.py"


def probe(backend, candidate):
    from PyQt5.QtCore import QEvent, QPoint, QSysInfo, Qt, qVersion
    from PyQt5.QtGui import QHelpEvent
    from PyQt5.QtTest import QTest
    from PyQt5.QtWidgets import QApplication, QStyleOptionViewItem, QWidget
    from qfluentwidgets import Action, RoundMenu
    from qfluentwidgets.components.widgets.menu import MenuAnimationType

    def wait_for(predicate, message):
        for _ in range(60):
            if predicate():
                return
            QTest.qWait(50)
        raise AssertionError(message)

    app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    assert app.platformName() == backend, app.platformName()
    print(
        f"{platform.platform()} | Python {platform.python_version()} | "
        f"{struct.calcsize('P') * 8}-bit | Qt {qVersion()} "
        f"({QSysInfo.buildCpuArchitecture()}) | backend={backend}",
        flush=True,
    )

    if candidate:
        spec = importlib.util.spec_from_file_location("linux_compat", COMPATIBILITY_MODULE)
        compat = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(compat)
        compat.apply_wayland_menu_tooltip_patch(app.platformName())

    window = QWidget()
    window.resize(460, 320)
    window.move(app.primaryScreen().availableGeometry().topLeft() + QPoint(40, 40))
    window.show()
    wait_for(window.windowHandle().isExposed, "The main window was not exposed by Qt")

    menu = RoundMenu(parent=window)
    if backend == "wayland":
        # Use a non-grabbing xdg_popup where no physical pointer is available.
        menu.setWindowFlags((menu.windowFlags() & ~Qt.WindowType_Mask) | Qt.ToolTip)
    action = Action("Menu item", menu)
    action.setToolTip("Menu item help")
    menu.addAction(action)
    menu.exec(window.mapToGlobal(QPoint(25, 40)), aniType=MenuAnimationType.NONE)
    wait_for(lambda: menu.isVisible() and menu.windowHandle().isExposed(), "Menu was not exposed")
    print("MENU_READY", flush=True)

    view = menu.view
    item = view.item(0)
    position = view.visualItemRect(item).center()
    event = QHelpEvent(QEvent.ToolTip, position, view.viewport().mapToGlobal(position))
    delegate = view.itemDelegate()
    assert delegate.helpEvent(event, view, QStyleOptionViewItem(), view.indexFromItem(item))
    tooltip = delegate.tooltipDelegate._tooltip
    wait_for(
        lambda: tooltip.isVisible() and tooltip.windowHandle().isExposed(),
        "Tooltip was not exposed",
    )
    expected_type = Qt.ToolTip if backend == "wayland" and candidate else Qt.Tool
    assert tooltip.windowType() == expected_type, tooltip.windowType()
    assert tooltip.text() == "Menu item help"
    assert app.primaryScreen().availableGeometry().contains(tooltip.geometry()), tooltip.geometry()
    flags = int(tooltip.windowFlags())

    QApplication.sendEvent(view, QEvent(QEvent.Leave))
    wait_for(tooltip.isHidden, "Tooltip stayed visible after the pointer left")
    assert menu.isVisible(), "The menu closed along with the tooltip"
    menu.close()
    wait_for(menu.isHidden, "The menu did not close")

    print(
        RESULT_PREFIX + json.dumps({
            "backend": app.platformName(),
            "qt": qVersion(),
            "cpu": QSysInfo.buildCpuArchitecture(),
            "flags": flags,
            "text": tooltip.text(),
            "window_type": int(expected_type),
        }),
        flush=True,
    )
    window.close()


def run_variant(backend, variant):
    environment = dict(os.environ, QT_QPA_PLATFORM=backend, PYTHONFAULTHANDLER="1", PYTHONUTF8="1")
    result = subprocess.run(
        [sys.executable, __file__, backend, "--child", variant],
        env=environment,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=25,
    )
    print(f"{variant} exit={result.returncode}", flush=True)
    print(result.stdout, end="")
    print(result.stderr, end="")
    if (
        backend == "wayland"
        and variant == "original"
        and result.returncode == -signal.SIGSEGV
        and "MENU_READY" in result.stdout
        and "in showToolTip" in result.stderr
    ):
        print("Original Qt Wayland tooltip crash reproduced")
        return None

    result.check_returncode()
    return next(
        json.loads(line.removeprefix(RESULT_PREFIX))
        for line in result.stdout.splitlines()
        if line.startswith(RESULT_PREFIX)
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("backend", choices=("windows", "cocoa", "xcb", "wayland"))
    parser.add_argument("--bits", type=int, default=64)
    parser.add_argument("--machine")
    parser.add_argument("--child", choices=("original", "candidate"))
    args = parser.parse_args()
    if args.child:
        probe(args.backend, args.child == "candidate")
        return

    assert struct.calcsize("P") * 8 == args.bits, platform.architecture()
    if args.machine:
        assert platform.machine() == args.machine, platform.machine()

    original = run_variant(args.backend, "original")
    candidate = run_variant(args.backend, "candidate")
    if args.backend != "wayland":
        assert candidate == original, (original, candidate)
    print(f"Native {args.backend} tooltip checks passed")


if __name__ == "__main__":
    main()
