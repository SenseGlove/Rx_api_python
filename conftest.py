"""Keep GUI-opening suites last so the fast unit tests finish first."""

from pathlib import Path

_LAST_SUITES = ("Tests_GUI", "Tests_with_Rx_USB_plugged_in")


def pytest_collection_modifyitems(config, items):
    def suite_rank(item):
        parts = Path(str(item.fspath)).parts
        for index, name in enumerate(_LAST_SUITES):
            if name in parts:
                return (1, index)
        return (0, 0)

    items.sort(key=suite_rank)
