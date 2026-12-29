"""File logging keeps one handle open across SG_logger write paths."""

from pathlib import Path

from Rx_API.SG_logger import Class_SGLogger_use_singleton


def _logger_with_file(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    logger = Class_SGLogger_use_singleton()
    logger.set_console_level(logger.CRITICAL)
    logger.set_enable_colors(False)
    logger.enable_file_logging(str(tmp_path / "sg_logger_test.log"))
    return logger


def test_enable_file_logging_opens_handle(tmp_path, monkeypatch):
    logger = _logger_with_file(tmp_path, monkeypatch)
    try:
        assert logger._log_file is not None
        assert not logger._log_file.closed
    finally:
        logger.disable_file_logging()


def test_log_direct_reuses_open_handle(tmp_path, monkeypatch):
    logger = _logger_with_file(tmp_path, monkeypatch)
    try:
        handle = logger._log_file
        logger._log_direct("first", logger.USER_INFO)
        logger._log_direct("second", logger.USER_INFO)
        assert logger._log_file is handle
        assert not handle.closed
        text = Path(logger.log_file_path).read_text()
        assert "first" in text
        assert "second" in text
    finally:
        logger.disable_file_logging()


def test_all_file_write_paths_reuse_open_handle(tmp_path, monkeypatch):
    logger = _logger_with_file(tmp_path, monkeypatch)
    try:
        handle = logger._log_file
        logger._log_direct("direct", logger.INFO)
        logger._log_traceback_internal("trace-internal", logger.ERROR)
        logger._log_bundled_message("bundled", logger.USER_INFO, 3, 1.5)
        logger.log_with_traceback("trace-public", level=logger.ERROR)
        assert logger._log_file is handle
        assert not handle.closed
        text = Path(logger.log_file_path).read_text()
        assert "direct" in text
        assert "trace-internal" in text
        assert "bundled" in text
        assert "trace-public" in text
    finally:
        logger.disable_file_logging()


def test_disable_file_logging_closes_handle(tmp_path, monkeypatch):
    logger = _logger_with_file(tmp_path, monkeypatch)
    handle = logger._log_file
    logger._log_direct("before-disable", logger.USER_INFO)
    logger.disable_file_logging()
    assert handle.closed
    assert logger._log_file is None
    logger._log_direct("after-disable", logger.USER_INFO)
    text = Path(logger.log_file_path).read_text()
    assert "before-disable" in text
    assert "after-disable" not in text


def test_reenable_file_logging_opens_new_handle(tmp_path, monkeypatch):
    logger = _logger_with_file(tmp_path, monkeypatch)
    first = logger._log_file
    logger.enable_file_logging(str(tmp_path / "sg_logger_test_2.log"))
    try:
        assert first.closed
        assert logger._log_file is not first
        assert not logger._log_file.closed
        logger._log_direct("second-file", logger.USER_INFO)
        text = Path(logger.log_file_path).read_text()
        assert "second-file" in text
    finally:
        logger.disable_file_logging()
