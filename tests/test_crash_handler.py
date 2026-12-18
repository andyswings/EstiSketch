"""Tests for crash catching, path scrubbing, fault logs, and GTK4 crash prompt UI."""

from __future__ import annotations

import os
from pathlib import Path
import sys
import threading
import time
from types import SimpleNamespace
import zipfile

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402

from EstiSketch import bug_report, crash_handler  # noqa: E402
from EstiSketch.Dialogs import bug_report_dialog, crash_dialog  # noqa: E402
from EstiSketch.components import Layer, Level  # noqa: E402


def _make_exc_tuple(exc: BaseException):
    try:
        raise exc
    except type(exc):
        return sys.exc_info()


def _make_minimal_canvas() -> SimpleNamespace:
    lvl = Level(id="level_1", name="Main Floor", elevation=0.0, height=96.0)
    layer = Layer(
        id="layer_1",
        name="Walls",
        visible=True,
        locked=False,
        opacity=1.0,
        level_id="level_1",
    )
    return SimpleNamespace(
        config=SimpleNamespace(DEFAULT_UNITS="imperial"),
        levels=[lvl],
        active_level_id="level_1",
        layer_manager=SimpleNamespace(layers=[layer], active_layer_id="layer_1"),
        wall_sets=[],
        rooms=[],
        floor_openings=[],
        doors=[],
        windows=[],
        fixtures=[],
        stairs=[],
        roofs=[],
        polylines=[],
        polyline_sets=[],
        circles=[],
        arcs=[],
        dimensions=[],
        dimension_chains=[],
        texts=[],
        blueprints=[],
        groups=[],
        custom_assets=[],
        tool_mode="select",
        zoom=1.0,
        offset_x=0.0,
        offset_y=0.0,
        undo_stack=[],
        redo_stack=[],
        snap_type="",
        selected_items=[],
        north_angle=0.0,
    )


def test_scrub_user_paths_masks_linux_macos_and_windows_homes() -> None:
    sample = (
        'File "/home/alice/projects/EstiSketch/main.py"\n'
        'File "/Users/bob/Desktop/plan.esk"\n'
        r'File "C:\Users\charlie\AppData\Local\EstiSketch\crashes\x.log"'
    )
    scrubbed = crash_handler.scrub_user_paths(sample, home_dir="/home/alice")
    assert "alice" not in scrubbed
    assert "bob" not in scrubbed
    assert "charlie" not in scrubbed
    assert "~/projects/EstiSketch/main.py" in scrubbed
    assert "~/Desktop/plan.esk" in scrubbed
    assert r"~\AppData\Local\EstiSketch\crashes\x.log" in scrubbed


def test_format_exception_report_writes_log_prunes_and_truncates_tail(tmp_path: Path) -> None:
    crash_dir = tmp_path / "crashes"
    crash_dir.mkdir()
    for idx in range(crash_handler.MAX_SAVED_CRASH_FILES + 4):
        old_log = crash_dir / f"crash_20250101_{idx:06d}.log"
        old_log.write_text(f"old {idx}", encoding="utf-8")
        os.utime(old_log, (1000 + idx, 1000 + idx))

    huge_msg = ("x" * 40_000) + "_TAIL_MARKER"
    exc_type, exc_val, exc_tb = _make_exc_tuple(RuntimeError(huge_msg))
    assert exc_type is not None and exc_val is not None
    report = crash_handler.format_exception_report(
        exc_type,
        exc_val,
        exc_tb,
        crash_dir=crash_dir,
        thread_name="Worker-1",
    )

    assert report.log_path is not None and report.log_path.is_file()
    assert report.is_previous_session is False
    assert "Worker-1" in report.traceback_text
    assert "_TAIL_MARKER" in report.traceback_text
    assert "earlier output truncated" in report.traceback_text
    assert len(report.traceback_text) <= crash_handler.MAX_LOG_CHARS

    saved = list(crash_dir.glob("*.log"))
    assert len(saved) == crash_handler.MAX_SAVED_CRASH_FILES
    assert report.log_path in saved


