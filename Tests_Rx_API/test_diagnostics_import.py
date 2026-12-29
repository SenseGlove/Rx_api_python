"""Smoke tests for RX diagnostics package location after move."""

from pathlib import Path


def test_diagnostics_package_importable():
    from Rx_API.diagnostics import rx_diagnostics_classes

    assert hasattr(rx_diagnostics_classes, "Rx_Diagnostics_Window")


def test_diagnostics_layout():
    root = Path(__file__).resolve().parents[1]
    assert (root / "examples" / "rx_diagnostics.py").is_file()
    assert (root / "Rx_API" / "diagnostics" / "rx_diagnostics_classes.py").is_file()
    assert (root / "Rx_API" / "diagnostics" / "__init__.py").is_file()
    assert (root / "internal" / "PyInstaller_spec_files" / "rx_diagnostics.spec").is_file()
    assert not (root / "examples" / "diagnostics").exists()
