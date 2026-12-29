"""run_vtune.ps1 must target real examples and avoid Ctrl+C killing the shell."""

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
PROFILING = REPO_ROOT / "internal" / "internal_dev_scripts" / "profiling"
RUN_VTUNE = PROFILING / "run_vtune.ps1"


def test_profile_examples_exist():
    assert (REPO_ROOT / "examples" / "main_example.py").is_file()
    assert (REPO_ROOT / "examples" / "main_no_gui.py").is_file()


def test_run_vtune_defaults_to_examples():
    text = RUN_VTUNE.read_text(encoding="utf-8")
    assert 'Join-Path $RepoRoot "examples\\main_example.py"' in text
    assert 'Join-Path $RepoRoot "examples\\main_no_gui.py"' in text


def test_run_vtune_avoids_shared_console_ctrl_c_kill():
    text = RUN_VTUNE.read_text(encoding="utf-8")
    assert "Open-VtuneGui" in text
    assert "CancelKeyPress" in text
    assert "Start-Process" in text
    assert "-command stop" in text
    assert "STATUS_CONTROL_C_EXIT" in text
    # Same-console & vtune is what lets Ctrl+C kill powershell (Cursor exit code 2).
    assert "Invoke-Vtune" in text
    assert "& $Vtune @allArgs" not in text


def test_old_vtune_profile_wrappers_removed():
    assert not (PROFILING / "vtune_profile_gui.py").exists()
    assert not (PROFILING / "vtune_profile_no_gui.py").exists()
