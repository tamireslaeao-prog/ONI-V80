"""
ONI v2.0 - Window Manager
Windows window control and management
"""
import ctypes
from ctypes import wintypes
from dataclasses import dataclass
from typing import Callable

import structlog
from rapidfuzz import fuzz

from app.core.exceptions import WindowNotFoundError

logger = structlog.get_logger()


# Win32 constants
SW_MINIMIZE = 6
SW_MAXIMIZE = 3
SW_RESTORE = 9
SW_SHOW = 5
SW_HIDE = 0

GW_HWNDNEXT = 2


@dataclass
class WindowInfo:
    """Information about a window."""
    hwnd: int
    title: str
    class_name: str
    x: int
    y: int
    width: int
    height: int
    is_visible: bool
    is_minimized: bool
    is_maximized: bool
    process_id: int


class WindowManager:
    """
    Windows window manager.
    
    Features:
    - List all windows
    - Find windows by title (fuzzy)
    - Focus, minimize, maximize, restore
    - Move and resize windows
    - Get window screenshots
    """
    
    def __init__(self) -> None:
        """Initialize window manager."""
        self._user32 = ctypes.windll.user32
        self._kernel32 = ctypes.windll.kernel32
    
    def get_all_windows(self, visible_only: bool = True) -> list[WindowInfo]:
        """
        Get list of all windows.
        
        Args:
            visible_only: Only include visible windows
        """
        windows = []
        
        def enum_callback(hwnd: int, _: int) -> bool:
            if visible_only and not self._user32.IsWindowVisible(hwnd):
                return True
            
            try:
                info = self._get_window_info(hwnd)
                if info.title:  # Skip windows without title
                    windows.append(info)
            except Exception:
                pass
            
            return True
        
        # Create callback type
        WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
        callback = WNDENUMPROC(enum_callback)
        
        self._user32.EnumWindows(callback, 0)
        
        return windows
    
    def find_window(
        self,
        title: str,
        fuzzy: bool = True,
        threshold: float = 0.7,
    ) -> WindowInfo | None:
        """
        Find window by title.
        
        Args:
            title: Window title to search
            fuzzy: Use fuzzy matching
            threshold: Fuzzy match threshold
        """
        windows = self.get_all_windows()
        
        if not fuzzy:
            # Exact match (case-insensitive)
            for window in windows:
                if title.lower() in window.title.lower():
                    return window
            return None
        
        # Fuzzy match
        best_match = None
        best_score = 0.0
        
        for window in windows:
            score = fuzz.ratio(title.lower(), window.title.lower()) / 100.0
            if score > best_score and score >= threshold:
                best_score = score
                best_match = window
        
        return best_match
    
    def find_windows(
        self,
        title: str,
        threshold: float = 0.5,
    ) -> list[WindowInfo]:
        """Find all windows matching title."""
        windows = self.get_all_windows()
        
        matches = []
        for window in windows:
            score = fuzz.ratio(title.lower(), window.title.lower()) / 100.0
            if score >= threshold:
                matches.append((score, window))
        
        # Sort by score
        matches.sort(key=lambda x: x[0], reverse=True)
        return [w for _, w in matches]
    
    def get_active_window(self) -> WindowInfo | None:
        """Get currently active window."""
        hwnd = self._user32.GetForegroundWindow()
        if hwnd:
            return self._get_window_info(hwnd)
        return None
    
    def focus_window(self, window: WindowInfo | int | str) -> bool:
        """
        Bring window to foreground.
        
        Args:
            window: WindowInfo, hwnd, or title
        """
        hwnd = self._resolve_hwnd(window)
        if hwnd is None:
            return False
        
        # Restore if minimized
        if self._user32.IsIconic(hwnd):
            self._user32.ShowWindow(hwnd, SW_RESTORE)
        
        # Bring to front
        self._user32.SetForegroundWindow(hwnd)
        
        logger.debug("window_focused", hwnd=hwnd)
        return True
    
    def minimize_window(self, window: WindowInfo | int | str) -> bool:
        """Minimize window."""
        hwnd = self._resolve_hwnd(window)
        if hwnd is None:
            return False
        
        self._user32.ShowWindow(hwnd, SW_MINIMIZE)
        return True
    
    def maximize_window(self, window: WindowInfo | int | str) -> bool:
        """Maximize window."""
        hwnd = self._resolve_hwnd(window)
        if hwnd is None:
            return False
        
        self._user32.ShowWindow(hwnd, SW_MAXIMIZE)
        return True
    
    def restore_window(self, window: WindowInfo | int | str) -> bool:
        """Restore window from minimized/maximized state."""
        hwnd = self._resolve_hwnd(window)
        if hwnd is None:
            return False
        
        self._user32.ShowWindow(hwnd, SW_RESTORE)
        return True
    
    def close_window(
        self,
        window: WindowInfo | int | str,
        force: bool = False,
    ) -> bool:
        """
        Close window.
        
        Args:
            window: Window to close
            force: Force close (terminate process)
        """
        hwnd = self._resolve_hwnd(window)
        if hwnd is None:
            return False
        
        if force:
            # Get process ID and terminate
            pid = wintypes.DWORD()
            self._user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            
            handle = self._kernel32.OpenProcess(1, False, pid.value)
            if handle:
                self._kernel32.TerminateProcess(handle, 0)
                self._kernel32.CloseHandle(handle)
        else:
            # Send WM_CLOSE (graceful)
            WM_CLOSE = 0x0010
            self._user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
        
        return True
    
    def move_window(
        self,
        window: WindowInfo | int | str,
        x: int,
        y: int,
        width: int | None = None,
        height: int | None = None,
    ) -> bool:
        """
        Move and optionally resize window.
        
        Args:
            window: Window to move
            x, y: New position
            width, height: New size (keep current if None)
        """
        hwnd = self._resolve_hwnd(window)
        if hwnd is None:
            return False
        
        # Get current size if not specified
        if width is None or height is None:
            current = self._get_window_info(hwnd)
            width = width or current.width
            height = height or current.height
        
        self._user32.MoveWindow(hwnd, x, y, width, height, True)
        return True
    
    # =========================================================================
    # Private Methods
    # =========================================================================
    
    def _resolve_hwnd(self, window: WindowInfo | int | str) -> int | None:
        """Resolve window argument to hwnd."""
        if isinstance(window, WindowInfo):
            return window.hwnd
        elif isinstance(window, int):
            return window
        elif isinstance(window, str):
            found = self.find_window(window)
            if found:
                return found.hwnd
            raise WindowNotFoundError(f"Window not found: {window}")
        return None
    
    def _get_window_info(self, hwnd: int) -> WindowInfo:
        """Get info for a window handle."""
        # Get title
        length = self._user32.GetWindowTextLengthW(hwnd) + 1
        title_buffer = ctypes.create_unicode_buffer(length)
        self._user32.GetWindowTextW(hwnd, title_buffer, length)
        title = title_buffer.value
        
        # Get class name
        class_buffer = ctypes.create_unicode_buffer(256)
        self._user32.GetClassNameW(hwnd, class_buffer, 256)
        class_name = class_buffer.value
        
        # Get position and size
        rect = wintypes.RECT()
        self._user32.GetWindowRect(hwnd, ctypes.byref(rect))
        
        # Get state
        is_visible = bool(self._user32.IsWindowVisible(hwnd))
        is_minimized = bool(self._user32.IsIconic(hwnd))
        is_maximized = bool(self._user32.IsZoomed(hwnd))
        
        # Get process ID
        pid = wintypes.DWORD()
        self._user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        
        return WindowInfo(
            hwnd=hwnd,
            title=title,
            class_name=class_name,
            x=rect.left,
            y=rect.top,
            width=rect.right - rect.left,
            height=rect.bottom - rect.top,
            is_visible=is_visible,
            is_minimized=is_minimized,
            is_maximized=is_maximized,
            process_id=pid.value,
        )
