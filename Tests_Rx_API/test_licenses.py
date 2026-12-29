"""Rx_API and SG_FastCom ship MIT licenses."""

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
MIT_MARKERS = (
    "MIT License",
    "Permission is hereby granted, free of charge",
    'The above copyright notice and this permission notice shall be included',
)


def _assert_mit(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    for marker in MIT_MARKERS:
        assert marker in text, f"{path} missing MIT marker: {marker}"


def test_rx_api_has_mit_license():
    _assert_mit(REPO_ROOT / "LICENSE.txt")


def test_sg_fastcom_has_mit_license():
    _assert_mit(REPO_ROOT / "SG_FastCom" / "LICENSE.txt")