def test_read_pending_fault_log_reads_archives_and_clears(tmp_path: Path) -> None:
    crash_dir = tmp_path / "crashes"
    crash_dir.mkdir()
    fault_path = crash_handler.get_fault_log_path(crash_dir)
    fault_path.write_text(
        'Fatal Python error: Segmentation fault\nFile "/home/andrew/test.py", line 12\n',
        encoding="utf-8",
    )

    report = crash_handler.read_pending_fault_log(crash_dir)
    assert report is not None
    assert report.is_previous_session is True
    assert "Segmentation fault" in report.traceback_text
    assert "andrew" not in report.traceback_text
    assert report.log_path is not None and report.log_path.is_file()
    assert not fault_path.exists()
    assert crash_handler.read_pending_fault_log(crash_dir) is None


def test_crash_handler_install_reads_previous_fault_before_truncating(tmp_path: Path) -> None:
    crash_dir = tmp_path / "crashes"
    crash_dir.mkdir()
    fault_path = crash_handler.get_fault_log_path(crash_dir)
    fault_path.write_text("Fatal Python error: Abort\nCurrent thread 0x1\n", encoding="utf-8")

    handler = crash_handler.CrashHandler(crash_dir=crash_dir, enable_faulthandler=True)
    try:
        pending = handler.install()
        assert pending is not None
        assert pending.is_previous_session is True
        assert "Abort" in pending.traceback_text
    finally:
        handler.uninstall(clean_exit=True)


def test_crash_handler_deduplicates_and_passes_through_keyboard_interrupt(tmp_path: Path) -> None:
    crash_dir = tmp_path / "crashes"
    received: list[crash_handler.CrashReport] = []
    forwarded_prev: list[str] = []

    orig_sys = sys.excepthook
    orig_thread = threading.excepthook

    def _dummy_sys(exc_type, exc_value, exc_tb) -> None:
        forwarded_prev.append(exc_type.__name__)

    def _dummy_thread(args: threading.ExceptHookArgs) -> None:
        forwarded_prev.append(f"thread:{args.exc_type.__name__}")

    sys.excepthook = _dummy_sys
    threading.excepthook = _dummy_thread
    handler = crash_handler.CrashHandler(
        on_crash=received.append,
        crash_dir=crash_dir,
        enable_faulthandler=False,
    )
    try:
        handler.install()
        exc_type, exc_val, exc_tb = _make_exc_tuple(ValueError("bad value"))
        assert exc_type is not None and exc_val is not None
        sys.excepthook(exc_type, exc_val, exc_tb)
        sys.excepthook(exc_type, exc_val, exc_tb)
        assert len(received) == 1

        kb_type, kb_val, kb_tb = _make_exc_tuple(KeyboardInterrupt())
        assert kb_type is not None and kb_val is not None
        sys.excepthook(kb_type, kb_val, kb_tb)
        assert len(received) == 1
        assert forwarded_prev == ["ValueError", "ValueError", "KeyboardInterrupt"]

        exc_type2, exc_val2, exc_tb2 = _make_exc_tuple(RuntimeError("bg crash"))
        assert exc_type2 is not None and exc_val2 is not None
        threading.excepthook(
            threading.ExceptHookArgs((exc_type2, exc_val2, exc_tb2, threading.current_thread()))
        )
        assert len(received) == 2
        assert "MainThread" in received[1].traceback_text
        assert forwarded_prev[-1] == "thread:RuntimeError"
    finally:
        handler.uninstall(clean_exit=False)
        assert sys.excepthook is _dummy_sys
        assert threading.excepthook is _dummy_thread
        sys.excepthook = orig_sys
        threading.excepthook = orig_thread


