from __future__ import annotations

import gi
import json
import os
from pathlib import Path
import sys
import threading
from typing import Callable, Optional
import warnings
import xml.etree.ElementTree as ET
import zipfile
gi.require_version('Gtk', '4.0')
from gi.repository import Gtk, Gdk, Gio, GLib, GdkPixbuf, GObject
from .version import VIDEO_TUTORIALS_URL, WEBSITE_URL, __version__  # noqa: E402
from .measurement_utils import UNIT_SYSTEMS, set_unit_system  # noqa: E402
from .autosave import AutoSaveManager, RecoveryEntry  # noqa: E402
from .crash_handler import CrashHandler, CrashReport  # noqa: E402
from .project_io import save_project, open_project
from .sample_projects import SampleProject, discover_sample_projects, find_sample_by_id  # noqa: E402
from .sh3d_exporter import export_sh3d  # noqa: E402
from .sh3d_importer import apply_sh3d_import_to_canvas, import_sh3d  # noqa: E402
from .file_menu import (  # noqa: E402
    HeaderMenus,
    build_macos_menubar,
    create_header_menus,
    refresh_header_menus,
)
from .Dialogs.properties_dock import PropertiesDock
from .Dialogs import about_dialog
from .Dialogs import help_dialog
from .Dialogs import settings_ui
from .Dialogs.addon_manager_dialog import AddonManagerDialog  # noqa: E402
from .Dialogs.url_launcher import open_external_url  # noqa: E402
from .Dialogs.window_utils import (  # noqa: E402
    defer_after_popover,
    present_child_window,
    release_file_dialog,
    retain_file_dialog,
)
from .Dialogs.splash_screen import SplashScreen  # noqa: E402
from .Dialogs.welcome_panel import WelcomePanel  # noqa: E402
from .welcome_content import WelcomeTemplateItem  # noqa: E402
from .Dialogs import recovery_dialog  # noqa: E402
from .Dialogs.update_dialog import (  # noqa: E402
    UpdateNotificationDialog,
    show_update_status_dialog,
)
from .Dialogs.sample_projects_dialog import SampleProjectsDialog  # noqa: E402
from .Dialogs import bug_report_dialog  # noqa: E402
from .Dialogs import crash_dialog  # noqa: E402
from .Dialogs import image_export_dialog  # noqa: E402
from .Dialogs import summary_panel  # noqa: E402
from .Dialogs import building_units_dialog  # noqa: E402
from .Dialogs import layout_checks_dialog
from .Dialogs import wall_cleanup_dialog  # noqa: E402
from .Dialogs.mcp_dialog import show_mcp_dialog  # noqa: E402
from .Dialogs.file_dialogs import open_file_dialog  # noqa: E402
from . import basic_print  # noqa: E402
from .Canvas import canvas_area
from .Canvas.project_reset import reset_canvas_content
from .components import CustomAsset
from . import toolbar
from . import config
from .ui.command_palette import CommandPaletteDialog  # noqa: E402
from .guided_tour import should_auto_start_tour  # noqa: E402
from .ui.guided_tour_overlay import GuidedTourOverlay  # noqa: E402
from .ui.command_registry import build_command_catalog  # noqa: E402
from .ui.context_action_bar import ContextActionBar  # noqa: E402
from .ui.icons import ensure_icon_theme_registered  # noqa: E402
from .mcp import LocalMcpHttpServer, McpSession, build_mcp_server  # noqa: E402
from . import blender_bridge
from .blender_bridge.live_delta import DeltaWatcher, apply_live_delta
from . import esk_archive
from . import native_3d
from .pro_license_migration import migrate_pro_license_for_version  # noqa: E402
from .update_checker import (  # noqa: E402
    UpdateCheckResult,
    check_for_update,
    should_notify_update,
)
from .plugins import (  # noqa: E402
    BrandingSpec,
    CommandSpec,
    PluginContext,
    PluginManager,
    PluginMetadata,
    discover_startup_branding,
    set_active_plugin_manager,
)
from .View3D import PhotoRenderDialog, Viewport3DWidget
from .viewport_state import (  # noqa: E402
    apply_canvas_viewport,
    read_canvas_viewport,
    resolve_project_viewport_on_open,
    save_project_viewport,
)
from types import SimpleNamespace

DEFAULT_DEMO_REPLAY_PATH = "examples/demo_houses/simple_two_story_colonial.esk"
APP_ID = "io.github.andyswings.EstiSketch"


def parse_cli_args(argv: list[str]) -> SimpleNamespace:
    """Parse EstiSketch CLI flags (``--version``, ``--demo-replay``, ``--demo-speed``)."""
    show_version = False
    demo_replay_path: str | None = None
    demo_speed = 1.0
    demo_exit_on_finish = False

    idx = 0
    n = len(argv)
    while idx < n:
        arg = argv[idx]
        if arg in ("--version", "-V"):
            show_version = True
        elif arg == "--demo-replay":
            if idx + 1 < n and not argv[idx + 1].startswith("-"):
                demo_replay_path = argv[idx + 1]
                idx += 1
            else:
                demo_replay_path = DEFAULT_DEMO_REPLAY_PATH
        elif arg.startswith("--demo-replay="):
            raw_val = arg.split("=", 1)[1].strip()
            demo_replay_path = raw_val or DEFAULT_DEMO_REPLAY_PATH
        elif arg == "--demo-speed":
            if idx + 1 < n:
                try:
                    demo_speed = float(argv[idx + 1])
                except ValueError:
                    demo_speed = 1.0
                idx += 1
        elif arg.startswith("--demo-speed="):
            try:
                demo_speed = float(arg.split("=", 1)[1].strip())
            except ValueError:
                demo_speed = 1.0
        elif arg == "--demo-exit-on-finish":
            demo_exit_on_finish = True
        idx += 1

    demo_speed = max(0.25, min(8.0, float(demo_speed)))
    return SimpleNamespace(
        show_version=show_version,
        demo_replay_path=demo_replay_path,
        demo_speed=demo_speed,
        demo_exit_on_finish=demo_exit_on_finish,
    )


def format_window_title(
    app_name: str,
    filepath: str | None = None,
    display_name: str | None = None,
    is_dirty: bool = False,
) -> str:
    """Build the main window title combining active project name and app name.

    Args:
        app_name: Base application name (typically ``"EstiSketch"``).
        filepath: Active saved project file path, if any.
        display_name: Fallback project display name for unsaved/imported or
            sample projects when ``filepath`` is unset.
        is_dirty: Whether the project currently has unsaved modifications.

    Returns:
        Formatted window title string such as ``"plan — EstiSketch"`` or
        ``"*Untitled — EstiSketch"``.
    """
    base_app = (app_name or "EstiSketch").strip() or "EstiSketch"
    if filepath:
        p = Path(filepath)
        project_name = p.stem or p.name or "Untitled"
    elif display_name and display_name.strip():
        project_name = display_name.strip()
    else:
        project_name = "Untitled"
    prefix = "*" if is_dirty else ""
    return f"{prefix}{project_name} — {base_app}"


class EstimatorApp(Gtk.Application):
    """
    Main application class.

    This class extends Gtk.Application and implements the application logic,
    including startup, activation, and shutdown phases. It handles file
    operations, UI construction, and application state management.
    """
    def __init__(
        self,
        config_constants: SimpleNamespace,
        *,
        demo_replay_path: Optional[str] = None,
        demo_speed: float = 1.0,
        demo_exit_on_finish: bool = False,
        pending_crash_report: CrashReport | None = None,
    ) -> None:
        """
        Initialize the application.

        Args:
            config_constants: Configuration constants loaded from the config file.
            demo_replay_path: Optional project path for automated promo demo replay mode.
            demo_speed: Playback speed multiplier for demo replay mode.
            demo_exit_on_finish: Whether to exit automatically once demo playback finishes.
            pending_crash_report: Optional fault report recovered from a previous crash.
        """
        super().__init__(application_id=APP_ID)
        self.config = config_constants
        set_unit_system(str(getattr(config_constants, "UNITS", "feet_inches")))
        self._demo_replay_path: Optional[str] = demo_replay_path
        self._demo_speed: float = float(demo_speed)
        self._demo_exit_on_finish: bool = bool(demo_exit_on_finish)
        self._demo_mode_active: bool = False
        self._demo_controller: object | None = None
        self._suppress_tool_popups: bool = False
        self._pending_crash_report: CrashReport | None = pending_crash_report
        self._crash_dialog_open: bool = False
        # Remember where the current project is saved
        self.current_filepath = None
        self._project_display_name: Optional[str] = None
        # Track if the canvas is dirty (modified)
        self.is_dirty = False
        # This is a list of recently opened files.
        self.recent_files = list(getattr(self.config, 'RECENT_FILES', []) or [])
        self._blender_watcher: Optional[DeltaWatcher] = None
        self._blender_poll_id: Optional[int] = None
        self.autosave_manager = AutoSaveManager()
        self._autosave_timer_id: Optional[int] = None
        self._content_revision: int = 0
        self._last_autosaved_revision: int = 0
        self._help_window: Optional[Gtk.Window] = None
        self._summary_window: Optional[Gtk.Window] = None
        self._building_units_window: Optional[Gtk.Window] = None
        self._wall_cleanup_window: Optional[Gtk.Window] = None
        self._welcome_panel: Optional[WelcomePanel] = None
        self._guided_tour: Optional[GuidedTourOverlay] = None
        self._welcome_dismiss_outcome: str = "closed"
        self._addon_manager_dialog: Optional[AddonManagerDialog] = None
        self._update_dialog: Optional[Gtk.Window] = None
        self._sample_projects_dialog: Optional[SampleProjectsDialog] = None
        self._update_check_inflight: bool = False
        self.plugin_manager: Optional[PluginManager] = None
        self.plugin_context: Optional[PluginContext] = None
        self._plugin_action_names: list[str] = []
        self._mcp_http_server: Optional[LocalMcpHttpServer] = None
        self._mcp_session: Optional[McpSession] = None
        self._mcp_dialog: Optional[Gtk.Window] = None
        self._command_palette: Optional[CommandPaletteDialog] = None
        self._command_palette_recent: list[str] = []
        self._close_dialog: Optional[Gtk.Window] = None
        self._shutting_down: bool = False

    def _connect_app_action(
        self,
        action: Gio.SimpleAction,
        handler: Callable[..., object],
    ) -> None:
        """Connect a ``Gio.SimpleAction``, deferring execution after popovers on macOS."""
        action.connect(
            "activate",
            lambda a, p, fn=handler: defer_after_popover(fn, a, p),
        )

    def do_startup(self) -> None:
        """
        Perform application startup initialization.

        This method overrides Gtk.Application.do_startup() to register
        application-wide actions (new, open, save, export, settings, etc.)
        and to load global CSS styles used by the UI.

        Actions registered here are available to menus, shortcuts, and
        other widgets for the lifetime of the application.
        """
        Gtk.Application.do_startup(self)

        # Add an action to clear canvas and start a new drawing
        new_action = Gio.SimpleAction.new("new", None)
        self._connect_app_action(new_action, self.on_new)
        self.add_action(new_action)

        # Global searchable Command Palette (Ctrl+K)
        command_palette_action = Gio.SimpleAction.new("command_palette", None)
        self._connect_app_action(command_palette_action, self.open_command_palette)
        self.add_action(command_palette_action)

        # Print / export PDF
        print_action = Gio.SimpleAction.new("print", None)
        self._connect_app_action(print_action, lambda a, p: self.on_print())
        self.add_action(print_action)

        # Export 2D / 3D image (PNG / JPG)
        export_image_action = Gio.SimpleAction.new("export_image", None)
        self._connect_app_action(export_image_action, self.on_export_image)
        self.add_action(export_image_action)

        # Open 3D in Blender / Home Builder 5
        open_blender_action = Gio.SimpleAction.new("open_in_blender", None)
        self._connect_app_action(open_blender_action, self.on_open_in_blender)
        self.add_action(open_blender_action)

        # Render preview ray-traced 3D image
        render_photo_action = Gio.SimpleAction.new("render_photo", None)
        self._connect_app_action(render_photo_action, self.on_render_photo)
        self.add_action(render_photo_action)

        # Export 3D .glb
        export_glb_action = Gio.SimpleAction.new("export_glb", None)
        self._connect_app_action(export_glb_action, self.on_export_glb)
        self.add_action(export_glb_action)

        export_obj_action = Gio.SimpleAction.new("export_obj", None)
        self._connect_app_action(export_obj_action, self.on_export_obj)
        self.add_action(export_obj_action)

        # Import 3D fixture / model (.obj / .glb / .gltf)
        import_asset_action = Gio.SimpleAction.new("import_3d_asset", None)
        self._connect_app_action(import_asset_action, self.on_import_3d_asset)
        self.add_action(import_asset_action)

        # Import PBR material / texture (.png / .jpg / .mtl)
        import_mat_action = Gio.SimpleAction.new("import_material", None)
        self._connect_app_action(import_mat_action, self.on_import_material)
        self.add_action(import_mat_action)

        # Open project
        open_action = Gio.SimpleAction.new("open", None)
        self._connect_app_action(open_action, lambda a, p: self.show_open_dialog())
        self.add_action(open_action)

        # Add an action for opening settings dialog
        settings_action = Gio.SimpleAction.new("settings", None)
        self._connect_app_action(settings_action, self.on_settings_clicked)
        self.add_action(settings_action)

        # Open Add-on Manager dialog
        addon_mgr_action = Gio.SimpleAction.new("addon_manager", None)
        self._connect_app_action(addon_mgr_action, self.on_addon_manager_clicked)
        self.add_action(addon_mgr_action)

        # Help Center window
        help_action = Gio.SimpleAction.new("help", None)
        self._connect_app_action(help_action, lambda _a, _p: self.on_help_clicked(None))
        self.add_action(help_action)

        # Online YouTube video tutorials
        video_tutorials_action = Gio.SimpleAction.new("video_tutorials", None)
        self._connect_app_action(
            video_tutorials_action,
            lambda _a, _p: self.on_video_tutorials_clicked(),
        )
        self.add_action(video_tutorials_action)

        # Startup Welcome Panel
        welcome_action = Gio.SimpleAction.new("welcome_panel", None)
        self._connect_app_action(welcome_action, self.on_welcome_panel_clicked)
        self.add_action(welcome_action)

        # Interactive first-run Guided Tour
        guided_tour_action = Gio.SimpleAction.new("guided_tour", None)
        self._connect_app_action(guided_tour_action, self.on_guided_tour_clicked)
        self.add_action(guided_tour_action)

        # In-app bug reporter
        report_bug_action = Gio.SimpleAction.new("report_bug", None)
        self._connect_app_action(report_bug_action, self.on_report_bug)
        self.add_action(report_bug_action)

        # Manual release update check
        check_updates_action = Gio.SimpleAction.new("check_updates", None)
        self._connect_app_action(check_updates_action, self.on_check_updates)
        self.add_action(check_updates_action)

        # About EstiSketch dialog
        about_action = Gio.SimpleAction.new("about", None)
        self._connect_app_action(about_action, self.on_about_clicked)
        self.add_action(about_action)

        # Open EstiSketch website
        website_action = Gio.SimpleAction.new("open_website", None)
        self._connect_app_action(website_action, self.on_open_website)
        self.add_action(website_action)

        # Architectural layout checks
        layout_checks_action = Gio.SimpleAction.new("layout_checks", None)
        self._connect_app_action(layout_checks_action, self.on_layout_checks)
        self.add_action(layout_checks_action)

        # Clean up & auto-heal walls
        wall_cleanup_action = Gio.SimpleAction.new("wall_cleanup", None)
        self._connect_app_action(wall_cleanup_action, self.on_wall_cleanup)
        self.add_action(wall_cleanup_action)

        # Local MCP Server control & snippet dialog
        mcp_action = Gio.SimpleAction.new("mcp_server", None)
        self._connect_app_action(mcp_action, self.on_mcp_server)
        self.add_action(mcp_action)

        # Basic Project Summary window
        summary_action = Gio.SimpleAction.new("project_summary", None)
        self._connect_app_action(summary_action, self.on_project_summary)
        self.add_action(summary_action)

        # Building Units (Multi-Family) window
        units_action = Gio.SimpleAction.new("building_units", None)
        self._connect_app_action(units_action, self.on_building_units)
        self.add_action(units_action)

        # Open recent project
        recent_action = Gio.SimpleAction.new("open_recent", None)
        self._connect_app_action(recent_action, self.on_open_recent)
        self.add_action(recent_action)

        # Open built-in sample project
        open_sample_action = Gio.SimpleAction.new(
            "open_sample_project",
            GLib.VariantType.new("s"),
        )
        self._connect_app_action(open_sample_action, self.on_open_sample_project)
        self.add_action(open_sample_action)

        # Open Example Projects Gallery
        browse_examples_action = Gio.SimpleAction.new("browse_examples", None)
        self._connect_app_action(browse_examples_action, self.on_browse_examples)
        self.add_action(browse_examples_action)

        # Clear recent files
        clear_recent_action = Gio.SimpleAction.new("clear_recent", None)
        self._connect_app_action(clear_recent_action, self.on_clear_recent)
        self.add_action(clear_recent_action)

        # Add an action for importing SH3D files.
        import_action = Gio.SimpleAction.new("import_sh3d", None)
        self._connect_app_action(import_action, self.on_import_sh3d)
        self.add_action(import_action)

        # Export project as Sweet Home 3D (.sh3d)
        export_sh3d_action = Gio.SimpleAction.new("export_sh3d", None)
        self._connect_app_action(export_sh3d_action, self.on_export_sh3d)
        self.add_action(export_sh3d_action)

        # Import a blueprint image as a drawing underlay.
        import_bp_action = Gio.SimpleAction.new("import_blueprint", None)
        self._connect_app_action(import_bp_action, self.on_import_blueprint)
        self.add_action(import_bp_action)

        # Save project
        save_action = Gio.SimpleAction.new("save", None)
        self._connect_app_action(save_action, lambda a, p: self.show_save_dialog())
        self.add_action(save_action)

        # Save project as
        save_as = Gio.SimpleAction.new("save_as", None)
        self._connect_app_action(save_as, lambda a, p: self.show_save_as_dialog())
        self.add_action(save_as)

        # Exit / Quit actions (app.quit integrates with macOS Quartz native menu & Cmd+Q)
        exit_action = Gio.SimpleAction.new("exit", None)
        self._connect_app_action(exit_action, self.on_exit)
        self.add_action(exit_action)

        quit_action = Gio.SimpleAction.new("quit", None)
        self._connect_app_action(quit_action, self.on_exit)
        self.add_action(quit_action)

        dark_mode_action = Gio.SimpleAction.new("toggle_dark_mode", None)
        self._connect_app_action(dark_mode_action, lambda _a, _p: self.toggle_dark_mode())
        self.add_action(dark_mode_action)

        self.set_accels_for_action("app.quit", ["<Primary>q"])
        self.set_accels_for_action("app.settings", ["<Primary>comma"])
        if sys.platform == "darwin":
            self.set_menubar(build_macos_menubar())

        # Load CSS for status indicator and layers panel
        css_provider = Gtk.CssProvider()
        css = b"""
        .success { color: #33d17a; }
        .error { color: #e01b24; }
        
        /* Layer controls (slightly smaller than default) */
        .layer-control {
            font-size: 13px;
            min-height: 22px;
            min-width: 22px;
            padding: 1px;
        }
        
        /* Object controls (smaller than layers) */
        .object-control {
            font-size: 12px;
            min-height: 18px;
            min-width: 18px;
            padding: 0px;
            margin: 0px;
        }
        .object-row {
            padding: 0px;
            margin: 0px;
        }
        .object-label {
            font-size: 11px;
        }
        """
        css_provider.load_from_data(css)
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(),
            css_provider,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )

    def do_activate(self) -> None:
        """Create and present the main application window with optional splash progress."""
        try:
            migrate_pro_license_for_version(__version__)
        except (OSError, ValueError) as exc:
            warnings.warn(f"Pro license migration check failed: {exc}", UserWarning)

        show_splash = bool(getattr(self.config, "SHOW_SPLASH_SCREEN", True)) and (
            self._demo_replay_path is None
        )
        self._splash: Optional[SplashScreen] = None
        disabled_startup = set(getattr(self.config, "DISABLED_PLUGINS", []) or [])
        startup_branding: BrandingSpec | None = None
        if show_splash:
            startup_branding = discover_startup_branding(disabled_plugins=disabled_startup)
            self._splash = SplashScreen(application=self, branding=startup_branding)
            splash_title = self._splash.app_title
            self._splash.set_progress(0.05, f"Starting {splash_title}...")
            self._splash.present()

        state: dict[str, object] = {}

        def step_workspace() -> None:
            self._init_main_window_and_canvas(state)

        def step_plugins() -> None:
            self._init_plugins()

        def step_viewport() -> None:
            self._init_menu_and_viewport(state)

        def step_toolbars() -> None:
            self._init_toolbars_and_panels(state)

        def step_finalize() -> None:
            self._finalize_workspace(state)

        def step_present() -> None:
            self.window.present()
            if self._splash is not None:
                self._splash.close()
                self._splash = None
            if not os.environ.get("PYTEST_CURRENT_TEST"):
                GLib.idle_add(lambda: (native_3d.prewarm_builtin_textures_async(), False)[1])
            if self._demo_replay_path is not None:
                GLib.timeout_add(350, self._start_demo_replay)
            else:
                GLib.idle_add(self._run_startup_dialogs)

        steps: list[tuple[float, str, Callable[[], None]]] = [
            (0.18, "Creating drafting workspace...", step_workspace),
            (0.38, "Loading add-ons and plugins...", step_plugins),
            (0.58, "Building menus and 3D viewport...", step_viewport),
            (0.78, "Initializing toolbars and property panels...", step_toolbars),
            (0.95, "Finalizing workspace...", step_finalize),
            (1.00, "Ready", step_present),
        ]

        if not show_splash:
            for _fraction, _label, fn in steps:
                fn()
            return

        def run_step(idx: int) -> bool:
            if idx >= len(steps):
                return False
            fraction, label, fn = steps[idx]
            if self._splash is not None:
                self._splash.set_progress(fraction, label)
            try:
                fn()
            except Exception:
                if self._splash is not None:
                    self._splash.close()
                    self._splash = None
                raise
            if idx + 1 < len(steps):
                GLib.idle_add(run_step, idx + 1)
            return False

        GLib.idle_add(run_step, 0)

    def _init_main_window_and_canvas(self, state: dict[str, object]) -> None:
        """Create the main application window, root container, and 2D canvas."""
        self.window = Gtk.ApplicationWindow(
            application=self,
            title=self.config.WINDOW_TITLE,
        )
        if sys.platform == "darwin":
            self.window.set_show_menubar(True)
        self._update_window_title()
        self.window.set_default_size(
            self.config.WINDOW_WIDTH,
            self.config.WINDOW_HEIGHT,
        )

        if getattr(self.config, "WINDOW_MAXIMIZED", False):
            self.window.maximize()

        icon_path = os.path.join(os.path.dirname(__file__), "Icons", "estisketch.png")
        if os.path.exists(icon_path):
            self.window.set_icon_name(None)
            icon_file = Gio.File.new_for_path(icon_path)
            _icon_texture = Gdk.Texture.new_from_file(icon_file)
            display = Gdk.Display.get_default()
            if display is not None:
                ensure_icon_theme_registered(display)
            self.window.set_icon_name("estisketch")
            Gtk.Window.set_default_icon_name("estisketch")
        self._base_app_title: str = str(
            getattr(self.config, "WINDOW_TITLE", "EstiSketch") or "EstiSketch"
        )

        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.window_overlay = Gtk.Overlay()
        self.window_overlay.set_child(vbox)
        self.window.set_child(self.window_overlay)
        state["vbox"] = vbox

        self.canvas = canvas_area.create_canvas_area(self.config)

    def _sync_plugin_actions(self) -> None:
        """Replace active plugin ``Gio.SimpleAction`` entries on the application."""
        for action_name in self._plugin_action_names:
            self.remove_action(action_name)
        self._plugin_action_names.clear()
        if self.plugin_context is None:
            return
        for menu_spec in self.plugin_context.menu_items:
            plugin_action = Gio.SimpleAction.new(menu_spec.action_name, None)
            self._connect_app_action(plugin_action, menu_spec.callback)
            self.add_action(plugin_action)
            self._plugin_action_names.append(menu_spec.action_name)
        if sys.platform == "darwin":
            self.set_menubar(build_macos_menubar(plugin_items=self.plugin_context.menu_items))

    def _init_plugins(self) -> None:
        """Instantiate the plugin manager and load enabled user/package add-ons."""
        self.plugin_context = PluginContext(
            app=self,
            window=self.window,
            canvas=self.canvas,
            config=self.config,
        )
        disabled = set(getattr(self.config, "DISABLED_PLUGINS", []) or [])
        self.plugin_manager = PluginManager()
        self.plugin_manager.load_all(self.plugin_context, disabled_plugins=disabled)
        set_active_plugin_manager(self.plugin_manager)
        self._sync_plugin_actions()
        self._apply_app_branding()
        if hasattr(self, "viewport_3d") and self.plugin_context is not None:
            self.viewport_3d.set_framing_provider(
                self.plugin_context.active_framing_provider()
            )
            self.viewport_3d.set_lighting_provider(
                self.plugin_context.active_lighting_provider()
            )
            self.viewport_3d.set_camera_bookmark_provider(
                self.plugin_context.active_camera_bookmark_provider()
            )
        has_host_upgrade = bool(
            self.plugin_manager is not None and self.plugin_manager.host_upgrade_required
        )
        if has_host_upgrade and not os.environ.get("PYTEST_CURRENT_TEST") and isinstance(self.window, Gtk.Window):
            first = self.plugin_manager.host_upgrade_required[0]
            req_ver = first.requires_host_version
            if req_ver:
                from .Dialogs.addon_manager_dialog import present_host_upgrade_dialog

                def _prompt_host_upgrade() -> bool:
                    present_host_upgrade_dialog(
                        self.window,
                        first.name or first.plugin_id,
                        req_ver,
                    )
                    return False

                GLib.idle_add(_prompt_host_upgrade)

    def _apply_app_branding(self) -> None:
        """Apply active plugin branding (title and icon) or revert to Free defaults."""
        branding = (
            self.plugin_context.active_branding()
            if getattr(self, "plugin_context", None) is not None
            else None
        )
        default_title = str(
            getattr(self.config, "WINDOW_TITLE", "EstiSketch") or "EstiSketch"
        )
        if branding is not None and branding.app_title and branding.app_title.strip():
            self._base_app_title = branding.app_title.strip()
        else:
            self._base_app_title = default_title
        self._update_window_title()

        win = getattr(self, "window", None)
        if win is None:
            return
        display = Gdk.Display.get_default()
        icon_name = "estisketch"
        if branding is not None and branding.app_icon_path:
            icon_file = Path(branding.app_icon_path)
            if icon_file.is_file():
                if display is not None:
                    icon_theme = Gtk.IconTheme.get_for_display(display)
                    search_paths = set(icon_theme.get_search_path() or ())
                    icon_dir = str(icon_file.parent)
                    if icon_dir not in search_paths:
                        icon_theme.add_search_path(icon_dir)
                icon_name = (branding.app_icon_name or icon_file.stem).strip() or "estisketch"
        elif branding is not None and branding.app_icon_name:
            icon_name = branding.app_icon_name.strip() or "estisketch"

        if icon_name == "estisketch" and display is not None:
            ensure_icon_theme_registered(display)
        win.set_icon_name(icon_name)
        Gtk.Window.set_default_icon_name(icon_name)

        addon_open = bool(
            self._addon_manager_dialog is not None and
            self._addon_manager_dialog.get_visible()
        )
        if self._welcome_panel is not None and self._welcome_panel.get_visible():
            self._welcome_panel.close()
            self._welcome_panel = None
            if not addon_open:
                GLib.idle_add(lambda: (self.show_welcome_panel(), False)[1])

    def reload_plugins(self) -> list[PluginMetadata]:
        """Unload active plugins and reload enabled add-ons live without restart."""
        if hasattr(self, "set_status_task_pill"):
            self.set_status_task_pill(visible=False)
        for action_name in self._plugin_action_names:
            self.remove_action(action_name)
        self._plugin_action_names.clear()

        self.plugin_context = PluginContext(
            app=self,
            window=self.window,
            canvas=self.canvas,
            config=self.config,
        )
        disabled = set(getattr(self.config, "DISABLED_PLUGINS", []) or [])
        if self.plugin_manager is None:
            self.plugin_manager = PluginManager()
        loaded = self.plugin_manager.reload_all(
            self.plugin_context,
            disabled_plugins=disabled,
        )
        set_active_plugin_manager(self.plugin_manager)
        self._sync_plugin_actions()
        if hasattr(self, "viewport_3d") and self.plugin_context is not None:
            self.viewport_3d.set_framing_provider(
                self.plugin_context.active_framing_provider()
            )
            self.viewport_3d.set_lighting_provider(
                self.plugin_context.active_lighting_provider()
            )
            self.viewport_3d.set_camera_bookmark_provider(
                self.plugin_context.active_camera_bookmark_provider()
            )
        if hasattr(self, "properties_dock") and self.properties_dock is not None and self.plugin_context is not None:
            self.properties_dock.set_overview_cards(
                self.plugin_context.sorted_overview_cards()
            )

        if getattr(self, "header_menus", None) is not None:
            refresh_header_menus(
                self.header_menus,
                plugin_items=self.plugin_context.menu_items,
            )
        toolset_info = getattr(self, "toolset_info", None)
        if isinstance(toolset_info, dict) and callable(
            toolset_info.get("refresh_plugin_buttons")
        ):
            toolset_info["refresh_plugin_buttons"](self.plugin_context.toolbar_buttons)
        self._apply_app_branding()
        if getattr(self, "canvas", None) is not None and (
            self._mcp_http_server is not None
            or bool(getattr(self.config, "MCP_ENABLED", False))
        ):
            self.configure_mcp_server()
        return loaded

    def _init_menu_and_viewport(self, state: dict[str, object]) -> None:
        """Build the header bar menus, view mode switcher, and 3D viewport."""
        vbox = state["vbox"]
        assert isinstance(vbox, Gtk.Box)

        self.header_menus: HeaderMenus = create_header_menus(
            self,
            plugin_items=self.plugin_context.menu_items,
        )
        self.file_menu_button = self.header_menus.file_button

        header_box = Gtk.CenterBox()
        header_box.set_start_widget(self.header_menus.start_box)
        header_box.set_end_widget(self.header_menus.app_button)

        view_switcher = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        view_switcher.add_css_class("linked")
        self._view_mode_buttons: dict[str, Gtk.ToggleButton] = {}
        first_view_btn: Optional[Gtk.ToggleButton] = None
        for mode_key, mode_label in (("2d", "2D"), ("split", "Split"), ("3d", "3D")):
            vbtn = Gtk.ToggleButton(label=mode_label)
            if first_view_btn is None:
                first_view_btn = vbtn
                vbtn.set_active(True)
            else:
                vbtn.set_group(first_view_btn)
            vbtn.connect(
                "toggled",
                lambda b, m=mode_key: self.set_view_mode(m) if b.get_active() else None,
            )
            view_switcher.append(vbtn)
            self._view_mode_buttons[mode_key] = vbtn
        header_box.set_center_widget(view_switcher)
        vbox.append(header_box)

        self.viewport_3d = Viewport3DWidget(
            self.canvas,
            on_export_glb=self.show_export_glb_dialog,
            on_export_obj=self.show_export_obj_dialog,
            on_export_image=lambda: self.show_image_export_dialog(initial_source="3d"),
            on_render_image=self.show_photo_render_dialog,
            framing_provider=(
                self.plugin_context.active_framing_provider()
                if getattr(self, "plugin_context", None) is not None
                else None
            ),
            lighting_provider=(
                self.plugin_context.active_lighting_provider()
                if getattr(self, "plugin_context", None) is not None
                else None
            ),
            camera_bookmark_provider=(
                self.plugin_context.active_camera_bookmark_provider()
                if getattr(self, "plugin_context", None) is not None
                else None
            ),
        )
        self.view_mode: str = "2d"
        self.canvas.connect("content-changed", self._on_canvas_content_changed)
        self.canvas.connect("selection-changed", self._on_canvas_selection_changed)

    def _init_toolbars_and_panels(self, state: dict[str, object]) -> None:
        """Create toolbars, paned workspace container, properties dock, and status bar."""
        vbox = state["vbox"]
        assert isinstance(vbox, Gtk.Box)

        TOGGLE_BTNS = [
            "pointer", "draw_walls", "draw_rooms", "add_floor_opening",
            "add_doors", "add_windows", "add_polyline", "add_dimension",
            "add_text", "add_stair", "add_fixture", "add_kitchen_layout",
            "draw_cabinet_run", "add_column", "add_column_array", "add_beam", "add_railing",
            "panning", "add_dimension_chain", "add_radial_dimension",
            "add_leader", "design_roof", "draw_roof_polygon", "add_arc", "add_circle",
        ]

        self._updating_tool_buttons = False

        def on_btn_toggled(
            btn_to_toggle: str,
            toggle_button: Gtk.Button,
            toggle_btn_list: list[str],
        ) -> None:
            if self._updating_tool_buttons:
                return
            if toggle_button.get_active():
                self._updating_tool_buttons = True
                try:
                    for btn in toggle_btn_list:
                        if btn == btn_to_toggle:
                            if not self.tool_buttons[btn].get_active():
                                self.tool_buttons[btn].set_active(True)
                        elif self.tool_buttons[btn].get_active():
                            self.tool_buttons[btn].set_active(False)
                    self.canvas.set_tool_mode(btn_to_toggle)
                    if btn_to_toggle == "panning":
                        cursor = Gdk.Cursor.new_from_name("grab", None)
                        self.canvas.set_cursor(cursor)
                    else:
                        self.canvas.set_cursor(None)
                    if self.config.DEBUG:
                        print(f"{btn_to_toggle} mode activated")
                finally:
                    self._updating_tool_buttons = False
            elif getattr(self.canvas, "tool_mode", None) != btn_to_toggle:
                # Defensive guard: if the toolbar button appeared active while
                # canvas.tool_mode drifted (e.g., set directly by a dialog),
                # clicking it should re-activate that tool instead of clearing it.
                self._updating_tool_buttons = True
                try:
                    for btn in toggle_btn_list:
                        target_active = (btn == btn_to_toggle)
                        if self.tool_buttons[btn].get_active() != target_active:
                            self.tool_buttons[btn].set_active(target_active)
                    self.canvas.set_tool_mode(btn_to_toggle)
                    if btn_to_toggle == "panning":
                        cursor = Gdk.Cursor.new_from_name("grab", None)
                        self.canvas.set_cursor(cursor)
                    else:
                        self.canvas.set_cursor(None)
                finally:
                    self._updating_tool_buttons = False
            elif not any(
                self.tool_buttons[btn].get_active() for btn in toggle_btn_list
            ):
                self.canvas.set_tool_mode(None)
                self.canvas.set_cursor(None)

        def _sync_toolbar_to_tool_mode(*_args: object) -> None:
            if self._updating_tool_buttons:
                return
            active_mode = getattr(self.canvas, "tool_mode", None)
            self._updating_tool_buttons = True
            prev_suppress = self._suppress_tool_popups
            self._suppress_tool_popups = True
            try:
                for btn in TOGGLE_BTNS:
                    widget = self.tool_buttons.get(btn)
                    if widget is None:
                        continue
                    should_active = (btn == active_mode)
                    if widget.get_active() != should_active:
                        widget.set_active(should_active)
                if active_mode == "panning":
                    self.canvas.set_cursor(Gdk.Cursor.new_from_name("grab", None))
                else:
                    self.canvas.set_cursor(None)
            finally:
                self._suppress_tool_popups = prev_suppress
                self._updating_tool_buttons = False

        self._sync_toolbar_to_tool_mode = _sync_toolbar_to_tool_mode
        self.canvas.connect("tool-state-changed", _sync_toolbar_to_tool_mode)

        def on_pointer_toggled(toggle_button):
            on_btn_toggled("pointer", toggle_button, TOGGLE_BTNS)

        def on_panning_toggled(toggle_button):
            on_btn_toggled("panning", toggle_button, TOGGLE_BTNS)

        def on_draw_walls_toggled(toggle_button):
            on_btn_toggled("draw_walls", toggle_button, TOGGLE_BTNS)

        def on_add_windows_toggled(toggle_button):
            on_btn_toggled("add_windows", toggle_button, TOGGLE_BTNS)

        def on_draw_rooms_toggled(toggle_button):
            on_btn_toggled("draw_rooms", toggle_button, TOGGLE_BTNS)

        def on_add_floor_opening_toggled(toggle_button):
            on_btn_toggled("add_floor_opening", toggle_button, TOGGLE_BTNS)

        def on_add_doors_toggled(toggle_button):
            on_btn_toggled("add_doors", toggle_button, TOGGLE_BTNS)

        def on_add_polyline_toggled(toggle_button):
            on_btn_toggled("add_polyline", toggle_button, TOGGLE_BTNS)

        def on_add_dimension_toggled(toggle_button):
            on_btn_toggled("add_dimension", toggle_button, TOGGLE_BTNS)

        def on_add_text_toggled(toggle_button):
            on_btn_toggled("add_text", toggle_button, TOGGLE_BTNS)

        def on_add_circle_toggled(toggle_button):
            on_btn_toggled("add_circle", toggle_button, TOGGLE_BTNS)

        def on_add_arc_toggled(toggle_button):
            on_btn_toggled("add_arc", toggle_button, TOGGLE_BTNS)

        def on_design_roof_toggled(toggle_button):
            on_btn_toggled("design_roof", toggle_button, TOGGLE_BTNS)

        def on_add_stair_toggled(toggle_button):
            on_btn_toggled("add_stair", toggle_button, TOGGLE_BTNS)

        def open_fixture_browser(
            category_id: str | None = None,
            symbol: str | None = None,
        ) -> None:
            from EstiSketch.Dialogs.fixture_browser import FixtureBrowserDialog
            if not getattr(self, "_fixture_browser_win", None):
                self._fixture_browser_win = FixtureBrowserDialog(self.window, self.canvas)
                self._fixture_browser_win.connect(
                    "close-request",
                    lambda _w: (setattr(self, "_fixture_browser_win", None), False)[1],
                )
            if category_id or symbol:
                self._fixture_browser_win.select_category_and_symbol(
                    category_id, symbol
                )
            present_child_window(self._fixture_browser_win, self.window)

        def open_kitchen_layout_dialog() -> None:
            from EstiSketch.Dialogs.fixture_browser import KitchenLayoutDialog
            if not getattr(self, "_kitchen_layout_win", None):
                self._kitchen_layout_win = KitchenLayoutDialog(
                    self.window,
                    self.canvas,
                    on_open_single_browser=open_fixture_browser,
                )
                self._kitchen_layout_win.connect(
                    "close-request",
                    lambda _w: (setattr(self, "_kitchen_layout_win", None), False)[1],
                )
            present_child_window(self._kitchen_layout_win, self.window)

        def on_add_fixture_toggled(toggle_button):
            on_btn_toggled("add_fixture", toggle_button, TOGGLE_BTNS)
            if toggle_button.get_active() and not self._suppress_tool_popups:
                open_fixture_browser()

        def on_add_kitchen_layout_toggled(toggle_button):
            on_btn_toggled("add_kitchen_layout", toggle_button, TOGGLE_BTNS)
            if toggle_button.get_active() and not self._suppress_tool_popups:
                open_kitchen_layout_dialog()

        def on_draw_cabinet_run_toggled(toggle_button):
            on_btn_toggled("draw_cabinet_run", toggle_button, TOGGLE_BTNS)

        def on_add_column_toggled(toggle_button):
            on_btn_toggled("add_column", toggle_button, TOGGLE_BTNS)

        def on_add_column_array_toggled(toggle_button):
            on_btn_toggled("add_column_array", toggle_button, TOGGLE_BTNS)

        def on_add_beam_toggled(toggle_button):
            on_btn_toggled("add_beam", toggle_button, TOGGLE_BTNS)

        def on_add_railing_toggled(toggle_button):
            on_btn_toggled("add_railing", toggle_button, TOGGLE_BTNS)

        def on_draw_roof_polygon_toggled(toggle_button):
            on_btn_toggled("draw_roof_polygon", toggle_button, TOGGLE_BTNS)

        def on_add_dimension_chain_toggled(toggle_button):
            on_btn_toggled("add_dimension_chain", toggle_button, TOGGLE_BTNS)

        def on_add_radial_dimension_toggled(toggle_button):
            on_btn_toggled("add_radial_dimension", toggle_button, TOGGLE_BTNS)

        def on_add_leader_toggled(toggle_button):
            on_btn_toggled("add_leader", toggle_button, TOGGLE_BTNS)

        callbacks = {
            "pointer": on_pointer_toggled,
            "panning": on_panning_toggled,
            "draw_walls": on_draw_walls_toggled,
            "draw_rooms": on_draw_rooms_toggled,
            "add_floor_opening": on_add_floor_opening_toggled,
            "add_doors": on_add_doors_toggled,
            "add_windows": on_add_windows_toggled,
            "add_polyline": on_add_polyline_toggled,
            "add_dimension": on_add_dimension_toggled,
            "add_dimension_chain": on_add_dimension_chain_toggled,
            "add_radial_dimension": on_add_radial_dimension_toggled,
            "add_leader": on_add_leader_toggled,
            "add_text": on_add_text_toggled,
            "add_circle": on_add_circle_toggled,
            "add_arc": on_add_arc_toggled,
            "design_roof": on_design_roof_toggled,
            "add_stair": on_add_stair_toggled,
            "add_fixture": on_add_fixture_toggled,
            "add_kitchen_layout": on_add_kitchen_layout_toggled,
            "draw_cabinet_run": on_draw_cabinet_run_toggled,
            "add_column": on_add_column_toggled,
            "add_column_array": on_add_column_array_toggled,
            "add_beam": on_add_beam_toggled,
            "add_railing": on_add_railing_toggled,
            "draw_roof_polygon": on_draw_roof_polygon_toggled,
        }

        toolbar_box, self.tool_buttons, extra_buttons, self.toolset_info = toolbar.create_toolbar(
            self.config,
            callbacks,
            self.canvas,
            plugin_buttons=(
                self.plugin_context.toolbar_buttons
                if self.plugin_context is not None
                else ()
            ),
            reopen_callbacks={
                "add_fixture": open_fixture_browser,
                "add_kitchen_layout": open_kitchen_layout_dialog,
            },
        )
        vbox.append(toolbar_box)

        for btn_key, opener in (
            ("add_fixture", open_fixture_browser),
            ("add_kitchen_layout", open_kitchen_layout_dialog),
        ):
            btn = self.tool_buttons.get(btn_key)
            if btn is not None:
                reopen_click = Gtk.GestureClick()
                reopen_click.connect(
                    "pressed",
                    lambda _g, _n, _x, _y, b=btn, fn=opener: fn() if b.get_active() else None,
                )
                btn.add_controller(reopen_click)

        self._open_fixture_browser = open_fixture_browser
        self._open_kitchen_layout_dialog = open_kitchen_layout_dialog

        dropdown = self.toolset_info.get("dropdown")
        if dropdown is not None:
            dropdown.connect("notify::selected", self.on_toolset_changed)

        self.workspace_paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        self.workspace_paned.set_hexpand(True)
        self.workspace_paned.set_vexpand(True)
        self.workspace_paned.set_resize_start_child(True)
        self.workspace_paned.set_resize_end_child(True)
        self.workspace_paned.set_shrink_start_child(True)
        self.workspace_paned.set_shrink_end_child(True)
        self.canvas_overlay = Gtk.Overlay()
        self.canvas_overlay.set_hexpand(True)
        self.canvas_overlay.set_vexpand(True)
        self.canvas_overlay.set_child(self.canvas)
        self.context_action_bar = ContextActionBar(
            self.canvas,
            on_activate_tool=self._activate_tool_mode,
        )
        self.canvas_overlay.add_overlay(self.context_action_bar)
        self.workspace_paned.set_start_child(self.canvas_overlay)
        self.workspace_paned.set_end_child(self.viewport_3d)
        self.viewport_3d.set_visible(False)

        main_paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        main_paned.set_start_child(self.workspace_paned)
        self.main_paned = main_paned

        show_props = bool(getattr(self.config, "SHOW_PROPERTIES_PANEL", False)) or (
            self._demo_replay_path is not None
        )
        if show_props:
            self.properties_dock = PropertiesDock(
                self.canvas,
                self.config,
                overview_cards=(
                    self.plugin_context.sorted_overview_cards()
                    if self.plugin_context is not None
                    else ()
                ),
                on_activate_tool=self._activate_tool_mode,
            )
            self.canvas.properties_dock = self.properties_dock

            main_paned.set_end_child(self.properties_dock)
            main_paned.set_resize_end_child(False)
            main_paned.set_shrink_end_child(False)
            main_paned.set_shrink_start_child(True)

            def set_initial_position(*_args):
                self.apply_workspace_ui_from_config()
                return False

            self.window.connect("map", set_initial_position)
            self.properties_dock.connect(
                "sidebar-toggled", self.on_sidebar_toggled
            )
            self.apply_workspace_ui_from_config()

        vbox.append(main_paned)

        self.tool_buttons["save"].connect(
            "clicked", lambda btn: self.show_save_dialog()
        )
        self.tool_buttons["open"].connect(
            "clicked", lambda btn: self.show_open_dialog()
        )
        self.tool_buttons["export"].connect(
            "clicked", lambda btn: self.on_print()
        )
        self.tool_buttons["undo"].connect(
            "clicked", lambda btn: self.canvas.undo()
        )
        self.tool_buttons["redo"].connect(
            "clicked", lambda btn: self.canvas.redo()
        )
        self.tool_buttons["zoom_in"].connect(
            "clicked", self.on_zoom_in_clicked
        )
        self.tool_buttons["zoom_out"].connect(
            "clicked", self.on_zoom_out_clicked
        )
        self.tool_buttons["zoom_reset"].connect(
            "clicked", self.on_zoom_reset_clicked
        )

        extra_buttons["settings"].connect("clicked", self.on_settings_clicked)
        extra_buttons["help"].connect("clicked", self.on_help_clicked)

        status_box = Gtk.CenterBox()
        status_box.set_margin_start(10)
        status_box.set_margin_end(10)
        status_box.set_margin_bottom(4)
        vbox.append(status_box)

        self.dirty_indicator = Gtk.Image.new_from_icon_name("media-record-symbolic")
        self.dirty_indicator.set_pixel_size(16)
        status_box.set_start_widget(self.dirty_indicator)

        self.status_label = Gtk.Label(label="Ready")
        status_box.set_center_widget(self.status_label)

        self._syncing_units_dropdown = False
        self.units_dropdown = Gtk.DropDown.new_from_strings(
            ["Units: ft/in", "Units: m", "Units: cm", "Units: mm"]
        )
        self.units_dropdown.add_css_class("flat")
        self.units_dropdown.set_tooltip_text(
            "Measurement units (also in Settings -> General & Canvas)"
        )
        self.units_dropdown.connect("notify::selected", self._on_quick_units_changed)
        self._sync_units_dropdown()

        self._style_2d_ids: tuple[str, ...] = (
            "standard",
            "sketch",
            "blueprint",
            "presentation",
        )
        self._syncing_style_2d_dropdown = False
        self.style_2d_dropdown = Gtk.DropDown.new_from_strings(
            ["2D: Standard", "2D: Sketch", "2D: Blueprint", "2D: Presentation"]
        )
        self.style_2d_dropdown.add_css_class("flat")
        self.style_2d_dropdown.set_tooltip_text(
            "2D rendering style (also in Settings -> General & Canvas)"
        )
        self.style_2d_dropdown.connect("notify::selected", self._on_quick_style_2d_changed)
        self._sync_2d_style_dropdown()

        self._build_snap_quick_popover()

        self.version_label = Gtk.Label(label=f"v{__version__}")
        self.version_label.add_css_class("dim-label")
        self.version_label.set_tooltip_text(f"EstiSketch {__version__}")

        self._status_task_pill_cb: Optional[Callable[[], None]] = None
        self._status_task_spinner = Gtk.Spinner()
        self._status_task_spinner.set_visible(False)
        self._status_task_label = Gtk.Label(label="")
        self._status_task_label.add_css_class("monospace")
        task_pill_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        task_pill_box.append(self._status_task_spinner)
        task_pill_box.append(self._status_task_label)
        self.status_task_pill = Gtk.Button()
        self.status_task_pill.set_child(task_pill_box)
        self.status_task_pill.add_css_class("flat")
        self.status_task_pill.add_css_class("pill")
        self.status_task_pill.set_visible(False)
        self.status_task_pill.connect("clicked", self._on_status_task_pill_clicked)

        status_end_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        status_end_box.append(self.status_task_pill)
        status_end_box.append(self.style_2d_dropdown)
        status_end_box.append(self.snap_menu_btn)
        status_end_box.append(self.units_dropdown)
        status_end_box.append(self.version_label)
        status_box.set_end_widget(status_end_box)

        self.canvas.connect("status-update", self.on_status_update)
        self.canvas.connect("config-changed", lambda _c: self._sync_units_dropdown())
        self.canvas.connect("config-changed", lambda _c: self._sync_2d_style_dropdown())
        self.canvas.connect("config-changed", lambda _c: self._sync_snap_popover())
        self.apply_theme_from_config()

    def _finalize_workspace(self, _state: dict[str, object]) -> None:
        """Connect shortcuts, dirty state tracking, close handler, and autosave."""
        self.tool_buttons["pointer"].set_active(True)

        key_controller = Gtk.EventControllerKey.new()
        key_controller.connect("key-pressed", self.on_key_pressed)
        self.window.add_controller(key_controller)

        if hasattr(self, "properties_dock") and self.properties_dock:
            self.properties_dock.refresh_tabs(self.canvas.selected_items)

        orig_save_state = self.canvas.save_state

        def save_state_mark_dirty(*args, **kwargs):
            orig_save_state(*args, **kwargs)
            self.update_dirty_state(True)

        self.canvas.save_state = save_state_mark_dirty
        self.update_dirty_state(False)
        self.window.connect("close-request", self.on_close_request)
        self.window.connect("destroy", self._on_main_window_destroyed)

        self._configure_autosave_timer()
        self.configure_mcp_server()

    def on_status_update(self, canvas: canvas_area.CanvasArea, message: str) -> None:
        """Update the status bar text."""
        self.status_label.set_label(message)

    def _sync_units_dropdown(self) -> None:
        """Synchronize the status-bar unit switcher with ``self.config.UNITS``."""
        dropdown = getattr(self, "units_dropdown", None)
        if dropdown is None:
            return
        current = str(getattr(self.config, "UNITS", "feet_inches"))
        idx = UNIT_SYSTEMS.index(current) if current in UNIT_SYSTEMS else 0
        self._syncing_units_dropdown = True
        try:
            if int(dropdown.get_selected()) != idx:
                dropdown.set_selected(idx)
        finally:
            self._syncing_units_dropdown = False

    def set_measurement_units(self, new_unit: str) -> None:
        """Switch the active measurement unit system and sync config, status bar, and canvas."""
        if new_unit not in UNIT_SYSTEMS:
            return
        if new_unit == str(getattr(self.config, "UNITS", "feet_inches")):
            self._sync_units_dropdown()
            return
        self.config.UNITS = new_unit
        set_unit_system(new_unit)
        self._sync_units_dropdown()
        if not self._is_demo_active():
            config.save_config(self.config.__dict__)
        self.canvas.emit("config-changed")
        self.canvas.queue_draw()

    def _on_quick_units_changed(
        self, dropdown: Gtk.DropDown, _pspec: object
    ) -> None:
        """Apply a unit-system change selected from the status-bar switcher."""
        if self._syncing_units_dropdown:
            return
        idx = int(dropdown.get_selected())
        if not (0 <= idx < len(UNIT_SYSTEMS)):
            return
        self.set_measurement_units(UNIT_SYSTEMS[idx])

    def _sync_2d_style_dropdown(self) -> None:
        """Synchronize the status-bar 2D style picker with ``config.RENDER_STYLE_2D``."""
        dropdown = getattr(self, "style_2d_dropdown", None)
        if dropdown is None:
            return
        ids = getattr(self, "_style_2d_ids", ("standard", "sketch", "blueprint", "presentation"))
        current = str(getattr(self.config, "RENDER_STYLE_2D", "standard") or "standard").lower()
        idx = ids.index(current) if current in ids else 0
        self._syncing_style_2d_dropdown = True
        try:
            if int(dropdown.get_selected()) != idx:
                dropdown.set_selected(idx)
        finally:
            self._syncing_style_2d_dropdown = False

    def _on_quick_style_2d_changed(
        self, dropdown: Gtk.DropDown, _pspec: object
    ) -> None:
        if getattr(self, "_syncing_style_2d_dropdown", False):
            return
        ids = getattr(self, "_style_2d_ids", ("standard", "sketch", "blueprint", "presentation"))
        idx = int(dropdown.get_selected())
        if 0 <= idx < len(ids):
            self.set_2d_render_style(ids[idx])

    def _build_snap_quick_popover(self) -> None:
        """Create the status-bar Snapping quick popover next to the Units switcher."""
        from .geometry.smart_guides import POLAR_ANGLE_PRESETS

        self._polar_angle_presets: tuple[float, ...] = POLAR_ANGLE_PRESETS
        self._syncing_snap_popover = False

        self.snap_popover = Gtk.Popover()
        pop_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        pop_box.set_margin_top(10)
        pop_box.set_margin_bottom(10)
        pop_box.set_margin_start(12)
        pop_box.set_margin_end(12)

        self.snap_master_check = Gtk.CheckButton(label="Enable Snapping")
        self.snap_master_check.connect("toggled", self._on_snap_popover_master_toggled)
        pop_box.append(self.snap_master_check)

        pop_box.append(Gtk.Separator.new(Gtk.Orientation.HORIZONTAL))

        self.snap_grid_check = Gtk.CheckButton(label="Snap to Grid")
        self.snap_grid_check.connect("toggled", self._on_snap_popover_grid_toggled)
        pop_box.append(self.snap_grid_check)

        self.snap_smart_guides_check = Gtk.CheckButton(
            label="Smart Guides (Equal Spacing)"
        )
        self.snap_smart_guides_check.connect(
            "toggled", self._on_snap_popover_smart_guides_toggled
        )
        pop_box.append(self.snap_smart_guides_check)

        self.snap_polar_check = Gtk.CheckButton(label="Polar Object Snap Tracking")
        self.snap_polar_check.connect("toggled", self._on_snap_popover_polar_toggled)
        pop_box.append(self.snap_polar_check)

        angle_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        angle_lbl = Gtk.Label(label="Polar angle:")
        angle_lbl.set_xalign(0.0)
        angle_row.append(angle_lbl)
        self.snap_polar_angle_dropdown = Gtk.DropDown.new_from_strings(
            [f"{ang:g}°" for ang in self._polar_angle_presets]
        )
        self.snap_polar_angle_dropdown.connect(
            "notify::selected", self._on_snap_popover_angle_changed
        )
        angle_row.append(self.snap_polar_angle_dropdown)
        pop_box.append(angle_row)

        self.snap_perp_check = Gtk.CheckButton(label="Perpendicular Snap")
        self.snap_perp_check.connect("toggled", self._on_snap_popover_perp_toggled)
        pop_box.append(self.snap_perp_check)

        self.snap_centerline_check = Gtk.CheckButton(label="Wall Intersections")
        self.snap_centerline_check.connect(
            "toggled", self._on_snap_popover_centerline_toggled
        )
        pop_box.append(self.snap_centerline_check)

        pop_box.append(Gtk.Separator.new(Gtk.Orientation.HORIZONTAL))

        settings_btn = Gtk.Button(label="Snapping Settings...")
        settings_btn.add_css_class("flat")
        settings_btn.connect("clicked", self._on_snap_popover_open_settings)
        pop_box.append(settings_btn)

        self.snap_popover.set_child(pop_box)
        self.snap_menu_btn = Gtk.MenuButton()
        self.snap_menu_btn.add_css_class("flat")
        self.snap_menu_btn.set_popover(self.snap_popover)
        self.snap_menu_btn.set_tooltip_text(
            "Quick snapping, smart guides, and polar tracking options"
        )
        self._sync_snap_popover()

    def _sync_snap_popover(self) -> None:
        """Synchronize the status-bar Snapping quick popover with ``self.config``."""
        btn = getattr(self, "snap_menu_btn", None)
        if btn is None:
            return
        cfg = self.config
        snap_on = bool(getattr(cfg, "SNAP_ENABLED", True))
        grid_on = bool(getattr(cfg, "SNAP_TO_GRID", False))
        smart_on = bool(getattr(cfg, "ENABLE_SMART_GUIDES", True))
        polar_on = bool(getattr(cfg, "ENABLE_POLAR_TRACKING", True))
        perp_on = bool(getattr(cfg, "ENABLE_PERPENDICULAR_SNAPPING", True))
        cl_on = bool(getattr(cfg, "ENABLE_CENTERLINE_SNAPPING", True))
        try:
            angle_deg = float(getattr(cfg, "SNAP_TO_ANGLE_INCREMENT", 22.5))
        except (TypeError, ValueError):
            angle_deg = 22.5

        presets = getattr(
            self, "_polar_angle_presets", (5.0, 10.0, 15.0, 22.5, 30.0, 45.0, 90.0)
        )
        best_idx = min(range(len(presets)), key=lambda i: abs(presets[i] - angle_deg))

        self._syncing_snap_popover = True
        try:
            if not snap_on:
                label = "Snap: Off"
            elif grid_on:
                label = f"Snap: On · {angle_deg:g}° · Grid"
            else:
                label = f"Snap: On · {angle_deg:g}°"
            btn.set_label(label)
            self.snap_master_check.set_active(snap_on)
            self.snap_grid_check.set_active(grid_on)
            self.snap_smart_guides_check.set_active(smart_on)
            self.snap_polar_check.set_active(polar_on)
            self.snap_perp_check.set_active(perp_on)
            self.snap_centerline_check.set_active(cl_on)
            if int(self.snap_polar_angle_dropdown.get_selected()) != best_idx:
                self.snap_polar_angle_dropdown.set_selected(best_idx)
            for widget in (
                self.snap_grid_check,
                self.snap_smart_guides_check,
                self.snap_polar_check,
                self.snap_perp_check,
                self.snap_centerline_check,
            ):
                widget.set_sensitive(snap_on)
            self.snap_polar_angle_dropdown.set_sensitive(snap_on and polar_on)
        finally:
            self._syncing_snap_popover = False

    def _apply_snap_config_change(self, key: str, value: object) -> None:
        setattr(self.config, key, value)
        sm = getattr(self.canvas, "snap_manager", None)
        if sm is not None and hasattr(sm, "sync_from_config"):
            sm.sync_from_config()
            if not getattr(sm, "polar_tracking_enabled", True) and hasattr(sm, "clear_tracking"):
                sm.clear_tracking()
        if not self._is_demo_active():
            config.save_config(self.config.__dict__)
        self._sync_snap_popover()
        self.canvas.emit("config-changed")
        self.canvas.queue_draw()

    def toggle_snapping(self) -> None:
        """Toggle master 2D snapping on or off."""
        self._apply_snap_config_change(
            "SNAP_ENABLED", not bool(getattr(self.config, "SNAP_ENABLED", True))
        )

    def toggle_grid_snapping(self) -> None:
        """Toggle snapping to background grid intersections on or off."""
        self._apply_snap_config_change(
            "SNAP_TO_GRID", not bool(getattr(self.config, "SNAP_TO_GRID", False))
        )

    def toggle_smart_guides(self) -> None:
        """Toggle equal-spacing smart guides on or off."""
        self._apply_snap_config_change(
            "ENABLE_SMART_GUIDES",
            not bool(getattr(self.config, "ENABLE_SMART_GUIDES", True)),
        )

    def toggle_polar_tracking(self) -> None:
        """Toggle polar object snap tracking on or off."""
        self._apply_snap_config_change(
            "ENABLE_POLAR_TRACKING",
            not bool(getattr(self.config, "ENABLE_POLAR_TRACKING", True)),
        )

    def toggle_perpendicular_snapping(self) -> None:
        """Toggle perpendicular wall snapping on or off."""
        self._apply_snap_config_change(
            "ENABLE_PERPENDICULAR_SNAPPING",
            not bool(getattr(self.config, "ENABLE_PERPENDICULAR_SNAPPING", True)),
        )

    def toggle_centerline_snapping(self) -> None:
        """Toggle wall intersection snapping on or off."""
        self._apply_snap_config_change(
            "ENABLE_CENTERLINE_SNAPPING",
            not bool(getattr(self.config, "ENABLE_CENTERLINE_SNAPPING", True)),
        )

    def set_polar_angle_increment(self, angle_deg: float) -> None:
        """Set the polar/angle snap increment in degrees and update the canvas."""
        clamped = max(1.0, min(90.0, float(angle_deg)))
        self._apply_snap_config_change("SNAP_TO_ANGLE_INCREMENT", clamped)

    def _on_snap_popover_master_toggled(self, check: Gtk.CheckButton) -> None:
        if getattr(self, "_syncing_snap_popover", False):
            return
        self._apply_snap_config_change("SNAP_ENABLED", bool(check.get_active()))

    def _on_snap_popover_grid_toggled(self, check: Gtk.CheckButton) -> None:
        if getattr(self, "_syncing_snap_popover", False):
            return
        self._apply_snap_config_change("SNAP_TO_GRID", bool(check.get_active()))

    def _on_snap_popover_smart_guides_toggled(self, check: Gtk.CheckButton) -> None:
        if getattr(self, "_syncing_snap_popover", False):
            return
        self._apply_snap_config_change("ENABLE_SMART_GUIDES", bool(check.get_active()))

    def _on_snap_popover_polar_toggled(self, check: Gtk.CheckButton) -> None:
        if getattr(self, "_syncing_snap_popover", False):
            return
        self._apply_snap_config_change("ENABLE_POLAR_TRACKING", bool(check.get_active()))

    def _on_snap_popover_perp_toggled(self, check: Gtk.CheckButton) -> None:
        if getattr(self, "_syncing_snap_popover", False):
            return
        self._apply_snap_config_change(
            "ENABLE_PERPENDICULAR_SNAPPING", bool(check.get_active())
        )

    def _on_snap_popover_centerline_toggled(self, check: Gtk.CheckButton) -> None:
        if getattr(self, "_syncing_snap_popover", False):
            return
        self._apply_snap_config_change(
            "ENABLE_CENTERLINE_SNAPPING", bool(check.get_active())
        )

    def _on_snap_popover_angle_changed(
        self, dropdown: Gtk.DropDown, _pspec: object
    ) -> None:
        if getattr(self, "_syncing_snap_popover", False):
            return
        idx = int(dropdown.get_selected())
        presets = getattr(self, "_polar_angle_presets", ())
        if 0 <= idx < len(presets):
            self.set_polar_angle_increment(presets[idx])

    def _on_snap_popover_open_settings(self, _btn: Gtk.Button) -> None:
        pop = getattr(self, "snap_popover", None)
        if pop is not None:
            pop.popdown()
        GLib.idle_add(
            lambda: (self.on_settings_clicked(None, initial_page_id="snapping"), False)[1]
        )

    def apply_theme_from_config(self) -> None:
        """Apply ``UI_THEME`` to GTK settings and refresh 2D canvas theme state."""
        ui_theme = str(getattr(self.config, "UI_THEME", "system") or "system").lower()
        gtk_settings = Gtk.Settings.get_default()
        if gtk_settings is not None:
            if ui_theme == "dark":
                gtk_settings.set_property("gtk-application-prefer-dark-theme", True)
                self.canvas._system_dark_mode = True
            elif ui_theme == "light":
                gtk_settings.set_property("gtk-application-prefer-dark-theme", False)
                self.canvas._system_dark_mode = False
            else:
                try:
                    self.canvas._system_dark_mode = bool(
                        gtk_settings.get_property("gtk-application-prefer-dark-theme")
                    )
                except (TypeError, ValueError):
                    self.canvas._system_dark_mode = False
        self._sync_2d_style_dropdown()
        if hasattr(self, "canvas") and self.canvas is not None:
            self.canvas.queue_draw()

    def set_ui_theme(self, theme_id: str) -> None:
        """Set ``UI_THEME`` (``system``, ``light``, or ``dark``), persist, and apply."""
        norm = str(theme_id or "system").strip().lower()
        if norm not in ("system", "light", "dark"):
            return
        self.config.UI_THEME = norm
        if not self._is_demo_active():
            config.save_config(self.config.__dict__)
        self.apply_theme_from_config()
        self.canvas.emit("config-changed")

    def toggle_dark_mode(self) -> None:
        """Toggle quickly between Light and Dark UI/canvas theme modes."""
        cur = str(getattr(self.config, "UI_THEME", "system") or "system").lower()
        if cur == "dark":
            self.set_ui_theme("light")
        else:
            self.set_ui_theme("dark")

    def set_2d_render_style(self, style_id: str) -> None:
        """Switch active 2D rendering style and sync config, status bar, and canvas."""
        norm = str(style_id or "standard").strip().lower()
        if norm not in ("standard", "sketch", "blueprint", "presentation"):
            return
        self.config.RENDER_STYLE_2D = norm
        self._sync_2d_style_dropdown()
        if not self._is_demo_active():
            config.save_config(self.config.__dict__)
        self.canvas.emit("config-changed")
        self.canvas.queue_draw()

    def toggle_color_by_layer(self) -> None:
        """Toggle ``COLOR_BY_LAYER`` mode across canvas, LayersPanel, and config."""
        self.config.COLOR_BY_LAYER = not bool(getattr(self.config, "COLOR_BY_LAYER", False))
        if not self._is_demo_active():
            config.save_config(self.config.__dict__)
        self.canvas.emit("config-changed")
        self.canvas.queue_draw()

    def toggle_line_weights(self) -> None:
        """Toggle ``SHOW_LINE_WEIGHTS`` on-screen display and redraw 2D canvas."""
        self.config.SHOW_LINE_WEIGHTS = not bool(
            getattr(self.config, "SHOW_LINE_WEIGHTS", True)
        )
        if not self._is_demo_active():
            config.save_config(self.config.__dict__)
        self.canvas.emit("config-changed")
        self.canvas.queue_draw()

    def on_toolset_changed(self, dropdown: Gtk.DropDown, pspec: GObject.ParamSpec) -> None:
        """
        Handle changes to the active toolset.

        Updates which tools are visible based on the selected toolset, clears any
        current canvas selection, and activates the default (first) tool in the
        newly selected toolset.
        """
        selected_index = dropdown.get_selected()
        toolset_names = list(self.toolset_info["definitions"].keys())
        
        if selected_index < len(toolset_names):
            toolset_name = toolset_names[selected_index]
            visible_tools = self.toolset_info["definitions"][toolset_name]
            
            # Clear selection when switching toolsets
            self.canvas.selected_items = []
            self.canvas.queue_draw()
            
            # Always reset to first tool in the new toolset
            first_tool = visible_tools[0] if visible_tools else "pointer"
            if first_tool in self.tool_buttons:
                self.tool_buttons[first_tool].set_active(True)
            
            # Update visibility
            self.toolset_info["set_visibility"](toolset_name)
            print(f"Switched to toolset: {toolset_name}")
    
    def _on_canvas_content_changed(self, _canvas: object) -> None:
        """Track content revision increments and mark the 3D viewport dirty."""
        self._content_revision += 1
        self.viewport_3d.mark_dirty()

    def update_dirty_state(self, is_dirty: bool) -> None:
        """
        Update the application's dirty state and visual indicator.

        Sets the internal dirty flag and updates the status indicator color and
        tooltip to reflect whether there are unsaved changes. A dirty state is
        shown in red, while a clean state is shown in green.
        """
        self.is_dirty = is_dirty
        if is_dirty:
            self._content_revision += 1
        else:
            self._last_autosaved_revision = self._content_revision

        context = self.dirty_indicator.get_style_context()
        if context.has_class("success"):
            context.remove_class("success")
        if context.has_class("error"):
            context.remove_class("error")

        if self.is_dirty:
            context.add_class("error")
            self.dirty_indicator.set_tooltip_text("Unsaved changes")
        else:
            context.add_class("success")
            self.dirty_indicator.set_tooltip_text("All changes saved")

        self._update_window_title()

    def _update_window_title(self) -> None:
        """Update the main window title with the active project and app name."""
        win = getattr(self, "window", None)
        if win is None:
            return
        app_name = str(
            getattr(self, "_base_app_title", None)
            or getattr(self.config, "WINDOW_TITLE", "EstiSketch")
            or "EstiSketch"
        )
        win.set_title(
            format_window_title(
                app_name,
                filepath=self.current_filepath,
                display_name=self._project_display_name,
                is_dirty=bool(self.is_dirty),
            )
        )

    def _stop_autosave_timer(self) -> None:
        """Cancel any active periodic auto-save GLib timer."""
        if self._autosave_timer_id is not None:
            GLib.source_remove(self._autosave_timer_id)
            self._autosave_timer_id = None

    def _is_demo_active(self) -> bool:
        """Return True when CLI or GUI-triggered demo replay is active."""
        return self._demo_replay_path is not None or self._demo_mode_active

    def _configure_autosave_timer(self) -> None:
        """Start or reschedule the periodic auto-save timer from settings."""
        self._stop_autosave_timer()
        is_demo_fn = getattr(self, "_is_demo_active", None)
        if callable(is_demo_fn) and is_demo_fn():
            return
        if not getattr(self.config, "ENABLE_AUTO_SAVE", True):
            return
        try:
            interval_min = int(getattr(self.config, "AUTO_SAVE_INTERVAL", 5) or 5)
        except (TypeError, ValueError):
            interval_min = 5
        interval_min = max(1, min(60, interval_min))
        self._autosave_timer_id = GLib.timeout_add_seconds(
            interval_min * 60,
            self._on_autosave_tick,
        )

    def _on_autosave_tick(self) -> bool:
        """Periodically snapshot unsaved edits for crash recovery."""
        if not getattr(self.config, "ENABLE_AUTO_SAVE", True):
            self._autosave_timer_id = None
            return False
        if not self.is_dirty or self._content_revision == self._last_autosaved_revision:
            return True
        try:
            self.canvas.views_3d = self.viewport_3d.get_view_state()
            win_w = self.window.get_width() if self.window else int(self.config.WINDOW_WIDTH)
            win_h = self.window.get_height() if self.window else int(self.config.WINDOW_HEIGHT)
            self.autosave_manager.write_autosave(
                self.canvas,
                win_w,
                win_h,
                source_filepath=self.current_filepath or "",
            )
            self._last_autosaved_revision = self._content_revision
            if hasattr(self.canvas, "update_hint"):
                self.canvas.update_hint("Auto-saved recovery snapshot")
        except (OSError, ValueError, RuntimeError) as exc:
            warnings.warn(f"Auto-save failed: {exc}", UserWarning)
        return True

    def _run_startup_dialogs(self) -> bool:
        """Present crash recovery if needed, welcome panel, and background update check."""
        is_demo_fn = getattr(self, "_is_demo_active", None)
        if callable(is_demo_fn) and is_demo_fn():
            return False
        if self._check_crash_recovery():
            self._schedule_startup_update_check()
            return False
        self._present_pending_crash_report()
        if bool(getattr(self.config, "SHOW_WELCOME_PANEL", True)):
            self.show_welcome_panel(from_startup=True)
        elif should_auto_start_tour(
            bool(getattr(self.config, "SHOW_GUIDED_TOUR_ON_STARTUP", True)),
            "no_welcome",
        ):
            GLib.idle_add(lambda: (self.start_guided_tour(), False)[1])
        self._schedule_startup_update_check()
        return False

    def _present_pending_crash_report(self) -> None:
        """Show any recovered native fault report queued before startup."""
        report = self._pending_crash_report
        self._pending_crash_report = None
        if report is not None:
            self.show_crash_dialog(report)

    def _check_crash_recovery(self) -> bool:
        """Check at startup for orphaned auto-save snapshots and prompt recovery."""
        is_demo_fn = getattr(self, "_is_demo_active", None)
        if callable(is_demo_fn) and is_demo_fn():
            return False
        entries = self.autosave_manager.find_recoverable_sessions()
        if not entries or not self.window:
            return False
        dlg = recovery_dialog.show_recovery_dialog(
            self.window,
            entries,
            on_recover=self._recover_autosave_entry,
            on_discard_all=self.autosave_manager.discard_all_recovery_entries,
        )
        if self._pending_crash_report is not None:
            dlg.connect("destroy", lambda *_a: self._present_pending_crash_report())
        return True

    def _recover_autosave_entry(self, entry: RecoveryEntry) -> None:
        """Load a crash-recovery snapshot into the editor as unsaved work."""
        try:
            self._stop_blender_watcher()
            open_project(self.canvas, str(entry.snapshot_path))
            if entry.source_filepath and os.path.exists(entry.source_filepath):
                self.current_filepath = entry.source_filepath
                self._project_display_name = None
            else:
                self.current_filepath = None
                self._project_display_name = (
                    entry.project_name
                    if entry.project_name and entry.project_name != "Untitled"
                    else None
                )
            if hasattr(self.canvas, "undo_stack"):
                self.canvas.undo_stack.clear()
            if hasattr(self.canvas, "redo_stack"):
                self.canvas.redo_stack.clear()
            self.canvas.save_state()
            self._refresh_sidebar_layers()
            self.viewport_3d.reset_for_new_project(
                getattr(self.canvas, "views_3d", {})
            )
            self.canvas.queue_draw()
            self.update_dirty_state(True)

            win_w = self.window.get_width() if self.window else int(self.config.WINDOW_WIDTH)
            win_h = self.window.get_height() if self.window else int(self.config.WINDOW_HEIGHT)
            self.autosave_manager.write_autosave(
                self.canvas,
                win_w,
                win_h,
                source_filepath=self.current_filepath or "",
            )
            self._last_autosaved_revision = self._content_revision
            self.autosave_manager.discard_recovery_entry(entry)
            if hasattr(self.canvas, "update_hint"):
                self.canvas.update_hint(
                    f"Recovered unsaved work from {entry.project_name}"
                )
        except (OSError, ValueError, RuntimeError) as exc:
            self._show_message_dialog(
                "Unable to Recover Project",
                str(exc),
                Gtk.MessageType.ERROR,
            )

    def _on_canvas_selection_changed(self, _canvas: object, selected: object) -> None:
        if hasattr(self, "properties_dock") and self.properties_dock:
            self.properties_dock.refresh_tabs(selected)
        self.viewport_3d.sync_selection_from_canvas()

    def on_key_pressed(self, controller: Gtk.EventControllerKey, keyval: int, keycode: int, state: Gdk.ModifierType) -> bool:
        """
        Handle global keyboard shortcuts and tool commands.

        Interprets key presses with and without modifier keys (Ctrl, Shift) to:
        - Switch active drawing tools
        - Control canvas editing actions (undo/redo, copy/paste, delete)
        - Finalize or cancel in-progress drawing operations
        - Trigger application commands (open, save, export, help, zoom)

        Returns True if the key event was handled and should not propagate further,
        otherwise returns False.
        """
        keyname = (Gdk.keyval_name(keyval) or "").lower()
        ctrl_pressed = bool(state & Gdk.ModifierType.CONTROL_MASK) or (
            sys.platform == "darwin" and bool(state & Gdk.ModifierType.META_MASK)
        )
        shift_pressed = bool(state & Gdk.ModifierType.SHIFT_MASK)
        alt_pressed = bool(state & Gdk.ModifierType.ALT_MASK)

        # Route inline modeless measurement keys before Escape or single-letter shortcuts.
        if all((
            not ctrl_pressed,
            not alt_pressed,
            getattr(self, "view_mode", "2d") != "3d",
        )):
            focus_w = self.window.get_focus() if hasattr(self, "window") and self.window else None
            in_text = isinstance(focus_w, (Gtk.Editable, Gtk.TextView))
            inline_active_fn = getattr(self.canvas, "is_inline_measurement_active", None)
            if not in_text and callable(inline_active_fn) and bool(inline_active_fn()):
                uni = Gdk.keyval_to_unicode(keyval)
                ch = chr(uni) if uni and uni > 0 else ""
                if self.canvas.handle_inline_measurement_key(keyname, ch):
                    return True

        # Handle Escape regardless of Shift so holding Shift+Esc still cancels/finishes.
        if keyname == "escape" and not ctrl_pressed:
            if self.canvas.tool_mode in ("calibrate_blueprint", "move_blueprint", "straighten_blueprint"):
                self.canvas.cancel_blueprint_tool()
                return True
            if self.canvas.tool_mode == "draw_walls" and self.canvas.drawing_wall:
                self.canvas.finish_wall_chain()
                return True

        if not ctrl_pressed and not shift_pressed:
            if keyname == "v":
                self.tool_buttons["pointer"].set_active(True)
                return True
            elif keyname == "p":
                self.tool_buttons["panning"].set_active(True)
                return True
            elif keyname == "w":
                self.tool_buttons["draw_walls"].set_active(True)
                return True
            elif keyname == "r":
                if self.canvas.tool_mode in ("add_fixture", "add_kitchen_layout"):
                    self.canvas.rotate_active_fixture_preview(90.0)
                    return True
                elif self.canvas.tool_mode == "draw_cabinet_run":
                    self.canvas.cabinet_run_side = -1.0 if getattr(self.canvas, "cabinet_run_side", 1.0) >= 0.0 else 1.0
                    self.canvas._cabinet_run_manual_side = True
                    self.canvas.queue_draw()
                    return True
                elif self.canvas.tool_mode == "add_column":
                    self.canvas.rotate_active_column_preview(90.0)
                    return True
                self.tool_buttons["draw_rooms"].set_active(True)
                return True
            elif keyname == "f":
                if self.tool_buttons["add_fixture"].get_active():
                    self._open_fixture_browser()
                else:
                    self.tool_buttons["add_fixture"].set_active(True)
                return True
            elif keyname == "k":
                if self.tool_buttons["add_kitchen_layout"].get_active():
                    self._open_kitchen_layout_dialog()
                else:
                    self.tool_buttons["add_kitchen_layout"].set_active(True)
                return True
            elif keyname == "o":
                self.tool_buttons["add_floor_opening"].set_active(True)
                return True
            elif keyname == "d":
                self.tool_buttons["add_doors"].set_active(True)
                return True
            elif keyname == "a":
                self.tool_buttons["add_windows"].set_active(True)
                return True
            elif keyname == "l":
                self.tool_buttons["add_polyline"].set_active(True)
                return True
            elif keyname == "t":
                self.tool_buttons["add_text"].set_active(True)
                return True
            elif keyname == "m":
                self.tool_buttons["add_dimension"].set_active(True)
                return True
            elif keyname == "s":
                self.tool_buttons["add_stair"].set_active(True)
                return True
            elif keyname == "escape":
                if self.canvas.tool_mode in ("calibrate_blueprint", "move_blueprint", "straighten_blueprint"):
                    self.canvas.cancel_blueprint_tool()
                    return True
                if self.canvas.tool_mode == "draw_walls" and self.canvas.drawing_wall:
                    self.canvas.finish_wall_chain()
                    return True
                if self.canvas.tool_mode == "add_polyline" and self.canvas.drawing_polyline:
                    self.canvas.save_state()
                    if self.canvas.polylines:
                        self.canvas.polyline_sets.append(
                            self.canvas.polylines.copy())
                    self.canvas.drawing_polyline = False
                    self.canvas.current_polyline_start = None
                    self.canvas.current_polyline_preview = None
                    self.canvas.polylines = []
                    from EstiSketch.Resources.tool_hints import TOOL_HINTS
                    self.canvas.update_hint(TOOL_HINTS["add_polyline"])
                    self.canvas.save_state()
                    self.canvas.queue_draw()
                    return True
                elif self.canvas.tool_mode == "draw_rooms" and self.canvas.current_room_points:
                    self.canvas.save_state()
                    self.canvas.finalize_room()
                    self.canvas.save_state()
                    self.canvas.queue_draw()
                    return True
                elif self.canvas.tool_mode == "add_floor_opening" and getattr(self.canvas, "current_opening_points", None):
                    self.canvas.finalize_floor_opening()
                    return True
                elif self.canvas.tool_mode in ("add_fixture", "add_kitchen_layout", "draw_cabinet_run"):
                    if hasattr(self.canvas, "_reset_fixture_interaction_state"):
                        self.canvas._reset_fixture_interaction_state()
                    from EstiSketch.Resources.tool_hints import TOOL_HINTS
                    self.canvas.update_hint(TOOL_HINTS.get(self.canvas.tool_mode, ""))
                    self.canvas.queue_draw()
                    return True
                elif self.canvas.tool_mode in ("add_column", "add_column_array"):
                    if hasattr(self.canvas, "_reset_column_interaction_state"):
                        self.canvas._reset_column_interaction_state()
                    from EstiSketch.Resources.tool_hints import TOOL_HINTS
                    self.canvas.update_hint(TOOL_HINTS.get(self.canvas.tool_mode, ""))
                    self.canvas.queue_draw()
                    return True
                elif self.canvas.tool_mode == "add_beam" and getattr(self.canvas, "drawing_beam", False):
                    if hasattr(self.canvas, "_reset_beam_interaction_state"):
                        self.canvas._reset_beam_interaction_state()
                    from EstiSketch.Resources.tool_hints import TOOL_HINTS
                    self.canvas.update_hint(TOOL_HINTS.get("add_beam", ""))
                    self.canvas.queue_draw()
                    return True
                elif all((
                    self.canvas.tool_mode == "add_railing",
                    getattr(self.canvas, "drawing_railing", False),
                )):
                    if hasattr(self.canvas, "_finish_railing_chain"):
                        self.canvas._finish_railing_chain()
                    elif hasattr(self.canvas, "_reset_railing_interaction_state"):
                        self.canvas._reset_railing_interaction_state()
                    return True
                elif self.canvas.tool_mode == "add_stair" and getattr(self.canvas, "action_state", "idle") != "idle":
                    self.canvas.temp_object = None
                    self.canvas.temp_start_point = None
                    self.canvas.action_state = "idle"
                    from EstiSketch.Resources.tool_hints import TOOL_HINTS
                    self.canvas.update_hint(TOOL_HINTS["add_stair"])
                    self.canvas.queue_draw()
                    return True
                elif self.canvas.tool_mode == "add_dimension" and getattr(self.canvas, "drawing_dimension", False):
                    self.canvas.drawing_dimension = False
                    self.canvas.dimension_start = None
                    self.canvas.dimension_end = None
                    self.canvas.dimension_offset_preview = None
                    from EstiSketch.Resources.tool_hints import TOOL_HINTS
                    self.canvas.update_hint(TOOL_HINTS["add_dimension"])
                    self.canvas.queue_draw()
                    return True
                elif self.canvas.tool_mode == "add_radial_dimension" and getattr(
                    self.canvas, "drawing_radial_dimension", False
                ):
                    self.canvas.drawing_radial_dimension = False
                    self.canvas.radial_dim_center = None
                    self.canvas.radial_dim_radius = None
                    self.canvas.radial_dim_target = None
                    from EstiSketch.Resources.tool_hints import TOOL_HINTS
                    self.canvas.update_hint(TOOL_HINTS["add_radial_dimension"])
                    self.canvas.queue_draw()
                    return True
                elif self.canvas.tool_mode == "add_circle" and getattr(self.canvas, "drawing_circle", False):
                    self.canvas.drawing_circle = False
                    self.canvas.circle_center = None
                    self.canvas.circle_radius_preview = None
                    from EstiSketch.Resources.tool_hints import TOOL_HINTS
                    self.canvas.update_hint(TOOL_HINTS["add_circle"])
                    self.canvas.queue_draw()
                    return True
                elif self.canvas.tool_mode == "add_arc" and getattr(self.canvas, "drawing_arc", False):
                    self.canvas.drawing_arc = False
                    self.canvas.arc_start = None
                    self.canvas.arc_end = None
                    self.canvas.arc_preview_point = None
                    from EstiSketch.Resources.tool_hints import TOOL_HINTS
                    self.canvas.update_hint(TOOL_HINTS["add_arc"])
                    self.canvas.queue_draw()
                    return True
                elif self.canvas.tool_mode == "draw_roof_polygon":
                    if (
                        getattr(self.canvas, "current_roof_polygon_points", None)
                        or getattr(self.canvas, "roof_polygon_rect_start", None) is not None
                    ):
                        self.canvas.cancel_roof_polygon_drawing()
                        return True
                elif self.canvas.tool_mode == "add_dimension_chain" and getattr(self.canvas, 'drawing_dimension_chain', False):
                    self.canvas.drawing_dimension_chain = False
                    self.canvas.dimension_chain_points = []
                    self.canvas.dimension_chain_offset = None
                    from EstiSketch.Resources.tool_hints import TOOL_HINTS
                    self.canvas.update_hint(TOOL_HINTS.get("add_dimension_chain", ""))
                    self.canvas.queue_draw()
                    return True
                elif self.canvas.tool_mode == "add_leader" and getattr(self.canvas, 'drawing_leader', False):
                    self.canvas.drawing_leader = False
                    self.canvas.leader_tip = None
                    self.canvas.leader_elbow = None
                    from EstiSketch.Resources.tool_hints import TOOL_HINTS
                    self.canvas.update_hint(TOOL_HINTS.get("add_leader", ""))
                    self.canvas.queue_draw()
                    return True
            elif keyname == "f1":
                self.on_help_clicked(None)
                return True
            elif keyname in ("delete", "backspace"):
                if (
                    keyname == "backspace"
                    and self.canvas.tool_mode == "draw_roof_polygon"
                    and getattr(self.canvas, "current_roof_polygon_points", None)
                ):
                    self.canvas.undo_last_roof_polygon_vertex()
                    return True
                if self.canvas.selected_items:
                    # Handle deleting a selected polygon roof vertex cleanly without deleting the roof.
                    first_sel = self.canvas.selected_items[0]
                    if (
                        len(self.canvas.selected_items) == 1
                        and first_sel.get("type") == "roof_vertex"
                    ):
                        r_obj, v_idx = first_sel["object"]
                        self.canvas.delete_polygon_roof_vertex(r_obj, v_idx)
                        return True
                    self.canvas.delete_selected()
                    self.canvas.save_state()
                    self.canvas.queue_draw()
                    return True
            elif keyname == "return":
                if self.canvas.tool_mode == "straighten_blueprint":
                    self.canvas.apply_straighten()
                    return True
                elif (
                    self.canvas.tool_mode == "draw_roof_polygon"
                    and len(getattr(self.canvas, "current_roof_polygon_points", [])) >= 3
                ):
                    self.canvas.finalize_roof_polygon()
                    return True
                elif self.canvas.tool_mode == "add_dimension_chain" and getattr(self.canvas, 'drawing_dimension_chain', False):
                    self.canvas.finalize_dimension_chain()
                    return True
                elif self.canvas.tool_mode == "add_leader" and getattr(self.canvas, 'drawing_leader', False):
                    self.canvas.finalize_leader()
                    return True
                self.canvas.enter_wall_length()
                return True
            elif keyname == "c":
                self.tool_buttons["add_circle"].set_active(True)
                return True
            elif keyname == "tab":
                if hasattr(self.canvas, 'cycle_selection_at_mouse'):
                    self.canvas.cycle_selection_at_mouse()
                return True

        elif shift_pressed and not ctrl_pressed:
            if keyname == "a":
                 self.tool_buttons["add_arc"].set_active(True)
                 return True
            elif keyname == "r":
                 self.tool_buttons["design_roof"].set_active(True)
                 return True
            elif keyname == "k":
                 self.tool_buttons["draw_cabinet_run"].set_active(True)
                 return True
            elif keyname == "l":
                self.tool_buttons["draw_roof_polygon"].set_active(True)
                return True
            elif keyname == "m":
                 self.tool_buttons["add_dimension_chain"].set_active(True)
                 return True
            elif keyname == "d":
                self.tool_buttons["add_radial_dimension"].set_active(True)
                return True
            elif keyname == "t":
                 self.tool_buttons["add_leader"].set_active(True)
                 return True
            elif keyname == "p":
                 self.tool_buttons["add_column"].set_active(True)
                 return True
            elif keyname == "e":
                 self.tool_buttons["add_column_array"].set_active(True)
                 return True
            elif keyname == "b":
                 self.tool_buttons["add_beam"].set_active(True)
                 return True
            elif keyname == "g":
                self.tool_buttons["add_railing"].set_active(True)
                return True
            elif keyname == "c":
                if self.canvas.tool_mode == "draw_walls" and self.canvas.drawing_wall and self.canvas.walls:
                    self.canvas.toggle_wall_curve_mode()
                    return True


        if ctrl_pressed and not shift_pressed:
            if keyname in ("p", "e"):
                self.on_print()
                return True
            if keyname == "z":
                self.canvas.undo()
                return True
            elif keyname == "y":
                self.canvas.redo()
                return True
            elif keyname == "c":
                self.canvas.copy_selected()
                return True
            elif keyname == "x":
                self.canvas.cut_selected()
                return True
            elif keyname == "v":
                self.canvas.paste()
                return True
            elif keyname == "o":
                self.show_open_dialog()
                return True
            elif keyname == "n":
                self.on_new(None, None)
                return True
            elif keyname == "j":
                self.canvas.join_selected_walls(None)
                return True
            elif keyname == "s":
                 self.show_save_dialog()
                 return True
            elif keyname == "o":
                self.show_open_dialog()
                return True
            elif keyname == "comma":
                self.on_settings_clicked(None)
                return True
            elif keyname == "equal":
                self.on_zoom_in_clicked(None)
                return True
            elif keyname == "minus":
                self.on_zoom_out_clicked(None)
                return True
            elif keyname == "0":
                self.on_zoom_reset_clicked(None)
                return True
            elif keyname == "a":
                self.canvas.select_all()
                return True
            elif keyname == "g":
                if hasattr(self.canvas, "group_selected"):
                    self.canvas.group_selected()
                return True
            elif keyname == "k" and not alt_pressed:
                self.open_command_palette()
                return True
            elif keyname == "q":
                self.on_exit(None, None)
                return True

        if ctrl_pressed and shift_pressed:
            if keyname == "g":
                if hasattr(self.canvas, "ungroup_selected"):
                    self.canvas.ungroup_selected()
                return True
            elif keyname == "s":
                self.show_save_as_dialog()
                return True
            elif keyname == "l":
                self.on_layout_checks(None, None)
                return True

        if self.plugin_context is not None:
            for shortcut in self.plugin_context.shortcuts:
                if (
                    shortcut.key.lower() == keyname
                    and bool(shortcut.ctrl) == ctrl_pressed
                    and bool(shortcut.shift) == shift_pressed
                    and bool(shortcut.alt) == alt_pressed
                ):
                    shortcut.callback()
                    return True

        return False

    def _record_recent_command(self, cmd: CommandSpec) -> None:
        """Record an executed Command Palette item at the front of recent history."""
        cid = cmd.command_id
        if cid in self._command_palette_recent:
            self._command_palette_recent.remove(cid)
        self._command_palette_recent.insert(0, cid)
        del self._command_palette_recent[12:]

    def _get_favorite_command_ids(self) -> list[str]:
        """Return combined favorite command IDs and favorite fixture quick-place IDs."""
        cfg = self.config
        fav_cmds = [
            str(cid) for cid in (getattr(cfg, "FAVORITE_COMMANDS", None) or []) if cid
        ]
        fav_fix = [
            f"fixture.place.{sym}"
            for sym in (getattr(cfg, "FAVORITE_FIXTURES", None) or [])
            if sym
        ]
        return list(dict.fromkeys(fav_cmds + fav_fix))

    def _toggle_favorite_command(self, cmd: CommandSpec) -> bool:
        """Pin or unpin ``cmd`` in ``FAVORITE_COMMANDS`` or ``FAVORITE_FIXTURES``."""
        cid = cmd.command_id
        if cid.startswith("fixture.place."):
            sym = cid[len("fixture.place."):]
            cur = [str(x) for x in (getattr(self.config, "FAVORITE_FIXTURES", None) or []) if x]
            if sym in cur:
                cur = [x for x in cur if x != sym]
                now_fav = False
            else:
                cur.insert(0, sym)
                now_fav = True
            self.config.FAVORITE_FIXTURES = cur
        else:
            cur = [str(x) for x in (getattr(self.config, "FAVORITE_COMMANDS", None) or []) if x]
            if cid in cur:
                cur = [x for x in cur if x != cid]
                now_fav = False
            else:
                cur.insert(0, cid)
                now_fav = True
            self.config.FAVORITE_COMMANDS = cur
        if not self._is_demo_active():
            config.save_config(self.config.__dict__)
        return now_fav

    def open_command_palette(self, *_args: object) -> CommandPaletteDialog | None:
        """Open (or toggle closed) the global ``Ctrl+K`` Command Palette dialog."""
        existing = self._command_palette
        if existing is not None:
            existing.close_palette()
            self._command_palette = None
            return None

        commands = build_command_catalog(self)
        palette = CommandPaletteDialog(
            getattr(self, "window", None),
            commands,
            recent_ids=self._command_palette_recent,
            favorite_ids=self._get_favorite_command_ids(),
            on_toggle_favorite=self._toggle_favorite_command,
            on_executed=self._record_recent_command,
        )

        def _on_palette_closed(*_close_args: object) -> bool:
            if self._command_palette is palette:
                self._command_palette = None
            return False

        palette.connect("close-request", _on_palette_closed)
        palette.connect("destroy", lambda *_a: _on_palette_closed())
        self._command_palette = palette
        present_child_window(palette, self.window)
        return palette

    def on_zoom_in_clicked(self, button: Gtk.Button) -> None:
        """
        Zoom the canvas in, centered on the current view.

        Increases the canvas zoom level by a fixed increment, using the center
        of the visible canvas as the zoom focal point.
        """
        center_x = self.canvas.get_width() / 2
        center_y = self.canvas.get_height() / 2
        self.canvas.adjust_zoom(1.1, center_x, center_y)

    def on_zoom_out_clicked(self, button: Gtk.Button) -> None:
        """
        Zoom the canvas out, centered on the current view.

        Decreases the canvas zoom level by a fixed increment, using the center
        of the visible canvas as the zoom focal point.
        """
        center_x = self.canvas.get_width() / 2
        center_y = self.canvas.get_height() / 2
        self.canvas.adjust_zoom(0.9, center_x, center_y)

    def on_zoom_reset_clicked(self, button: Gtk.Button) -> None:
        """
        Reset the canvas zoom to its default level.

        Sets the canvas zoom level to 1.0 (100%), centered on the current view.
        """
        self.canvas.reset_zoom()

    def on_print(self) -> None:
        """Open the active plugin print dialog or Free basic print / PDF dialog."""
        name = ""
        if self.current_filepath:
            name = os.path.splitext(os.path.basename(self.current_filepath))[0]
        handler = (
            self.plugin_context.active_print_handler()
            if getattr(self, "plugin_context", None) is not None
            else None
        )
        if callable(handler):
            handler(
                self.window,
                self.canvas,
                name,
                on_settings_changed=lambda: self.update_dirty_state(True),
            )
            return
        basic_print.show_basic_print_dialog(
            self.window,
            self.canvas,
            default_name=name or "plan",
        )

    def on_export_image(self, action: Gio.SimpleAction, parameter: object) -> None:
        """Handle File -> Export Image (PNG / JPG)... action."""
        self.show_image_export_dialog()

    def show_image_export_dialog(self, initial_source: Optional[str] = None) -> None:
        """Open the PNG / JPG export dialog for 2D floor plans or 3D snapshots."""
        src = initial_source or ("3d" if self.view_mode == "3d" else "2d")
        stem = "project"
        if self.current_filepath:
            stem = os.path.splitext(os.path.basename(self.current_filepath))[0] or "project"

        def _on_exported(path: str, nbytes: int) -> None:
            if hasattr(self.canvas, "update_hint"):
                self.canvas.update_hint(f"Exported image ({nbytes} bytes): {path}")

        image_export_dialog.show_image_export_dialog(
            self.window,
            self.canvas,
            self.viewport_3d,
            default_stem=stem,
            initial_source=src,
            on_exported=_on_exported,
        )

    def on_project_summary(self, action: object, parameter: object) -> None:
        """Open or focus the non-modal Project Summary window."""
        if self._summary_window is not None:
            self._summary_window.present()
            return
        win = summary_panel.show_summary_dialog(self.window, self.canvas)
        win.connect(
            "close-request",
            lambda _w: (setattr(self, "_summary_window", None), False)[1],
        )
        self._summary_window = win

    def on_building_units(self, action: object, parameter: object) -> None:
        """Open or focus the non-modal Building Units (Multi-Family) window."""
        if self._building_units_window is not None:
            self._building_units_window.present()
            return
        win = building_units_dialog.show_building_units_dialog(self.window, self.canvas)
        win.connect(
            "close-request",
            lambda _w: (setattr(self, "_building_units_window", None), False)[1],
        )
        self._building_units_window = win

    def _activate_tool_mode(self, mode: str) -> None:
        """Activate a drafting tool mode while keeping toolbar toggle buttons synced."""
        tool_buttons = getattr(self, "tool_buttons", None)
        if isinstance(tool_buttons, dict) and mode in tool_buttons:
            btn = tool_buttons[mode]
            if isinstance(btn, Gtk.ToggleButton):
                if not btn.get_active():
                    btn.set_active(True)
                return
        self.canvas.set_tool_mode(mode)

    def set_view_mode(self, mode: str) -> None:
        """Switch central workspace between ``'2d'``, ``'split'``, and ``'3d'``."""
        norm = mode.lower()
        if norm not in ("2d", "split", "3d"):
            return
        self.view_mode = norm
        canvas_widget = getattr(self, "canvas_overlay", None) or self.canvas
        if self.workspace_paned.get_start_child() is not canvas_widget:
            self.workspace_paned.set_start_child(canvas_widget)
        if self.workspace_paned.get_end_child() is not self.viewport_3d:
            self.workspace_paned.set_end_child(self.viewport_3d)
        if norm == "2d":
            self.canvas.set_visible(True)
            canvas_widget.set_visible(True)
            self.viewport_3d.set_visible(False)
        elif norm == "3d":
            self.canvas.set_visible(False)
            canvas_widget.set_visible(False)
            self.viewport_3d.set_visible(True)
            self.viewport_3d.ensure_synced_for_display()
        else:
            self.canvas.set_visible(True)
            canvas_widget.set_visible(True)
            self.viewport_3d.set_visible(True)
            alloc_w = self.workspace_paned.get_allocated_width()
            if alloc_w > 100:
                self.workspace_paned.set_position(alloc_w // 2)
            self.viewport_3d.ensure_synced_for_display()
        if self._guided_tour is not None:
            self._guided_tour.notify_view_mode(self.view_mode)
        if hasattr(self, "style_2d_dropdown"):
            self.style_2d_dropdown.set_visible(norm != "3d")
        if hasattr(self, "snap_menu_btn"):
            self.snap_menu_btn.set_visible(norm != "3d")

    def on_export_glb(self, action: Gio.SimpleAction, parameter: object) -> None:
        """Handle File -> Export 3D Model (.glb) action."""
        self.show_export_glb_dialog()

    def on_export_obj(self, action: Gio.SimpleAction, parameter: object) -> None:
        """Handle File -> Export 3D Model (.obj) action."""
        self.show_export_obj_dialog()

    def show_export_obj_dialog(
        self,
        *,
        cancellable: Gio.Cancellable | None = None,
        initial_name: str | None = None,
    ) -> Gtk.FileDialog:
        """Prompt user for a destination path and export the 3D scene as `.obj` + `.mtl`."""
        dlg = Gtk.FileDialog.new()
        dlg.set_title("Export 3D Model (.obj)")
        dlg.set_modal(True)
        if initial_name:
            dlg.set_initial_name(initial_name)
        elif self.current_filepath:
            stem = os.path.splitext(os.path.basename(self.current_filepath))[0]
            dlg.set_initial_name(f"{stem}.obj")
        elif self._project_display_name:
            dlg.set_initial_name(f"{self._project_display_name}.obj")
        else:
            dlg.set_initial_name("house.obj")

        obj_filter = Gtk.FileFilter()
        obj_filter.set_name("Wavefront OBJ (*.obj)")
        obj_filter.add_pattern("*.obj")
        filter_store = Gio.ListStore.new(Gtk.FileFilter)
        filter_store.append(obj_filter)
        dlg.set_filters(filter_store)
        dlg.set_default_filter(obj_filter)

        retain_file_dialog(dlg)
        dlg.save(self.window, cancellable, self._on_export_obj_done, None)
        return dlg

    def _on_export_obj_done(
        self, obj: Gtk.FileDialog, result: Gio.AsyncResult, _user_data: object
    ) -> None:
        try:
            file = obj.save_finish(result)
        except Exception:
            return
        finally:
            release_file_dialog(obj)
        if not file:
            return
        path = file.get_path()
        if not path:
            return
        if not path.lower().endswith(".obj"):
            path += ".obj"
        try:
            nbytes = self.viewport_3d.export_obj_to_path(path)
            mtl_path = os.path.splitext(path)[0] + ".mtl"
            if hasattr(self.canvas, "update_hint"):
                self.canvas.update_hint(
                    f"Exported 3D model ({nbytes} bytes): {path} (+ {os.path.basename(mtl_path)})"
                )
        except (OSError, RuntimeError, ValueError) as exc:
            self._show_message_dialog(
                "Unable to Export .obj", str(exc), Gtk.MessageType.ERROR
            )

    def show_export_glb_dialog(
        self,
        *,
        cancellable: Gio.Cancellable | None = None,
        initial_name: str | None = None,
    ) -> Gtk.FileDialog:
        """Prompt user for a destination path and export the 3D scene as a `.glb` file."""
        dlg = Gtk.FileDialog.new()
        dlg.set_title("Export 3D Model (.glb)")
        dlg.set_modal(True)
        if initial_name:
            dlg.set_initial_name(initial_name)
        elif self.current_filepath:
            stem = os.path.splitext(os.path.basename(self.current_filepath))[0]
            dlg.set_initial_name(f"{stem}.glb")
        elif self._project_display_name:
            dlg.set_initial_name(f"{self._project_display_name}.glb")
        else:
            dlg.set_initial_name("house.glb")

        glb_filter = Gtk.FileFilter()
        glb_filter.set_name("glTF 2.0 Binary (*.glb)")
        glb_filter.add_pattern("*.glb")
        filter_store = Gio.ListStore.new(Gtk.FileFilter)
        filter_store.append(glb_filter)
        dlg.set_filters(filter_store)
        dlg.set_default_filter(glb_filter)

        retain_file_dialog(dlg)
        dlg.save(self.window, cancellable, self._on_export_glb_done, None)
        return dlg

    def select_tool_for_demo(self, tool_name: str) -> None:
        """Activate a toolbar drafting tool cleanly without opening modal popups."""
        self._suppress_tool_popups = True
        try:
            btn = getattr(self, "tool_buttons", {}).get(tool_name)
            if btn is not None:
                if not btn.get_active():
                    btn.set_active(True)
                else:
                    self.canvas.set_tool_mode(tool_name)
            else:
                self.canvas.set_tool_mode(tool_name)
        finally:
            self._suppress_tool_popups = False

    def _start_demo_replay(self) -> bool:
        """Launch automated promo demo playback via the ``estisketch-demo-studio`` plugin."""
        if self._demo_replay_path is None:
            return False
        launcher = getattr(self, "_demo_studio_launcher", None)
        if callable(launcher):
            self._demo_controller = launcher(
                self._demo_replay_path,
                speed=self._demo_speed,
                exit_on_finish=self._demo_exit_on_finish,
            )
            return False
        try:
            from estisketch_demo_studio.replay import DemoReplayConfig, DemoReplayController
        except ImportError:
            warnings.warn(
                "estisketch-demo-studio plugin is not installed or enabled; "
                "cannot run --demo-replay.",
                UserWarning,
            )
            return False

        controller = DemoReplayController(
            self,
            self._demo_replay_path,
            speed=self._demo_speed,
            exit_on_finish=self._demo_exit_on_finish,
            config=DemoReplayConfig(show_canvas_status_pill=True),
        )
        self._demo_controller = controller
        controller.start()
        return False

    def _on_export_glb_done(
        self, obj: Gtk.FileDialog, result: Gio.AsyncResult, _user_data: object
    ) -> None:
        try:
            file = obj.save_finish(result)
        except Exception:
            return
        finally:
            release_file_dialog(obj)
        if not file:
            return
        path = file.get_path()
        if not path:
            return
        if not path.lower().endswith(".glb"):
            path += ".glb"
        try:
            nbytes = self.viewport_3d.export_glb_to_path(path)
            if hasattr(self.canvas, "update_hint"):
                self.canvas.update_hint(f"Exported 3D model ({nbytes} bytes): {path}")
        except (OSError, RuntimeError, ValueError) as exc:
            self._show_message_dialog(
                "Unable to Export .glb", str(exc), Gtk.MessageType.ERROR
            )

    def _show_message_dialog(
        self,
        title: str,
        message: str,
        msg_type: Gtk.MessageType = Gtk.MessageType.INFO,
    ) -> None:
        """Display a simple modal status or error message dialog."""
        dlg = Gtk.MessageDialog(
            transient_for=self.window,
            modal=True,
            message_type=msg_type,
            buttons=Gtk.ButtonsType.OK,
            text=title,
            secondary_text=message,
        )
        dlg.connect("response", lambda d, _r: d.destroy())
        present_child_window(dlg, self.window)

    def on_import_3d_asset(
        self, action: Gio.SimpleAction, parameter: object
    ) -> None:
        """Handle File -> Import 3D Fixture / Model (.obj / .glb / .gltf)."""
        self.show_import_3d_asset_dialog()

    def show_import_3d_asset_dialog(self, initial_path: str = "") -> None:
        """Open the 4-step `.glb`/`.gltf`/`.obj` Import Wizard dialog."""
        from .Dialogs.asset_import_wizard import AssetImportWizard

        dlg = AssetImportWizard(
            self.window,
            canvas=self.canvas,
            initial_path=initial_path,
            on_imported=self._on_fixture_asset_imported,
        )
        present_child_window(dlg, self.window)

    def show_asset_pack_manager_dialog(self) -> None:
        """Open or focus the non-modal `.esk-pack` Asset Pack Manager dialog."""
        existing = getattr(self, "_asset_pack_manager_dialog", None)
        if existing is not None and existing.get_visible():
            existing.present()
            return
        from .Dialogs.asset_pack_manager import AssetPackManagerDialog

        dlg = AssetPackManagerDialog(
            parent=self.window,
            config_ns=self.config,
            on_packs_changed=self._on_asset_packs_changed,
        )

        def _clear_pack_ref(*_a: object) -> bool:
            if getattr(self, "_asset_pack_manager_dialog", None) is dlg:
                self._asset_pack_manager_dialog = None
            return False

        dlg.connect("close-request", _clear_pack_ref)
        dlg.connect("destroy", lambda *_a: _clear_pack_ref())
        self._asset_pack_manager_dialog = dlg
        present_child_window(dlg, self.window)

    def _on_asset_packs_changed(self) -> None:
        """Refresh dock combos, browser, and 3D viewport after `.esk-pack` changes."""
        if hasattr(self, "properties_dock") and self.properties_dock:
            fp = getattr(self.properties_dock, "fixture_page", None)
            if fp is not None and hasattr(fp, "refresh_catalog_choices"):
                fp.refresh_catalog_choices()
        fb = getattr(self, "_fixture_browser_win", None)
        if fb is not None and hasattr(fb, "_populate_list"):
            fb._populate_list()
        if hasattr(self, "viewport_3d") and self.viewport_3d is not None:
            if hasattr(self.viewport_3d, "register_user_asset_roots"):
                self.viewport_3d.register_user_asset_roots(force=True)
            self.viewport_3d.mark_dirty()

    def on_import_material(
        self, action: Gio.SimpleAction, parameter: object
    ) -> None:
        """Handle File -> Import PBR Material / Texture."""
        self.show_import_material_dialog()

    def show_import_material_dialog(self) -> None:
        """Open the PBR Material / Texture Importer dialog."""
        from .Dialogs.material_importer import MaterialImporterDialog

        dlg = MaterialImporterDialog(
            self.window,
            on_imported=self._on_material_presets_imported,
        )
        present_child_window(dlg, self.window)

    def _on_fixture_asset_imported(self, symbol_type: str) -> None:
        """Refresh dock combos, browser, and 3D viewport after importing a fixture."""
        if hasattr(self, "properties_dock") and self.properties_dock:
            fp = getattr(self.properties_dock, "fixture_page", None)
            if fp is not None and hasattr(fp, "refresh_catalog_choices"):
                fp.refresh_catalog_choices()
        fb = getattr(self, "_fixture_browser_win", None)
        if fb is not None and hasattr(fb, "_populate_list"):
            fb._populate_list()
        if hasattr(self, "viewport_3d") and self.viewport_3d is not None:
            if hasattr(self.viewport_3d, "register_user_asset_roots"):
                self.viewport_3d.register_user_asset_roots(force=True)
            self.viewport_3d.mark_dirty()
        if hasattr(self.canvas, "update_hint"):
            self.canvas.update_hint(f"Imported 3D fixture '{symbol_type}'")

    def _on_material_presets_imported(self, presets: list) -> None:
        """Refresh 3D brush presets and properties dock after importing PBR materials."""
        if hasattr(self, "properties_dock") and self.properties_dock:
            fp = getattr(self.properties_dock, "fixture_page", None)
            if fp is not None and hasattr(fp, "refresh_catalog_choices"):
                fp.refresh_catalog_choices()
        if hasattr(self, "viewport_3d") and self.viewport_3d is not None:
            if hasattr(self.viewport_3d, "refresh_material_presets"):
                self.viewport_3d.refresh_material_presets()
            self.viewport_3d.mark_dirty()
        if hasattr(self.canvas, "update_hint"):
            self.canvas.update_hint(
                f"Imported {len(presets)} PBR material preset(s)"
            )

    def _import_3d_asset_from_path(self, src_path: str) -> None:
        if not src_path:
            return
        try:
            cache_dir = esk_archive.materialize_project_assets(self.canvas)
            assets_dir = cache_dir / "assets"
            assets_dir.mkdir(parents=True, exist_ok=True)
            src = Path(src_path)
            safe_stem = "".join(
                ch if (ch.isalnum() or ch in ("-", "_")) else "_"
                for ch in src.stem
            ).strip("_") or "asset"
            dest = assets_dir / f"{safe_stem}.glb"
            counter = 1
            while dest.exists():
                dest = assets_dir / f"{safe_stem}_{counter}.glb"
                counter += 1

            inspection = native_3d.import_3d_asset_to_glb(src, dest)
            glb_bytes = dest.read_bytes()
            in_per_m = 1.0 / 0.0254
            sil_in = [
                (float(x) * in_per_m, float(y) * in_per_m)
                for x, y in inspection.silhouette_2d_m
            ]
            asset = CustomAsset(
                name=src.stem or "Custom 3D Asset",
                glb_rel_path=f"assets/{dest.name}",
                x=0.0,
                y=0.0,
                z=0.0,
                rotation=0.0,
                silhouette_2d=sil_in,
                glb_bytes=glb_bytes,
                level_id=getattr(self.canvas, "active_level_id", "") or "",
                layer_id=getattr(self.canvas, "active_layer_id", "") or "",
            )
            self.canvas.custom_assets.append(asset)
            self.canvas.selected_items = [
                {"type": "custom_asset", "object": asset}
            ]
            self.canvas.save_state()
            self.canvas.emit("content-changed")
            self.canvas.queue_draw()
            if hasattr(self.canvas, "update_hint"):
                self.canvas.update_hint(
                    f"Imported 3D asset '{asset.name}' "
                    f"({inspection.triangle_count} triangles)"
                )
        except (OSError, RuntimeError, ValueError) as exc:
            self._show_message_dialog(
                "Unable to Import 3D Asset", str(exc), Gtk.MessageType.ERROR
            )

    def _stop_blender_watcher(self) -> None:
        """Stop polling any active Blender live-sync session directory."""
        if self._blender_poll_id is not None:
            GLib.source_remove(self._blender_poll_id)
            self._blender_poll_id = None
        self._blender_watcher = None

    def _start_blender_watcher(self, sync_dir: str) -> None:
        """Begin watching ``sync_dir`` for Ctrl+S deltas written by Blender."""
        self._stop_blender_watcher()
        self._blender_watcher = DeltaWatcher(sync_dir)
        self._blender_poll_id = GLib.timeout_add(750, self._poll_blender_sync)

    def _poll_blender_sync(self) -> bool:
        """Poll the active Blender sync session and apply any new save delta automatically."""
        watcher = self._blender_watcher
        if watcher is None:
            self._blender_poll_id = None
            return False
        delta_path = watcher.poll()
        if delta_path is None:
            return True
        try:
            result = apply_live_delta(self.canvas, delta_path)
            if result.applied > 0:
                self._refresh_sidebar_layers()
                self.viewport_3d.mark_dirty()
                self.canvas.queue_draw()
                self.update_dirty_state(True)
            if hasattr(self.canvas, "update_hint"):
                self.canvas.update_hint(result.summary())
        except (OSError, ValueError, RuntimeError) as exc:
            if hasattr(self.canvas, "update_hint"):
                self.canvas.update_hint(f"Blender sync failed: {exc}")
        return True

    def on_open_in_blender(self, action: Gio.SimpleAction, parameter) -> None:
        """Open the project in Blender and watch for Ctrl+S saves to sync back."""
        ok, msg, sync_dir = blender_bridge.open_in_blender_session(
            self.canvas,
            self.window.get_width() if self.window else 1024,
            self.window.get_height() if self.window else 900,
            blender_path=getattr(self.config, "BLENDER_EXECUTABLE", ""),
            project_filepath=self.current_filepath or "",
            asset_source=getattr(self.config, "BLENDER_ASSET_SOURCE", "estisketch"),
        )
        if ok:
            if sync_dir:
                self._start_blender_watcher(sync_dir)
            if hasattr(self.canvas, "update_hint"):
                self.canvas.update_hint(msg)
            return

        dlg = Gtk.MessageDialog(
            transient_for=self.window,
            modal=True,
            message_type=Gtk.MessageType.ERROR,
            buttons=Gtk.ButtonsType.OK,
            text="Unable to Launch Blender",
            secondary_text=msg,
        )
        dlg.connect("response", lambda d, _r: d.destroy())
        present_child_window(dlg, self.window)

    def _on_status_task_pill_clicked(self, _btn: Gtk.Button) -> None:
        cb = self._status_task_pill_cb
        if callable(cb):
            cb()

    def set_status_task_pill(
        self,
        *,
        visible: bool,
        label: str = "",
        tooltip: str = "",
        spinning: bool = False,
        on_click: Optional[Callable[[], None]] = None,
    ) -> None:
        """Update the subtle status-bar progress pill used by background tasks."""
        if not hasattr(self, "status_task_pill"):
            return
        vis = bool(visible)
        spin = bool(spinning) and vis
        self._status_task_pill_cb = on_click if vis else None
        state = (vis, label, tooltip, spin)
        if getattr(self, "_status_task_pill_state", None) == state:
            return
        self._status_task_pill_state = state
        self._status_task_label.set_text(label)
        self.status_task_pill.set_tooltip_text(tooltip)
        if spin:
            self._status_task_spinner.set_visible(True)
            self._status_task_spinner.start()
        else:
            self._status_task_spinner.stop()
            self._status_task_spinner.set_visible(False)
        self.status_task_pill.set_visible(vis)

    def on_render_photo(self, _action: Gio.SimpleAction, _parameter: object) -> None:
        """Open the ray-trace render dialog (or active plugin Render Studio)."""
        self.show_photo_render_dialog()

    def show_photo_render_dialog(self) -> None:
        """Present the active plugin render handler or Free :class:`PhotoRenderDialog`."""
        if not native_3d.is_native_3d_available():
            alert = Gtk.AlertDialog.new("Native 3D Engine Unavailable")
            alert.set_detail(
                "The compiled native 3D renderer is required for preview ray tracing."
            )
            alert.set_buttons(["OK"])
            alert.show(self.window)
            return
        stem = "estisketch"
        if self.current_filepath:
            stem = os.path.splitext(os.path.basename(self.current_filepath))[0]
        elif self._project_display_name:
            stem = self._project_display_name
        default_stem = f"{stem}_render"
        plugin_ctx = getattr(self, "plugin_context", None)
        handler = (
            plugin_ctx.active_render_handler()
            if plugin_ctx is not None and hasattr(plugin_ctx, "active_render_handler")
            else None
        )
        if callable(handler):
            handler(self.window, self.viewport_3d, default_stem=default_stem)
            return
        existing = getattr(self, "_photo_render_dialog", None)
        if existing is not None:
            existing.present()
            return
        dlg = PhotoRenderDialog(
            self.window,
            self.viewport_3d,
            default_stem=default_stem,
        )

        def _clear_render(*_a: object) -> bool:
            if getattr(self, "_photo_render_dialog", None) is dlg:
                self._photo_render_dialog = None
            return False

        dlg.connect("close-request", _clear_render)
        dlg.connect("destroy", lambda *_a: _clear_render())
        self._photo_render_dialog = dlg
        present_child_window(dlg, self.window)

    def apply_external_plan(
        self,
        populate_fn: Callable[[object], None],
        display_name: str,
        *,
        save_as: bool = False,
        hint: str = "",
    ) -> None:
        """Load a plugin-generated or template plan into the editor safely."""

        def _do_load() -> None:
            self._stop_blender_watcher()
            populate_fn(self.canvas)
            self.canvas.save_state()
            self.current_filepath = None
            self._project_display_name = display_name
            self.update_dirty_state(True)
            self._refresh_sidebar_layers()
            self.viewport_3d.reset_for_new_project(None)
            self.canvas.queue_draw()
            if hint and hasattr(self.canvas, "update_hint"):
                self.canvas.update_hint(hint)
            if save_as:
                self.show_save_as_dialog()

        if not self.is_dirty:
            _do_load()
            return

        dlg = Gtk.MessageDialog(
            transient_for=self.window,
            modal=True,
            message_type=Gtk.MessageType.WARNING,
            buttons=Gtk.ButtonsType.NONE,
            text="Unsaved Changes",
            secondary_text="Replace your current unsaved drawing with the new floor plan?",
        )
        dlg.add_buttons(
            "Cancel", Gtk.ResponseType.CANCEL,
            "Replace Drawing", Gtk.ResponseType.ACCEPT,
        )

        def _on_resp(d: Gtk.MessageDialog, response: Gtk.ResponseType) -> None:
            d.destroy()
            if response == Gtk.ResponseType.ACCEPT:
                _do_load()

        dlg.connect("response", _on_resp)
        present_child_window(dlg, self.window)

    def on_layout_checks(self, action: object, parameter: object) -> None:
        """Open or focus the non-modal architectural layout checks window."""
        existing = getattr(self, "_layout_checks_window", None)
        if existing is not None:
            existing.present()
            return
        win = layout_checks_dialog.show_layout_checks_dialog(
            self.window,
            self.canvas,
            on_navigate=self._refresh_sidebar_layers,
        )

        def _clear_lc(*_a: object) -> bool:
            if getattr(self, "_layout_checks_window", None) is win:
                self._layout_checks_window = None
            return False

        win.connect("close-request", _clear_lc)
        win.connect("destroy", lambda *_a: _clear_lc())
        self._layout_checks_window = win

    def on_wall_cleanup(self, action: object, parameter: object) -> None:
        """Open or focus the non-modal Wall Cleanup & Auto-Heal window."""
        if self._wall_cleanup_window is not None:
            self._wall_cleanup_window.present()
            return
        win = wall_cleanup_dialog.show_wall_cleanup_dialog(
            self.window,
            self.canvas,
            on_changed=self._refresh_sidebar_layers,
        )
        win.connect(
            "close-request",
            lambda _w: (setattr(self, "_wall_cleanup_window", None), False)[1],
        )
        self._wall_cleanup_window = win

    def on_settings_clicked(
        self,
        button: Gtk.Button | None,
        *args: object,
        initial_page_id: str | None = None,
    ) -> None:
        """Open or focus the single-instance application settings dialog."""
        existing = getattr(self, "_settings_dialog", None)
        if existing is not None:
            if bool(existing.get_visible()):
                if initial_page_id:
                    sel = getattr(existing, "select_page", None)
                    if callable(sel):
                        sel(initial_page_id)
                existing.present()
                return
            self._settings_dialog = None
        extra_groups = (
            self.plugin_context.settings_groups
            if self.plugin_context is not None
            else ()
        )
        extra_defaults = (
            self.plugin_context.settings_defaults
            if self.plugin_context is not None
            else None
        )
        dialog = settings_ui.create_settings_dialog(
            self.window,
            self.config,
            self.canvas,
            extra_groups=extra_groups,
            extra_defaults=extra_defaults,
            initial_page_id=initial_page_id,
        )

        def _clear_settings(*_a: object) -> bool:
            if getattr(self, "_settings_dialog", None) is dialog:
                self._settings_dialog = None
            return False

        dialog.connect("close-request", _clear_settings)
        dialog.connect("destroy", lambda *_a: _clear_settings())
        dialog.connect("response", self.on_settings_response)
        self._settings_dialog = dialog
        present_child_window(dialog, self.window)

    def on_settings_response(self, dialog: Gtk.Dialog, response: Gtk.ResponseType) -> None:
        """
        Handle the response from the settings dialog.

        Saves updated configuration values when the dialog is accepted and
        closes the dialog in all cases.
        """
        if response == Gtk.ResponseType.OK:
            max_recent = max(1, int(getattr(self.config, "MAX_RECENT_FILES", 6) or 6))
            if len(self.recent_files) > max_recent:
                self.recent_files = self.recent_files[:max_recent]
                self.config.RECENT_FILES = self.recent_files
            config.save_config(self.config.__dict__)
            sm = getattr(self.canvas, "snap_manager", None)
            if sm is not None and hasattr(sm, "sync_from_config"):
                sm.sync_from_config()
            self._sync_units_dropdown()
            self._sync_snap_popover()
            self.apply_theme_from_config()
            self.apply_workspace_ui_from_config()
            viewport_3d = getattr(self, "viewport_3d", None)
            if viewport_3d is not None and hasattr(
                viewport_3d, "sync_render_quality_from_config"
            ):
                viewport_3d.sync_render_quality_from_config()
            self._configure_autosave_timer()
            self.configure_mcp_server()
        if getattr(self, "_settings_dialog", None) is dialog:
            self._settings_dialog = None
        dialog.destroy()

    def on_mcp_server(self, *_args: object) -> None:
        """Open or focus the Local MCP Server dialog."""
        show_mcp_dialog(self.window, self)

    def _run_on_main_thread(
        self,
        fn: Callable[[], dict[str, object]],
    ) -> dict[str, object]:
        """Run ``fn`` synchronously on the GTK main thread for thread-safe MCP calls."""
        if threading.current_thread() is threading.main_thread():
            return fn()

        done = threading.Event()
        result_box: list[dict[str, object]] = []
        err_box: list[BaseException] = []

        def _idle_callback() -> bool:
            try:
                result_box.append(fn())
            except BaseException as exc:  # noqa: BLE001
                err_box.append(exc)
            finally:
                done.set()
            return GLib.SOURCE_REMOVE

        GLib.idle_add(_idle_callback)
        if not done.wait(timeout=30.0):
            raise TimeoutError("Timed out waiting for GTK main thread to execute MCP call.")
        if err_box:
            raise err_box[0]
        return result_box[0]

    def stop_mcp_server(self) -> None:
        """Stop the local HTTP MCP server if currently running."""
        if self._mcp_http_server is not None:
            self._mcp_http_server.stop()
            self._mcp_http_server = None

    def configure_mcp_server(self) -> None:
        """Start or stop the opt-in local HTTP MCP server from settings."""
        self.stop_mcp_server()
        if not bool(getattr(self.config, "MCP_ENABLED", False)) or self._is_demo_active():
            return

        port = int(getattr(self.config, "MCP_PORT", 8765) or 8765)
        read_only = bool(getattr(self.config, "MCP_READ_ONLY", False))
        auth_token = str(getattr(self.config, "MCP_AUTH_TOKEN", "") or "").strip()
        if not auth_token:
            from .mcp.transports import generate_auth_token

            auth_token = generate_auth_token()
            self.config.MCP_AUTH_TOKEN = auth_token
            config.save_config(self.config.__dict__)
        session = McpSession(
            canvas=self.canvas,
            app=self,
            on_mutated=self._refresh_sidebar_layers,
        )
        providers = (
            self.plugin_context.sorted_mcp_providers()
            if self.plugin_context is not None
            else ()
        )
        server = build_mcp_server(
            session,
            read_only=read_only,
            executor=self._run_on_main_thread,
            mcp_providers=providers,
        )
        http_srv = LocalMcpHttpServer(
            server,
            host="127.0.0.1",
            port=port,
            auth_token=auth_token,
        )
        try:
            http_srv.start()
        except OSError as exc:
            warnings.warn(
                f"Failed to start local MCP HTTP server on 127.0.0.1:{port}: {exc}",
                UserWarning,
                stacklevel=2,
            )
            return
        self._mcp_session = session
        self._mcp_http_server = http_srv

    def on_addon_manager_clicked(self, *_args: object) -> None:
        """Open or focus the non-modal Add-on Manager dialog."""
        if self._addon_manager_dialog is not None:
            self._addon_manager_dialog.present()
            return

        dlg = AddonManagerDialog(
            parent=self.window,
            plugin_manager=self.plugin_manager,
            config_ns=self.config,
            on_plugins_changed=self.reload_plugins,
            on_packs_changed=self._on_asset_packs_changed,
            on_open_website=self.on_open_website,
        )

        def _clear_addon_ref(*_a: object) -> bool:
            if self._addon_manager_dialog is dlg:
                self._addon_manager_dialog = None
            return False

        dlg.connect("close-request", _clear_addon_ref)
        dlg.connect("destroy", lambda *_a: _clear_addon_ref())
        self._addon_manager_dialog = dlg
        present_child_window(dlg, self.window)

    def on_open_website(self, *_args: object) -> None:
        """Open the EstiSketch website in the user's default browser."""
        open_external_url(WEBSITE_URL, getattr(self, "window", None))

    def on_about_clicked(self, *_args: object) -> None:
        """Open or focus the About EstiSketch dialog displaying version info."""
        existing = getattr(self, "_about_dialog", None)
        if existing is not None:
            existing.present()
            return
        dlg = about_dialog.create_about_dialog(self.window)

        def _clear_about(*_a: object) -> bool:
            if getattr(self, "_about_dialog", None) is dlg:
                self._about_dialog = None
            return False

        dlg.connect("close-request", _clear_about)
        dlg.connect("destroy", lambda *_a: _clear_about())
        self._about_dialog = dlg
        present_child_window(dlg, self.window)

    def on_check_updates(self, *_args: object) -> None:
        """Handle Help -> Check for Updates... menu action."""
        self._start_update_check(manual=True)

    def _schedule_startup_update_check(self) -> None:
        """Schedule a non-blocking update check shortly after window launch."""
        if os.environ.get("PYTEST_CURRENT_TEST"):
            return
        if not bool(getattr(self.config, "CHECK_FOR_UPDATES", True)):
            return
        GLib.timeout_add(
            1500,
            lambda: (self._start_update_check(manual=False), False)[1],
        )

    def _start_update_check(self, manual: bool = False) -> None:
        """Check GitHub Releases in a daemon thread and notify on the GTK main loop."""
        if self._update_check_inflight:
            return
        self._update_check_inflight = True

        def _worker() -> None:
            result = check_for_update(__version__)
            GLib.idle_add(self._on_update_check_complete, result, manual)

        thread = threading.Thread(
            target=_worker,
            name="estisketch-update-check",
            daemon=True,
        )
        thread.start()

    def _on_update_check_complete(
        self,
        result: UpdateCheckResult,
        manual: bool,
    ) -> bool:
        """Handle update check results on the GTK main thread."""
        self._update_check_inflight = False
        parent = getattr(self, "window", None)
        if manual:
            if result.update_available and result.latest is not None:
                self._present_update_notification(result)
            else:
                self._update_dialog = show_update_status_dialog(parent, result)
            return False

        skipped = str(getattr(self.config, "SKIPPED_UPDATE_VERSION", "") or "")
        if should_notify_update(result, skipped_version=skipped):
            self._present_update_notification(result)
        return False

    def _present_update_notification(self, result: UpdateCheckResult) -> None:
        """Show or focus the update notification dialog for a newer release."""
        if result.latest is None:
            return
        if self._update_dialog is not None:
            self._update_dialog.close()
            self._update_dialog = None
        parent = getattr(self, "window", None)
        dlg = UpdateNotificationDialog(
            parent,
            result.current_version,
            result.latest,
            on_skip_version=self._skip_update_version,
        )

        def _clear_update_ref(*_args: object) -> bool:
            if self._update_dialog is dlg:
                self._update_dialog = None
            return False

        dlg.connect("close-request", _clear_update_ref)
        dlg.connect("destroy", lambda *_a: _clear_update_ref())
        self._update_dialog = dlg
        present_child_window(dlg, self.window)

    def _skip_update_version(self, version_str: str) -> None:
        """Persist a skipped release version so automatic checks do not re-prompt."""
        self.config.SKIPPED_UPDATE_VERSION = version_str
        try:
            saved = config.load_config()
            saved["SKIPPED_UPDATE_VERSION"] = version_str
            config.save_config(saved)
        except OSError as exc:
            warnings.warn(f"Failed saving skipped update version: {exc}", UserWarning)

    def _get_active_branding(self) -> BrandingSpec | None:
        """Return the highest-priority plugin branding spec, if any."""
        if getattr(self, "plugin_context", None) is None:
            return None
        return self.plugin_context.active_branding()

    def on_welcome_panel_clicked(self, *_args: object) -> None:
        """Handle Help -> Welcome Panel action."""
        self.show_welcome_panel()

    def on_guided_tour_clicked(self, *_args: object) -> None:
        """Handle Help -> Guided Tour and Command Palette launch."""
        self.start_guided_tour()

    def _set_show_guided_tour_on_startup(self, enabled: bool) -> None:
        """Persist the Guided Tour startup visibility preference."""
        self.config.SHOW_GUIDED_TOUR_ON_STARTUP = bool(enabled)
        try:
            config.save_config(self.config.__dict__)
        except OSError as exc:
            warnings.warn(f"Unable to save Guided Tour setting: {exc}", UserWarning)

    def _resolve_guided_tour_target(self, target_key: str) -> Optional[Gtk.Widget]:
        """Resolve a symbolic Guided Tour target key to its live GTK4 widget."""
        if target_key == "canvas":
            return getattr(self, "canvas", None)
        if target_key == "draw_walls":
            return getattr(self, "tool_buttons", {}).get("draw_walls")
        if target_key == "draw_rooms":
            return getattr(self, "tool_buttons", {}).get("draw_rooms")
        if target_key == "add_doors":
            return getattr(self, "tool_buttons", {}).get("add_doors")
        if target_key == "flyout_interior":
            groups = getattr(self, "toolset_info", {}).get("flyout_groups", {})
            interior = groups.get("interior", {}) if isinstance(groups, dict) else {}
            container = interior.get("container") if isinstance(interior, dict) else None
            if container is not None:
                return container
            return getattr(self, "tool_buttons", {}).get("add_fixture")
        if target_key == "properties_dock":
            return getattr(self, "properties_dock", None)
        if target_key == "view_mode_3d":
            return getattr(self, "_view_mode_buttons", {}).get("3d")
        if target_key == "save_and_help":
            return getattr(self, "tool_buttons", {}).get("save")
        return None

    def _ensure_guided_tour_target_visible(self, target_key: str) -> None:
        """Expand collapsed docks before anchoring a Guided Tour step to them."""
        if target_key != "properties_dock":
            return
        dock = getattr(self, "properties_dock", None)
        if dock is None:
            return
        paned = getattr(dock, "content_paned", None)
        toggle = getattr(dock, "toggle_button", None)
        toggle_fn = getattr(dock, "_on_toggle_sidebar", None)
        if paned is not None and not paned.get_visible() and callable(toggle_fn):
            toggle_fn(toggle)

    def _handle_guided_tour_helper_action(self, action_id: str) -> None:
        """Run optional 'Activate ...' helper buttons inside Guided Tour cards."""
        if action_id.startswith("tool:"):
            tool_key = action_id.split(":", 1)[1]
            if getattr(self, "view_mode", "2d") == "3d":
                btn_2d = getattr(self, "_view_mode_buttons", {}).get("2d")
                if btn_2d is not None:
                    btn_2d.set_active(True)
                else:
                    self.set_view_mode("2d")
            tool_btn = getattr(self, "tool_buttons", {}).get(tool_key)
            if tool_btn is not None and hasattr(tool_btn, "set_active"):
                tool_btn.set_active(True)
        elif action_id == "view:3d":
            btn_3d = getattr(self, "_view_mode_buttons", {}).get("3d")
            if btn_3d is not None:
                btn_3d.set_active(True)
            else:
                self.set_view_mode("3d")

    def _open_guided_tour_sample_house(self) -> None:
        """Open a starter sample house from the final step of the Guided Tour."""
        preferred_id = "demo_houses/2 Bed 1.5 Bath 1200 sq ft"
        if find_sample_by_id(preferred_id) is not None:
            self.open_sample_project(preferred_id)
            return
        samples = discover_sample_projects()
        if samples:
            self.open_sample_project(samples[0].sample_id)
            return
        self.on_browse_examples()

    def start_guided_tour(self) -> Optional[GuidedTourOverlay]:
        """Start (or restart) the interactive beginner Guided Tour from Step 1."""
        overlay = getattr(self, "window_overlay", None)
        if overlay is None:
            return None

        if self._welcome_panel is not None and self._welcome_panel.get_visible():
            self._welcome_panel.dismiss_reason = "guided_tour"
            self._welcome_dismiss_outcome = "guided_tour"
            self._welcome_panel.close()

        if self._guided_tour is None:
            def _on_complete() -> None:
                self._set_show_guided_tour_on_startup(False)
                lbl = getattr(self, "status_label", None)
                if lbl is not None:
                    lbl.set_text(
                        "Guided Tour complete! Restart anytime from Help -> Guided Tour"
                    )

            def _on_skip() -> None:
                self._set_show_guided_tour_on_startup(False)
                lbl = getattr(self, "status_label", None)
                if lbl is not None:
                    lbl.set_text(
                        "Tour skipped \u2014 restart anytime from Help -> Guided Tour"
                    )

            self._guided_tour = GuidedTourOverlay(
                overlay,
                canvas=getattr(self, "canvas", None),
                resolve_target=self._resolve_guided_tour_target,
                ensure_target_visible=self._ensure_guided_tour_target_visible,
                get_view_mode=lambda: getattr(self, "view_mode", "2d"),
                on_helper_action=self._handle_guided_tour_helper_action,
                on_complete=_on_complete,
                on_skip=_on_skip,
                on_open_sample=self._open_guided_tour_sample_house,
                on_video_tutorials=self.on_video_tutorials_clicked,
            )

        self._guided_tour.start()
        return self._guided_tour

    def show_welcome_panel(self, *, from_startup: bool = False) -> Optional[WelcomePanel]:
        """Show or focus the startup Welcome Panel styled with active branding."""
        if self._welcome_panel is not None:
            self._welcome_panel.present()
            return self._welcome_panel

        outcome_holder = ["closed"]
        self._welcome_dismiss_outcome = "closed"

        def _wrap_outcome(outcome: str, fn: Callable[[], None]) -> Callable[[], None]:
            def _run() -> None:
                outcome_holder[0] = outcome
                self._welcome_dismiss_outcome = outcome
                fn()

            return _run

        def _wrap_recent(path: str) -> None:
            outcome_holder[0] = "open_recent"
            self._welcome_dismiss_outcome = "open_recent"
            self.open_recent_project_path(path)

        def _wrap_template(item: WelcomeTemplateItem) -> None:
            outcome_holder[0] = "sample"
            self._welcome_dismiss_outcome = "sample"
            self._on_welcome_template_selected(item)

        plugin_templates = (
            self.plugin_context.welcome_templates
            if getattr(self, "plugin_context", None) is not None
            else ()
        )
        panel = WelcomePanel(
            parent=self.window,
            branding=self._get_active_branding(),
            recent_files=self.recent_files,
            plugin_templates=plugin_templates,
            show_on_startup=bool(getattr(self.config, "SHOW_WELCOME_PANEL", True)),
            on_new_plan=_wrap_outcome("new_plan", lambda: self.on_new(None, None)),
            on_open_plan=_wrap_outcome("open_file", self.show_open_dialog),
            on_open_recent=_wrap_recent,
            on_import_blueprint=_wrap_outcome(
                "import_blueprint", lambda: self.on_import_blueprint(None, None)
            ),
            on_import_sh3d=_wrap_outcome(
                "import_sh3d", lambda: self.on_import_sh3d(None, None)
            ),
            on_select_template=_wrap_template,
            on_browse_examples=_wrap_outcome("open_file", self.on_browse_examples),
            on_guided_tour=_wrap_outcome("guided_tour", self.on_guided_tour_clicked),
            on_video_tutorials=_wrap_outcome("video_tutorials", self.on_video_tutorials_clicked),
            on_help_center=_wrap_outcome("help_center", lambda: self.on_help_clicked(None)),
            on_about=_wrap_outcome("about", self.on_about_clicked),
            on_visit_website=_wrap_outcome("website", self.on_open_website),
            on_toggle_show_on_startup=self._set_show_welcome_on_startup,
        )

        auto_tour_triggered = [False]

        def _clear_welcome_ref(*_args: object) -> bool:
            if self._welcome_panel is panel:
                self._welcome_panel = None
            if from_startup and not auto_tour_triggered[0]:
                auto_tour_triggered[0] = True
                reason = getattr(panel, "dismiss_reason", outcome_holder[0])
                self._welcome_dismiss_outcome = str(reason)
                if should_auto_start_tour(
                    bool(getattr(self.config, "SHOW_GUIDED_TOUR_ON_STARTUP", True)),
                    str(reason),
                ):
                    GLib.idle_add(lambda: (self.start_guided_tour(), False)[1])
            return False

        panel.connect("close-request", _clear_welcome_ref)
        panel.connect("destroy", lambda *_a: _clear_welcome_ref())
        self._welcome_panel = panel
        present_child_window(panel, self.window)
        return panel

    def _set_show_welcome_on_startup(self, enabled: bool) -> None:
        """Persist the Welcome Panel startup visibility preference."""
        self.config.SHOW_WELCOME_PANEL = bool(enabled)
        try:
            config.save_config(self.config.__dict__)
        except OSError as exc:
            warnings.warn(f"Unable to save Welcome Panel setting: {exc}", UserWarning)

    def _on_welcome_template_selected(self, item: WelcomeTemplateItem) -> None:
        """Launch a plugin starter template or bundled sample project from Welcome Panel."""
        if callable(item.callback):
            item.callback()
        elif item.sample_id:
            self.open_sample_project(item.sample_id)

    def open_recent_project_path(self, path: str) -> None:
        """Open a recent project path from the Welcome Panel, confirming unsaved edits."""
        if not path or not os.path.isfile(path):
            self._show_message_dialog(
                "Project File Not Found",
                f"Could not find '{path}'.",
                Gtk.MessageType.ERROR,
            )
            return

        if not self.is_dirty:
            self.add_to_recent(path)
            self._load_project_from_path(path)
            return

        dlg = Gtk.MessageDialog(
            transient_for=self.window,
            modal=True,
            message_type=Gtk.MessageType.WARNING,
            buttons=Gtk.ButtonsType.NONE,
            text="Unsaved Changes",
            secondary_text=(
                f"Discard your current unsaved changes and open '{os.path.basename(path)}'?"
            ),
        )
        dlg.add_buttons(
            "Cancel",
            Gtk.ResponseType.CANCEL,
            "Discard & Open",
            Gtk.ResponseType.ACCEPT,
        )

        def _on_resp(d: Gtk.MessageDialog, response: Gtk.ResponseType) -> None:
            d.destroy()
            if response == Gtk.ResponseType.ACCEPT:
                self.add_to_recent(path)
                self._load_project_from_path(path)

        dlg.connect("response", _on_resp)
        present_child_window(dlg, self.window)

    def on_video_tutorials_clicked(self, *_args: object) -> None:
        """Open online video tutorials or fall back to in-app Starter Tutorials."""
        url = str(
            getattr(self.config, "VIDEO_TUTORIALS_URL", "") or VIDEO_TUTORIALS_URL
        ).strip()
        if url and open_external_url(url, getattr(self, "window", None)):
            return
        self.on_help_clicked(None, initial_page="tutorials")

    def on_help_clicked(
        self,
        button: Gtk.Button | None,
        *args,
        initial_page: str | None = None,
    ) -> None:
        """Open or focus the searchable, contextual EstiSketch Help Center window."""
        if self._help_window is not None:
            if initial_page:
                sel = getattr(self._help_window, "select_page", None)
                if callable(sel):
                    sel(initial_page)
            self._help_window.present()
            return
        active_tool = getattr(self.canvas, "tool_mode", None)
        win = help_dialog.create_help_dialog(
            self.window,
            active_tool=active_tool,
            initial_page=initial_page,
            on_open_sample=self.open_sample_project,
            on_report_bug=self.on_report_bug,
            on_about=self.on_about_clicked,
            on_welcome_panel=self.show_welcome_panel,
        )

        def _clear_help(*_a: object) -> bool:
            if self._help_window is win:
                self._help_window = None
            return False

        win.connect("close-request", _clear_help)
        win.connect("destroy", lambda *_a: _clear_help())
        self._help_window = win
        present_child_window(win, self.window)

    def on_report_bug(self, *_args: object) -> None:
        """Open or focus the In-App Bug Reporter dialog with current-view capture."""
        existing = getattr(self, "_bug_report_dialog", None)
        if existing is not None:
            existing.present()
            return
        win_w = self.window.get_width() or getattr(self.config, "WINDOW_WIDTH", 1024)
        win_h = self.window.get_height() or getattr(self.config, "WINDOW_HEIGHT", 900)
        dlg = bug_report_dialog.create_bug_report_dialog(
            self.window,
            canvas=self.canvas,
            view_mode=self.view_mode,
            viewport_3d=self.viewport_3d,
            config=self.config,
            current_filepath=str(self.current_filepath or ""),
            window_size=(int(win_w), int(win_h)),
        )

        def _clear_bug(*_a: object) -> bool:
            if getattr(self, "_bug_report_dialog", None) is dlg:
                self._bug_report_dialog = None
            return False

        dlg.connect("close-request", _clear_bug)
        dlg.connect("destroy", lambda *_a: _clear_bug())
        self._bug_report_dialog = dlg
        present_child_window(dlg, self.window)

    def open_bug_report_for_crash(self, report: CrashReport) -> None:
        """Open the Bug Reporter dialog pre-filled with details from ``report``."""
        if not self.window:
            return
        win_w = self.window.get_width() or getattr(self.config, "WINDOW_WIDTH", 1024)
        win_h = self.window.get_height() or getattr(self.config, "WINDOW_HEIGHT", 900)
        default_desc = (
            "EstiSketch closed unexpectedly during my previous session.\n\nWhat I was doing:"
            if report.is_previous_session
            else "EstiSketch hit an unexpected error.\n\nWhat I was doing:"
        )
        dlg = bug_report_dialog.create_bug_report_dialog(
            self.window,
            canvas=self.canvas,
            view_mode=self.view_mode,
            viewport_3d=self.viewport_3d,
            config=self.config,
            current_filepath=str(self.current_filepath or ""),
            window_size=(int(win_w), int(win_h)),
            window_title="Report a Crash",
            initial_title=report.title,
            initial_description=default_desc,
            initial_crash_log=report.traceback_text,
        )
        present_child_window(dlg, self.window)

    def show_crash_dialog(self, report: CrashReport) -> None:
        """Schedule a modal crash prompt dialog on the GTK main thread."""
        is_demo_fn = getattr(self, "_is_demo_active", None)
        if callable(is_demo_fn) and is_demo_fn():
            return

        def _present() -> bool:
            if self._crash_dialog_open or not self.window:
                return False
            self._crash_dialog_open = True
            dlg = crash_dialog.create_crash_dialog(
                self.window,
                report,
                on_report=self.open_bug_report_for_crash,
                on_quit=None if report.is_previous_session else self.quit,
            )

            def _clear_flag(*_args: object) -> bool:
                self._crash_dialog_open = False
                return False

            dlg.connect("close-request", _clear_flag)
            present_child_window(dlg, self.window)
            return False

        GLib.idle_add(_present)

    def on_browse_examples(self, *_args: object) -> None:
        """Open or focus the searchable Example Projects Gallery dialog."""
        if self._sample_projects_dialog is not None:
            self._sample_projects_dialog.present()
            return
        dlg = SampleProjectsDialog(
            self.window,
            on_open_sample=self.open_sample_project,
        )

        def _clear_ref(*_args: object) -> bool:
            if self._sample_projects_dialog is dlg:
                self._sample_projects_dialog = None
            return False

        dlg.connect("close-request", _clear_ref)
        dlg.connect("destroy", lambda *_a: _clear_ref())
        self._sample_projects_dialog = dlg
        present_child_window(dlg, self.window)

    def on_open_sample_project(
        self, action: Gio.SimpleAction, parameter: GLib.Variant | None
    ) -> None:
        """Handle ``File > Sample Projects`` selection."""
        if parameter is None:
            return
        self.open_sample_project(parameter.get_string())

    def open_sample_project(self, sample_id: str) -> None:
        """Load a bundled sample project as a clean unsaved copy (confirming if dirty)."""
        sample = find_sample_by_id(sample_id)
        if sample is None:
            self._show_message_dialog(
                "Sample Project Not Found",
                f"Could not locate bundled sample '{sample_id}'.",
                Gtk.MessageType.ERROR,
            )
            return

        if not self.is_dirty:
            self._load_sample_project(sample)
            return

        dlg = Gtk.MessageDialog(
            transient_for=self.window,
            modal=True,
            message_type=Gtk.MessageType.WARNING,
            buttons=Gtk.ButtonsType.NONE,
            text="Unsaved Changes",
            secondary_text=(
                f"Discard your current unsaved changes and open sample '{sample.title}'?"
            ),
        )
        dlg.add_buttons(
            "Cancel",
            Gtk.ResponseType.CANCEL,
            "Discard & Open Sample",
            Gtk.ResponseType.ACCEPT,
        )

        def _on_resp(d: Gtk.MessageDialog, response: Gtk.ResponseType) -> None:
            d.destroy()
            if response == Gtk.ResponseType.ACCEPT:
                self._load_sample_project(sample)

        dlg.connect("response", _on_resp)
        present_child_window(dlg, self.window)

    def _record_current_project_viewport(self, filepath: str | None = None) -> None:
        """Persist the active 2D canvas zoom/pan offset for ``filepath`` (or current file)."""
        is_demo_fn = getattr(self, "_is_demo_active", None)
        if callable(is_demo_fn) and is_demo_fn():
            return
        target = filepath if filepath is not None else getattr(self, "current_filepath", None)
        if not target:
            return
        canvas = getattr(self, "canvas", None)
        vp = read_canvas_viewport(canvas) if canvas is not None else None
        if vp is None:
            return
        try:
            save_project_viewport(target, vp)
        except OSError as exc:
            warnings.warn(
                f"Failed to save viewport state for '{target}': {exc}",
                UserWarning,
            )

    def _load_sample_project(self, sample: SampleProject) -> None:
        """Load ``sample`` onto the canvas without linking ``current_filepath``."""
        try:
            self._record_current_project_viewport()
            self._stop_blender_watcher()
            self.autosave_manager.clear_session_autosave()
            open_project(self.canvas, str(sample.path))
            self.current_filepath = None
            self._project_display_name = sample.title
            if hasattr(self.canvas, "undo_stack"):
                self.canvas.undo_stack.clear()
            if hasattr(self.canvas, "redo_stack"):
                self.canvas.redo_stack.clear()
            self.canvas.save_state()
            self._refresh_sidebar_layers()
            self.viewport_3d.reset_for_new_project(
                getattr(self.canvas, "views_3d", {})
            )
            self.canvas.queue_draw()
            self.update_dirty_state(False)
            if hasattr(self.canvas, "update_hint"):
                self.canvas.update_hint(
                    f"Loaded sample: {sample.title} (use Save to save your own copy)"
                )
        except (OSError, ValueError, RuntimeError) as exc:
            self._show_message_dialog(
                "Unable to Open Sample Project",
                str(exc),
                Gtk.MessageType.ERROR,
            )

    def on_import_sh3d(self, action: Gio.SimpleAction, parameter) -> None:
        """Open a file chooser to import a Sweet Home 3D (.sh3d) file."""
        sh3d_filter = Gtk.FileFilter()
        sh3d_filter.set_name("Sweet Home 3D Files (*.sh3d)")
        sh3d_filter.add_pattern("*.sh3d")
        open_file_dialog(
            self.window,
            "Import SH3D File",
            [sh3d_filter],
            self._import_sh3d_from_path,
            default_filter=sh3d_filter,
        )

    def _import_sh3d_from_path(self, sh3d_file: str) -> None:
        """Import the selected Sweet Home 3D file into the live canvas."""
        if not sh3d_file:
            return
        try:
            imported = import_sh3d(sh3d_file, self.canvas)
            self._stop_blender_watcher()
            self.autosave_manager.clear_session_autosave()
            apply_sh3d_import_to_canvas(imported, self.canvas)
            self.current_filepath = None
            self._project_display_name = Path(sh3d_file).stem or None
            if hasattr(self.canvas, "undo_stack"):
                self.canvas.undo_stack.clear()
            if hasattr(self.canvas, "redo_stack"):
                self.canvas.redo_stack.clear()
            self.canvas.save_state()
            self._refresh_sidebar_layers()
            self.viewport_3d.reset_for_new_project(None)
            self.canvas.queue_draw()
            self.update_dirty_state(True)
            if hasattr(self.canvas, "update_hint"):
                wall_count = sum(
                    len(ws) for ws in getattr(self.canvas, "wall_sets", [])
                )
                self.canvas.update_hint(
                    f"Imported SH3D: {wall_count} walls, "
                    f"{len(self.canvas.rooms)} rooms, "
                    f"{len(self.canvas.fixtures)} fixtures"
                )
        except (
            OSError,
            ValueError,
            RuntimeError,
            zipfile.BadZipFile,
            ET.ParseError,
        ) as exc:
            self._show_message_dialog(
                "Unable to Import .sh3d",
                str(exc),
                Gtk.MessageType.ERROR,
            )

    def on_export_sh3d(self, action: Gio.SimpleAction, parameter: object) -> None:
        """Handle ``File > Export Sweet Home 3D (.sh3d)...``."""
        self.show_export_sh3d_dialog()

    def show_export_sh3d_dialog(self) -> None:
        """Prompt user for a destination path and export as ``.sh3d``."""
        dlg = Gtk.FileDialog.new()
        dlg.set_title("Export Sweet Home 3D (.sh3d)")
        dlg.set_modal(True)
        if self.current_filepath:
            stem = os.path.splitext(os.path.basename(self.current_filepath))[0]
            dlg.set_initial_name(f"{stem}.sh3d")
        else:
            dlg.set_initial_name("project.sh3d")

        sh3d_filter = Gtk.FileFilter()
        sh3d_filter.set_name("Sweet Home 3D Archive (*.sh3d)")
        sh3d_filter.add_pattern("*.sh3d")
        store = Gio.ListStore.new(Gtk.FileFilter)
        store.append(sh3d_filter)
        dlg.set_filters(store)
        dlg.set_default_filter(sh3d_filter)
        retain_file_dialog(dlg)
        dlg.save(self.window, None, self._on_export_sh3d_done, None)

    def _on_export_sh3d_done(
        self, obj: Gtk.FileDialog, result: Gio.AsyncResult, _user_data: object
    ) -> None:
        try:
            file = obj.save_finish(result)
        except Exception:
            return
        finally:
            release_file_dialog(obj)
        if not file:
            return
        path = file.get_path()
        if not path:
            return
        if not path.lower().endswith(".sh3d"):
            path += ".sh3d"
        try:
            nbytes = export_sh3d(self.canvas, path)
            if hasattr(self.canvas, "update_hint"):
                self.canvas.update_hint(f"Exported Sweet Home 3D ({nbytes} bytes): {path}")
        except (OSError, RuntimeError, ValueError) as exc:
            self._show_message_dialog(
                "Unable to Export .sh3d",
                str(exc),
                Gtk.MessageType.ERROR,
            )

    def on_import_blueprint(self, action: Gio.SimpleAction, parameter) -> None:
        """Choose an image to use as a blueprint underlay, then calibrate it."""
        image_filter = Gtk.FileFilter()
        image_filter.set_name("Images (PNG, JPG, BMP, GIF, TIFF)")
        for mime in ("image/png", "image/jpeg", "image/bmp", "image/gif", "image/tiff"):
            image_filter.add_mime_type(mime)
        open_file_dialog(
            self.window,
            "Import Blueprint Image",
            [image_filter],
            self._import_blueprint_from_path,
            default_filter=image_filter,
        )

    def _import_blueprint_from_path(self, path: str) -> None:
        """Import the chosen image and start the two-click calibration."""
        if not path:
            return
        try:
            self.canvas.import_blueprint(path)
        except Exception as e:
            print(f"Error importing blueprint: {e}")
            self.canvas.update_hint(f"Could not import blueprint: {e}")

    def on_new(self, action: Gio.SimpleAction, parameter) -> None:
        """
        Start a new project.

        If there are unsaved changes, prompts the user to save, discard, or cancel.
        Otherwise, immediately clears the canvas and resets project state.
        """
        if self.is_dirty:
            # Prompt user to save changes
            dlg = Gtk.MessageDialog(
                transient_for=self.window,
                modal=True,
                message_type=Gtk.MessageType.QUESTION,
                buttons=Gtk.ButtonsType.NONE,
                text="You have unsaved changes. Do you want to save before starting a new drawing?"
            )
            dlg.add_buttons(
                "Cancel", Gtk.ResponseType.CANCEL,
                "Save & New", Gtk.ResponseType.YES,
                "Discard", Gtk.ResponseType.NO
            )
            dlg.connect("response", self.on_new_response)
            present_child_window(dlg, self.window)
        else:
            # If not dirty, clear the canvas immediately
            self.clear_canvas_and_reset()

    def on_new_response(self, dialog: Gtk.MessageDialog, response: Gtk.ResponseType) -> None:
        """
        Handle the save/discard/cancel choice for starting a new project.

        - YES: Save the current project, then reset.
        - NO:  Discard changes and reset.
        - CANCEL: Do nothing.
        """
        dialog.destroy()
        if response == Gtk.ResponseType.YES:
            # User chose to save before starting anew
            self.show_save_dialog(callback=self.clear_canvas_and_reset)
        elif response == Gtk.ResponseType.NO:
            # User chose to discard changes
            self.clear_canvas_and_reset()

    def clear_canvas_and_reset(self) -> None:
        """
        Clear the canvas and reset the project state.

        Removes all drawing content, resets the current file path, marks the
        project as clean, and redraws the canvas.
        """
        self._record_current_project_viewport()
        self._stop_blender_watcher()
        self.autosave_manager.clear_session_autosave()
        reset_canvas_content(self.canvas)
        # Seed the fresh undo history with the empty state
        self.canvas.save_state()
        # Reset the current file path
        self.current_filepath = None
        self._project_display_name = None
        # Reset the dirty state
        self.update_dirty_state(False)
        self._refresh_sidebar_layers()
        self.viewport_3d.reset_for_new_project(None)
        # Redraw the canvas
        self.canvas.queue_draw()

    def add_to_recent(self, path: str) -> None:
        """
        Add a file path to the recent files list.

        Moves the path to the front of the list if it already exists and
        trims the list to the maximum allowed number of entries.
        """
        max_recent = max(1, int(getattr(self.config, "MAX_RECENT_FILES", 6) or 6))
        if path in self.recent_files:
            self.recent_files.remove(path)
        self.recent_files.insert(0, path)
        if len(self.recent_files) > max_recent:
            del self.recent_files[max_recent:]

    def _default_project_extension(self) -> str:
        """Return ``'.xml'`` or ``'.esk'`` according to ``DEFAULT_FILE_FORMAT``."""
        fmt = str(getattr(self.config, "DEFAULT_FILE_FORMAT", "esk") or "esk").lower()
        return ".xml" if fmt == "xml" else ".esk"

    def _build_project_filters(
        self, *, opening: bool = False
    ) -> tuple[list[Gtk.FileFilter], Gtk.FileFilter]:
        """Build ordered GTK FileFilters and default filter for `.esk` / `.xml` projects."""
        esk_filter = Gtk.FileFilter()
        esk_filter.set_name("EstiSketch Project Bundle (*.esk)")
        esk_filter.add_pattern("*.esk")

        xml_filter = Gtk.FileFilter()
        xml_filter.set_name("Legacy XML Project (*.xml)")
        xml_filter.add_pattern("*.xml")

        if opening:
            both_filter = Gtk.FileFilter()
            both_filter.set_name("EstiSketch Projects (*.esk, *.xml)")
            both_filter.add_pattern("*.esk")
            both_filter.add_pattern("*.xml")
            return [both_filter, esk_filter, xml_filter], both_filter

        if self._default_project_extension() == ".xml":
            return [xml_filter, esk_filter], xml_filter
        return [esk_filter, xml_filter], esk_filter

    def _configure_project_filters(
        self, dlg: Gtk.FileDialog, *, opening: bool = False
    ) -> Gtk.FileFilter:
        """Attach `.esk` and `.xml` filters to a project FileDialog."""
        filters, default_flt = self._build_project_filters(opening=opening)
        filter_store = Gio.ListStore.new(Gtk.FileFilter)
        for flt in filters:
            filter_store.append(flt)
        dlg.set_filters(filter_store)
        dlg.set_default_filter(default_flt)
        return default_flt

    def _save_project_to_path(self, path: str) -> None:
        """Create a rolling backup if overwriting, sync 3D state, and save project."""
        if getattr(self.config, "ENABLE_ROLLING_BACKUPS", True) and os.path.isfile(path):
            max_backups = max(1, int(getattr(self.config, "MAX_BACKUP_COUNT", 5) or 5))
            try:
                self.autosave_manager.create_rolling_backup(path, max_backups=max_backups)
            except OSError as exc:
                warnings.warn(f"Rolling backup failed for '{path}': {exc}", UserWarning)

        self.canvas.views_3d = self.viewport_3d.get_view_state()
        save_project(
            self.canvas,
            self.window.get_width(),
            self.window.get_height(),
            path,
        )
        self._record_current_project_viewport(path)
        self.autosave_manager.clear_session_autosave()

    def _load_project_from_path(self, path: str) -> None:
        """Load `.esk` or `.xml` project and synchronize 2D/3D UI state."""
        self._record_current_project_viewport()
        self._stop_blender_watcher()
        self.autosave_manager.clear_session_autosave()
        self.current_filepath = path
        self._project_display_name = None
        open_project(self.canvas, path)
        xml_vp = getattr(self.canvas, "_loaded_xml_viewport", None)
        resolved_vp = resolve_project_viewport_on_open(path, xml_viewport=xml_vp)
        if resolved_vp is not None:
            apply_canvas_viewport(self.canvas, resolved_vp)
        self._refresh_sidebar_layers()
        self.viewport_3d.reset_for_new_project(
            getattr(self.canvas, "views_3d", {})
        )
        self.canvas.queue_draw()
        self.update_dirty_state(False)

    def _save_current_filepath(self) -> str:
        """Save the active project, auto-converting legacy ``.xml`` paths to ``.esk``."""
        assert self.current_filepath
        target_path, converted = esk_archive.resolve_auto_upgrade_save_path(
            self.current_filepath,
            default_format=getattr(self.config, "DEFAULT_FILE_FORMAT", "esk"),
        )
        self._save_project_to_path(target_path)
        if converted:
            self.current_filepath = target_path
            self._project_display_name = None
            self.add_to_recent(target_path)
            if hasattr(self.canvas, "update_hint"):
                self.canvas.update_hint(
                    f"Converted legacy XML project and saved as {os.path.basename(target_path)}"
                )
        self.update_dirty_state(False)
        return target_path

    def show_save_dialog(self, callback: Optional[Callable[[], None]] = None) -> None:
        """
        Save the current project or prompt for a save location.

        If a file path already exists, saves immediately (auto-converting
        legacy ``.xml`` projects to ``.esk``). Otherwise, presents a file save
        dialog for project (`.esk` or `.xml`) files. An optional callback is
        invoked after a successful save.
        """
        if self.current_filepath:
            self._save_current_filepath()
            if callback:
                callback()
            return
        dlg = Gtk.FileDialog.new()
        dlg.set_title("Save Project")
        dlg.set_modal(True)
        dlg.set_initial_name(f"project{self._default_project_extension()}")
        self._configure_project_filters(dlg, opening=False)
        retain_file_dialog(dlg)
        dlg.save(
            self.window,
            None,
            lambda obj, result, user_data: self.on_file_dialog_save_done(
                obj, result, user_data, callback
            ),
            None,
        )

    def on_file_dialog_save_done(
        self,
        obj: Gtk.FileDialog,
        result: Gio.AsyncResult,
        user_data: Optional[Callable[[], None]],
        callback: Optional[Callable[[], None]] = None,
    ) -> None:
        """Finalize save dialog path (`.esk` or `.xml`) and save project."""
        try:
            file = obj.save_finish(result)
        except Exception:
            return
        finally:
            release_file_dialog(obj)
        if not file:
            return
        path = file.get_path()
        if not path:
            return
        if not path.lower().endswith((".esk", ".xml")):
            path += self._default_project_extension()
        self.current_filepath = path
        self._project_display_name = None
        self._save_project_to_path(path)
        self.add_to_recent(path)
        self.update_dirty_state(False)
        if callback:
            callback()

    def show_save_as_dialog(self) -> None:
        """Show a save dialog to save the project as a `.esk` bundle or `.xml`."""
        dlg = Gtk.FileDialog.new()
        dlg.set_title("Save Project As")
        dlg.set_modal(True)
        ext = self._default_project_extension()
        if self.current_filepath:
            stem = os.path.splitext(os.path.basename(self.current_filepath))[0]
            dlg.set_initial_name(f"{stem}{ext}")
        else:
            dlg.set_initial_name(f"project{ext}")
        self._configure_project_filters(dlg, opening=False)
        retain_file_dialog(dlg)
        dlg.save(self.window, None, self.on_file_dialog_save_as_done, None)

    def on_file_dialog_save_as_done(
        self,
        obj: Gtk.FileDialog,
        result: Gio.AsyncResult,
        user_data: Optional[Callable[[], None]],
    ) -> None:
        """Handle completion of Save As dialog for `.esk` or `.xml` projects."""
        try:
            file = obj.save_finish(result)
        except Exception:
            return
        finally:
            release_file_dialog(obj)
        if not file:
            return
        path = file.get_path()
        if not path:
            return
        if not path.lower().endswith((".esk", ".xml")):
            path += self._default_project_extension()
        self.current_filepath = path
        self._project_display_name = None
        self._save_project_to_path(path)
        self.update_dirty_state(False)
        self.add_to_recent(path)

    def show_open_dialog(self) -> None:
        """Prompt the user to open an existing `.esk` or `.xml` project file."""
        filters, default_flt = self._build_project_filters(opening=True)
        initial_dir = os.path.dirname(self.current_filepath) if self.current_filepath else None

        def _on_picked(path: str) -> None:
            self.add_to_recent(path)
            self._load_project_from_path(path)

        open_file_dialog(
            self.window,
            "Open Project",
            filters,
            _on_picked,
            default_filter=default_flt,
            initial_folder=initial_dir,
        )

    def _refresh_sidebar_layers(self) -> None:
        """Refresh level, ghost, and layer controls in the sidebar after project load/reset."""
        if hasattr(self, "properties_dock") and self.properties_dock:
            lp = getattr(self.properties_dock, "layers_page", None)
            if lp is not None:
                lp.refresh_level_ui()
                lp.refresh_layers()

    def on_open_recent(self, action: Gio.SimpleAction, parameter) -> None:
        """
        Show a popover menu for opening recently used project files.

        Filters out missing paths, displays a list of recent project files anchored
        to the file menu button, and opens the selected project when clicked.
        Includes an option to clear the recent files list.
        """
        self.recent_files = [
            path for path in self.recent_files if os.path.exists(path)]

        popover = Gtk.Popover()

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        box.set_margin_top(6)
        box.set_margin_bottom(6)
        box.set_margin_start(6)
        box.set_margin_end(6)
        popover.set_child(box)

        if not self.recent_files:
            lbl = Gtk.Label(label="No recent files")
            box.append(lbl)
        else:
            for path in self.recent_files:
                btn = Gtk.Button(
                    label=Gio.File.new_for_path(path).get_basename())

                def _on_click(button, p=path):
                    self._load_project_from_path(p)
                    popover.popdown()
                btn.connect("clicked", _on_click)
                box.append(btn)

            separator = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
            box.append(separator)

            clear_btn = Gtk.Button(label="Clear Recent Files")

            def _on_clear_click(button):
                self.on_clear_recent(None, None)
                popover.popdown()
            clear_btn.connect("clicked", _on_clear_click)
            box.append(clear_btn)

        popover.set_parent(self.file_menu_button)
        popover.set_position(Gtk.PositionType.BOTTOM)

        popover.popup()

    def on_clear_recent(self, action: Gio.SimpleAction, parameter) -> None:
        """
        Clear the recent files list.
        """
        self.recent_files = []
        self.config.RECENT_FILES = self.recent_files
        config.save_config(self.config.__dict__)

    def _close_secondary_windows(self) -> None:
        """Close or destroy open secondary dialogs/windows so ``Gtk.Application`` exits cleanly."""
        tour = getattr(self, "_guided_tour", None)
        if tour is not None:
            try:
                tour.cleanup()
            except (AttributeError, RuntimeError):
                pass
            self._guided_tour = None

        tracked_attrs = (
            "_welcome_panel",
            "_help_window",
            "_summary_window",
            "_building_units_window",
            "_wall_cleanup_window",
            "_addon_manager_dialog",
            "_update_dialog",
            "_sample_projects_dialog",
            "_mcp_dialog",
            "_command_palette",
            "_splash",
            "_close_dialog",
            "_settings_dialog",
            "_about_dialog",
            "_bug_report_dialog",
            "_photo_render_dialog",
            "_layout_checks_window",
        )
        main_win = getattr(self, "window", None)
        seen: set[int] = set()
        candidates: list[object] = []
        for attr in tracked_attrs:
            w = getattr(self, attr, None)
            if w is not None and w is not main_win and id(w) not in seen:
                seen.add(id(w))
                candidates.append(w)

        get_windows = getattr(self, "get_windows", None)
        if callable(get_windows):
            try:
                for w in list(get_windows()):
                    if w is not None and w is not main_win and id(w) not in seen:
                        seen.add(id(w))
                        candidates.append(w)
            except (AttributeError, RuntimeError):
                pass

        for w in candidates:
            try:
                close_fn = getattr(w, "close", None)
                if callable(close_fn):
                    close_fn()
                destroy_fn = getattr(w, "destroy", None)
                if callable(destroy_fn):
                    destroy_fn()
            except (AttributeError, RuntimeError):
                pass

    def _on_main_window_destroyed(self, _window: object = None) -> None:
        """Tear down secondary windows and terminate the application once (idempotent)."""
        if getattr(self, "_shutting_down", False):
            return
        self._shutting_down = True
        self._close_secondary_windows()
        quit_fn = getattr(self, "quit", None)
        if callable(quit_fn):
            quit_fn()

    def on_exit(self, action: Gio.SimpleAction | None, parameter: object = None) -> None:
        """Handle exit/quit action by dismissing transient overlays and closing the main window."""
        for attr in ("_welcome_panel", "_command_palette"):
            overlay = getattr(self, attr, None)
            if overlay is None:
                continue
            try:
                get_vis = getattr(overlay, "get_visible", None)
                if not callable(get_vis) or get_vis():
                    close_fn = getattr(overlay, "close", None)
                    if callable(close_fn):
                        close_fn()
            except (AttributeError, RuntimeError):
                pass

        win = getattr(self, "window", None)
        if win is not None:
            win.close()
        else:
            self.quit()

    def on_close_request(self, window: Gtk.Window) -> bool:
        """
        Handle a request to close the main application window.

        If the project has unsaved changes, presents a confirmation dialog
        allowing the user to save, discard, or cancel the close action.
        Returns True to block the default close behavior while awaiting
        user input, or False to allow the window to close immediately.
        """
        if self._is_demo_active():
            ctrl = getattr(self, "_demo_controller", None)
            if ctrl is not None and hasattr(ctrl, "abort"):
                ctrl.abort()
            return False

        existing_dlg = getattr(self, "_close_dialog", None)
        if existing_dlg is not None:
            try:
                if existing_dlg.get_visible():
                    existing_dlg.present()
                    return True
            except (AttributeError, RuntimeError):
                pass
            self._close_dialog = None

        try:
            self.on_window_destroy(self)
        except Exception as e:
            print(f"Error saving settings: {e}")

        if not self.is_dirty:
            return False

        # Prompt user to save changes
        dlg = Gtk.MessageDialog(
            transient_for=self.window,
            modal=True,
            message_type=Gtk.MessageType.WARNING,
            buttons=Gtk.ButtonsType.NONE,
            text="Unsaved Changes",
            secondary_text="You have unsaved changes. Do you want to save before exiting?"
        )
        dlg.add_buttons(
            "Cancel", Gtk.ResponseType.CANCEL,
            "Discard", Gtk.ResponseType.CLOSE,
            "Save", Gtk.ResponseType.ACCEPT
        )

        def _clear_close_dlg(_d: Gtk.Window) -> bool:
            self._close_dialog = None
            return False

        self._close_dialog = dlg
        dlg.connect("close-request", _clear_close_dlg)
        dlg.connect("response", self.on_close_response)
        present_child_window(dlg, self.window)

        return True

    def apply_workspace_ui_from_config(self) -> None:
        """Apply toolbar density, flyout defaults, and dock side/width from ``self.config``."""
        from .ui.workspace_prefs import normalize_dock_side, normalize_dock_width

        tinfo = getattr(self, "toolset_info", None)
        if isinstance(tinfo, dict):
            apply_fn = tinfo.get("apply_workspace_ui")
            if callable(apply_fn):
                apply_fn(self.config)

        paned = getattr(self, "main_paned", None)
        dock = getattr(self, "properties_dock", None)
        ws = getattr(self, "workspace_paned", None)
        if paned is None or dock is None or ws is None:
            return

        side = normalize_dock_side(getattr(self.config, "DOCK_POSITION", "right"))
        dock_w = normalize_dock_width(getattr(self.config, "SIDEBAR_WIDTH", 320))
        win = getattr(self, "window", None)
        total_w = int(win.get_width()) if win is not None and hasattr(win, "get_width") else 0
        if total_w <= 0 and win is not None and hasattr(win, "get_allocated_width"):
            total_w = int(win.get_allocated_width())

        cur_start = paned.get_start_child()
        want_left = side == "left"
        if (want_left and cur_start is not dock) or (not want_left and cur_start is not ws):
            paned.set_start_child(None)
            paned.set_end_child(None)
            if want_left:
                paned.set_start_child(dock)
                paned.set_end_child(ws)
                paned.set_resize_start_child(False)
                paned.set_shrink_start_child(False)
                paned.set_resize_end_child(True)
                paned.set_shrink_end_child(True)
            else:
                paned.set_start_child(ws)
                paned.set_end_child(dock)
                paned.set_resize_start_child(True)
                paned.set_shrink_start_child(True)
                paned.set_resize_end_child(False)
                paned.set_shrink_end_child(False)

        if total_w > 0:
            if want_left:
                paned.set_position(dock_w)
            else:
                paned.set_position(max(200, total_w - dock_w))

    def set_dock_position(self, side: str) -> None:
        """Move the Layers & Properties dock to ``'left'`` or ``'right'`` and persist."""
        from .ui.workspace_prefs import normalize_dock_side

        norm = normalize_dock_side(side)
        self.config.DOCK_POSITION = norm
        self.apply_workspace_ui_from_config()
        if not self._is_demo_active():
            config.save_config(self.config.__dict__)
        self.canvas.emit("config-changed")

    def toggle_dock_position(self) -> None:
        """Switch the Layers & Properties dock between left and right sides."""
        from .ui.workspace_prefs import normalize_dock_side

        cur = normalize_dock_side(getattr(self.config, "DOCK_POSITION", "right"))
        self.set_dock_position("left" if cur == "right" else "right")

    def toggle_properties_dock(self) -> None:
        """Toggle visibility of the Layers & Properties dock panel."""
        dock = getattr(self, "properties_dock", None)
        if dock is None:
            return
        vis = bool(dock.stack.get_visible()) if hasattr(dock, "stack") else bool(dock.get_visible())
        if hasattr(dock, "stack"):
            dock.stack.set_visible(not vis)
        self.on_sidebar_toggled(dock, not vis)

    def set_toolbar_density(self, density: str) -> None:
        """Switch toolbar icon density between ``'normal'`` and ``'compact'``."""
        from .ui.workspace_prefs import normalize_toolbar_density

        self.config.TOOLBAR_DENSITY = normalize_toolbar_density(density)
        self.apply_workspace_ui_from_config()
        if not self._is_demo_active():
            config.save_config(self.config.__dict__)
        self.canvas.emit("config-changed")

    def reset_workspace_ui(self) -> None:
        """Reset dock position, width, toolbar density, and flyout defaults."""
        from .ui.workspace_prefs import WORKSPACE_UI_DEFAULTS

        for key, value in WORKSPACE_UI_DEFAULTS.items():
            setattr(self.config, key, value)
        self.apply_workspace_ui_from_config()
        if not self._is_demo_active():
            config.save_config(self.config.__dict__)
        self.canvas.emit("config-changed")

    def on_sidebar_toggled(self, dock: Gtk.Box, visible: bool) -> None:
        """
        Handle visibility changes for the properties sidebar.

        Restores the sidebar to its previous configured width when shown and
        collapses it to the minimal icon-bar width when hidden by adjusting
        the Gtk.Paned divider position.
        """
        from .ui.workspace_prefs import normalize_dock_side, normalize_dock_width

        side = normalize_dock_side(getattr(self.config, "DOCK_POSITION", "right"))
        total_w = self.window.get_allocated_width()
        if visible:
            width = normalize_dock_width(getattr(self.config, "SIDEBAR_WIDTH", 320))
            target_pos = width if side == "left" else total_w - width
            self.main_paned.set_position(target_pos)
        else:
            target_pos = 40 if side == "left" else total_w - 40
            self.main_paned.set_position(target_pos)

    def on_window_destroy(self, widget: Gtk.Window) -> bool:
        """
        Handle window destroy event.

        Saves application settings including window size, sidebar width,
        and internal split positions before closing the application.
        Returns True to block the default destroy behavior, or False to allow
        the window to close immediately.
        """
        if hasattr(self, 'config'):
            # Save settings
            # Update width if sidebar is open
            if hasattr(
                    self,
                    'properties_dock') and self.properties_dock.stack.get_visible():
                from .ui.workspace_prefs import normalize_dock_side

                side = normalize_dock_side(getattr(self.config, "DOCK_POSITION", "right"))
                pos = self.main_paned.get_position()
                width = pos if side == "left" else self.window.get_allocated_width() - pos
                if width > 50:  # Sanity check
                    self.config.SIDEBAR_WIDTH = width
            
            # Save the internal Layers/Properties split position
            if hasattr(self, 'properties_dock') and hasattr(self.properties_dock, 'content_paned'):
                split_pos = self.properties_dock.content_paned.get_position()
                if split_pos > 0:
                    paned_h = self.properties_dock.content_paned.get_height()
                    if paned_h > 0:
                        split_pos = max(120, min(split_pos, max(120, paned_h - 220)))
                    else:
                        split_pos = max(120, min(split_pos, 450))
                    self.config.LAYERS_PROPERTIES_SPLIT = split_pos

            # Save window state
            w, h = self.window.get_default_size()
            self.config.WINDOW_WIDTH = w
            self.config.WINDOW_HEIGHT = h
            self.config.WINDOW_MAXIMIZED = self.window.is_maximized()

            self._record_current_project_viewport()
            self._save_settings()
        return False

    def _save_settings(self) -> None:
        """
        Save application settings to the user's writable configuration file.

        Merges window and sidebar layout state into the loaded user settings
        and persists them via ``config.save_config``.
        """
        is_demo_fn = getattr(self, "_is_demo_active", None)
        if callable(is_demo_fn) and is_demo_fn():
            return
        # Collect values to save
        layout_data = {
            "WINDOW_WIDTH": self.config.WINDOW_WIDTH,
            "WINDOW_HEIGHT": self.config.WINDOW_HEIGHT,
            "WINDOW_MAXIMIZED": getattr(
                self.config,
                "WINDOW_MAXIMIZED",
                False),
            "SIDEBAR_WIDTH": getattr(
                self.config,
                "SIDEBAR_WIDTH",
                320),
            "DOCK_POSITION": getattr(
                self.config,
                "DOCK_POSITION",
                "right"),
            "TOOLBAR_DENSITY": getattr(
                self.config,
                "TOOLBAR_DENSITY",
                "normal"),
            "LAYERS_PROPERTIES_SPLIT": getattr(
                self.config,
                "LAYERS_PROPERTIES_SPLIT",
                200),
            "SHOW_PROPERTIES_PANEL": getattr(
                self.config,
                "SHOW_PROPERTIES_PANEL",
                True),
            "SHOW_WELCOME_PANEL": bool(
                getattr(
                    self.config,
                    "SHOW_WELCOME_PANEL",
                    True))}

        try:
            data = config.load_config()
            data.update(layout_data)
            config.save_config(data)
        except Exception as e:
            print(f"Failed to save settings: {e}")

    def on_window_close_request(self, *args) -> bool:
        """
        Handle window close request.

        Saves application settings and prompts the user to save changes if
        the canvas is dirty. Returns True to block the default close behavior,
        or False to allow the window to close immediately.
        """
        if self._is_demo_active():
            ctrl = getattr(self, "_demo_controller", None)
            if ctrl is not None and hasattr(ctrl, "abort"):
                ctrl.abort()
            self.window.destroy()
            return True

        try:
            self.on_window_destroy(self)
        except Exception as e:
            print(f"Error saving settings: {e}")

        if not self.is_dirty:
            self.window.destroy()
            return True
        # Prompt user to save changes
        dlg = Gtk.MessageDialog(
            transient_for=self.window,
            modal=True,
            message_type=Gtk.MessageType.QUESTION,
            buttons=Gtk.ButtonsType.NONE,
            text="You have unsaved changes. Do you want to save before exiting?")
        dlg.add_buttons(
            "Cancel", Gtk.ResponseType.CANCEL,
            "Save & Close", Gtk.ResponseType.YES,
            "Discard", Gtk.ResponseType.NO
        )
        dlg.connect("response", self.on_quit_response, self)
        present_child_window(dlg, self.window)
        return True

    def on_close_response(self, dialog: Gtk.MessageDialog, response: Gtk.ResponseType) -> None:
        """
        Handle response from close dialog.

        Closes the application window based on user response: Save & Close
        saves the current project and closes the window, Cancel keeps the
        window open, and Discard closes the window without saving.
        """
        self._close_dialog = None
        dialog.destroy()
        if response == Gtk.ResponseType.ACCEPT:  # Save
            if self.current_filepath:
                self._save_current_filepath()
                self.window.destroy()
            else:
                def after_save(*args):
                    self.window.destroy()
                self.show_save_dialog(callback=lambda: after_save())
        elif response == Gtk.ResponseType.CLOSE:  # Discard
            self.autosave_manager.clear_session_autosave()
            self.window.destroy()
        else:
            # Cancel or closed dialog
            pass

    def do_shutdown(self) -> None:
        """
        Perform application shutdown cleanup.

        This method overrides Gtk.Application.do_shutdown() to save recent
        files to the configuration before shutting down the application.
        """
        if self.plugin_manager is not None:
            self.plugin_manager.unload_all()
            set_active_plugin_manager(None)
        self._stop_autosave_timer()
        self.stop_mcp_server()
        self._stop_blender_watcher()
        self.autosave_manager.clear_session_autosave()
        if not self._is_demo_active():
            self._record_current_project_viewport()
            self.config.RECENT_FILES = self.recent_files
            config.save_config(self.config.__dict__)
        Gtk.Application.do_shutdown(self)


def main(argv: Optional[list[str]] = None) -> None:
    """
    Entry point for the application.

    Handles CLI flags like ``--version`` and ``--demo-replay`` and otherwise
    loads configuration, creates the application instance, and runs it.
    """
    args = sys.argv[1:] if argv is None else argv
    if "--mcp" in args:
        mcp_idx = args.index("--mcp")
        mcp_args = [arg for i, arg in enumerate(args) if i != mcp_idx]
        from .mcp.cli import main as mcp_main

        raise SystemExit(mcp_main(mcp_args))

    parsed = parse_cli_args(args)
    if parsed.show_version:
        print(f"EstiSketch {__version__}")
        return

    config_dict = config.load_config()
    settings = SimpleNamespace(**config_dict)
    crash_mgr = CrashHandler(enable_faulthandler=True)
    pending_crash = crash_mgr.install()
    app = EstimatorApp(
        settings,
        demo_replay_path=parsed.demo_replay_path,
        demo_speed=parsed.demo_speed,
        demo_exit_on_finish=parsed.demo_exit_on_finish,
        pending_crash_report=pending_crash,
    )
    crash_mgr.set_callback(app.show_crash_dialog)
    try:
        app.run(None)
    finally:
        crash_mgr.uninstall(clean_exit=True)


if __name__ == "__main__":
    main()