def test_crash_handler_reentrancy_guard_prevents_recursion(tmp_path: Path) -> None:
    crash_dir = tmp_path / "crashes"
    calls = 0

    def _reentrant_cb(_report: crash_handler.CrashReport) -> None:
        nonlocal calls
        calls += 1
        exc_type, exc_val, exc_tb = _make_exc_tuple(RuntimeError(f"inner_{calls}"))
        assert exc_type is not None and exc_val is not None
        sys.excepthook(exc_type, exc_val, exc_tb)

    handler = crash_handler.CrashHandler(
        on_crash=_reentrant_cb,
        crash_dir=crash_dir,
        enable_faulthandler=False,
    )
    try:
        handler.install()
        exc_type, exc_val, exc_tb = _make_exc_tuple(RuntimeError("outer"))
        assert exc_type is not None and exc_val is not None
        sys.excepthook(exc_type, exc_val, exc_tb)
        assert calls == 1
    finally:
        handler.uninstall(clean_exit=False)


def test_crash_handler_clean_exit_removes_fault_log(tmp_path: Path) -> None:
    crash_dir = tmp_path / "crashes"
    handler = crash_handler.CrashHandler(crash_dir=crash_dir, enable_faulthandler=True)
    handler.install()
    fault_path = crash_handler.get_fault_log_path(crash_dir)
    assert fault_path.exists()
    handler.uninstall(clean_exit=True)
    assert not fault_path.exists()


def test_bug_report_includes_crash_log_in_markdown_and_zip(tmp_path: Path) -> None:
    canvas = _make_minimal_canvas()
    diag = bug_report.collect_diagnostics(canvas, view_mode="2d")

    plain = bug_report.BugReportInput(title="Normal bug", description="Plain text")
    plain_md = bug_report.format_bug_report_markdown(plain, diag)
    assert "## Crash / Traceback Log" not in plain_md
    assert "Crash log included" not in plain_md

    with_crash = bug_report.BugReportInput(
        title="Crash: ZeroDivisionError",
        description="Clicked button",
        include_screenshot=False,
        crash_log="Traceback (most recent call last):\nZeroDivisionError: division by zero\n",
    )
    crash_md = bug_report.format_bug_report_markdown(with_crash, diag)
    assert "## Crash / Traceback Log" in crash_md
    assert "ZeroDivisionError: division by zero" in crash_md
    assert "- Crash log included: `True`" in crash_md

    bundle = bug_report.write_bug_report_bundle(
        tmp_path / "crash_bundle.zip",
        report_input=with_crash,
        diagnostics=diag,
    )
    with zipfile.ZipFile(bundle, "r") as zf:
        assert "crash.log" in zf.namelist()
        assert "ZeroDivisionError: division by zero" in zf.read("crash.log").decode("utf-8")


def test_crash_dialog_and_prefilled_bug_report_dialog_smoke(tmp_path: Path) -> None:
    canvas = _make_minimal_canvas()
    report = crash_handler.CrashReport(
        title="Crash: ValueError: bad wall",
        summary="ValueError: bad wall",
        traceback_text="Traceback:\nValueError: bad wall\n",
        log_path=tmp_path / "crash.log",
        is_previous_session=False,
        timestamp_utc=f"{time.time()}",
    )

    reported: list[crash_handler.CrashReport] = []
    quit_called: list[bool] = []
    dlg = crash_dialog.create_crash_dialog(
        None,
        report,
        on_report=reported.append,
        on_quit=lambda: quit_called.append(True),
    )
    assert isinstance(dlg, Gtk.Window)

    def _find_button(widget: Gtk.Widget, label: str) -> Gtk.Button | None:
        if isinstance(widget, Gtk.Button) and widget.get_label() == label:
            return widget
        child = widget.get_first_child()
        while child is not None:
            found = _find_button(child, label)
            if found is not None:
                return found
            child = child.get_next_sibling()
        return None

    report_btn = _find_button(dlg, "Report Crash...")
    assert report_btn is not None
    report_btn.emit("clicked")
    assert reported == [report]
    assert quit_called == []

    br_dlg = bug_report_dialog.create_bug_report_dialog(
        None,
        canvas=SimpleNamespace(**vars(canvas), on_draw=lambda *_a: None),
        view_mode="2d",
        initial_title=report.title,
        initial_description="Crashed here",
        initial_crash_log=report.traceback_text,
        window_title="Report a Crash",
    )
    assert br_dlg.get_title() == "Report a Crash"
    br_dlg.destroy()
