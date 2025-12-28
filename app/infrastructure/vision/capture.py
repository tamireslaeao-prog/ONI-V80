"""
ONI v2.0 - Screen Capture
High-performance screen capture with DXcam and MSS fallback
"""
import asyncio
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any, Literal

import numpy as np
import structlog
from PIL import Image

from app.core.config import settings
from app.core.exceptions import CaptureError

logger = structlog.get_logger()


@dataclass
class CaptureResult:
    """Result of screen capture."""
    image: np.ndarray
    width: int
    height: int
    capture_time_ms: float
    backend: str
    timestamp: float


class ScreenCapture:
    """
    High-performance screen capture.
    
    Features:
    - Primary: DXcam (DirectX, Windows only, 60+ FPS)
    - Fallback: MSS (cross-platform, 30+ FPS)
    - Async wrapper for non-blocking capture
    - Region-based capture support
    - Multi-monitor support
    """
    
    def __init__(
        self,
        backend: Literal["dxcam", "mss", "auto"] = "auto",
        target_fps: int | None = None,
    ) -> None:
        """
        Initialize screen capture.
        
        Args:
            backend: Capture backend ("dxcam", "mss", or "auto")
            target_fps: Target frames per second
        """
        self._backend = backend
        self._target_fps = target_fps or settings.vision.capture_fps
        self._executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="capture")
        
        self._dxcam_camera: Any = None
        self._mss_sct: Any = None
        self._active_backend: str | None = None
        
        self._frame_interval = 1.0 / self._target_fps
        self._last_capture_time = 0.0
    
    async def initialize(self) -> None:
        """Initialize capture backend."""
        # Fix P9: Always init MSS as fallback or main, but keep instance alive
        # Actually P9 says reuse instance. initialize() should create it once.
        if self._backend == "auto":
            try:
                await self._init_dxcam()
                self._active_backend = "dxcam"
                logger.info("capture_backend_initialized", backend="dxcam")
            except Exception as e:
                logger.warning("dxcam_init_failed_using_mss", error=str(e))
                await self._init_mss()
                self._active_backend = "mss"
        elif self._backend == "dxcam":
            await self._init_dxcam()
            self._active_backend = "dxcam"
        else:
            await self._init_mss()
            self._active_backend = "mss"

        # If Dxcam active, we might still want MSS for get_screen_size fallback?
        # But let's stick to the plan: single instance if active backend is MSS
    
    async def _init_dxcam(self) -> None:
        """Initialize DXcam capture."""
        loop = asyncio.get_event_loop()
        await loop.run_in_executor(self._executor, self._init_dxcam_sync)
    
    def _init_dxcam_sync(self) -> None:
        """Synchronous DXcam initialization."""
        try:
            import dxcam
            self._dxcam_camera = dxcam.create(output_color="BGR")
        except ImportError:
            raise CaptureError("DXcam not installed")
        except Exception as e:
            raise CaptureError(f"DXcam initialization failed: {e}")
    
    async def _init_mss(self) -> None:
        """Initialize MSS capture."""
        try:
            import mss
            # Note: We don't store mss instance because it uses thread-local storage
            # and cannot be shared across threads. Instead, we create it fresh in
            # _capture_mss() which runs in the worker thread.
            # Just verify MSS is importable
            logger.info("capture_backend_initialized", backend="mss")
        except Exception as e:
            raise CaptureError(f"MSS initialization failed: {e}")
    
    async def capture(
        self,
        region: tuple[int, int, int, int] | None = None,
    ) -> CaptureResult:
        """
        Capture screen.
        
        Args:
            region: Optional region (x, y, width, height)
            
        Returns:
            Capture result with image data
        """
        if self._active_backend is None:
            await self.initialize()
        
        # Rate limiting
        now = time.perf_counter()
        elapsed = now - self._last_capture_time
        if elapsed < self._frame_interval:
            await asyncio.sleep(self._frame_interval - elapsed)
        
        start_time = time.perf_counter()
        
        loop = asyncio.get_event_loop()
        if self._active_backend == "dxcam":
            image = await loop.run_in_executor(
                self._executor,
                lambda: self._capture_dxcam(region)
            )
        else:
            image = await loop.run_in_executor(
                self._executor,
                lambda: self._capture_mss(region)
            )
        
        capture_time = (time.perf_counter() - start_time) * 1000
        self._last_capture_time = time.perf_counter()
        
        return CaptureResult(
            image=image,
            width=image.shape[1],
            height=image.shape[0],
            capture_time_ms=capture_time,
            backend=self._active_backend or "unknown",
            timestamp=time.time(),
        )
    
    def _capture_dxcam(
        self,
        region: tuple[int, int, int, int] | None = None,
    ) -> np.ndarray:
        """Capture using DXcam."""
        if self._dxcam_camera is None:
            raise CaptureError("DXcam not initialized")
        
        try:
            if region:
                # DXcam uses (left, top, right, bottom)
                x, y, w, h = region
                frame = self._dxcam_camera.grab(region=(x, y, x + w, y + h))
            else:
                frame = self._dxcam_camera.grab()
            
            if frame is None:
                raise CaptureError("DXcam returned None frame")
            
            return frame
            
        except Exception as e:
            raise CaptureError(f"DXcam capture failed: {e}")
    
    def _capture_mss(
        self,
        region: tuple[int, int, int, int] | None = None,
    ) -> np.ndarray:
        """Capture using MSS."""
        # Fix: MSS uses thread-local storage, so we must create instance in worker thread
        # Do NOT reuse self._mss_sct from main thread
        import mss

        try:
            # Create new MSS instance in this thread
            with mss.mss() as sct:
                if region:
                    # Fix P10: Region Consistency
                    x, y, w, h = region
                    monitor = {"left": x, "top": y, "width": w, "height": h}
                else:
                    # Primary monitor
                    monitor = sct.monitors[1]
                
                # Capture screenshot
                screenshot = sct.grab(monitor)
                
                # Convert to numpy array (BGR format)
                image = np.array(screenshot)
                # MSS returns BGRA, convert to BGR
                image = image[:, :, :3]
                
                return image
            
        except Exception as e:
            raise CaptureError(f"MSS capture failed: {e}")
    
    async def capture_pil(
        self,
        region: tuple[int, int, int, int] | None = None,
    ) -> Image.Image:
        """
        Capture screen and return as PIL Image.
        
        Args:
            region: Optional region
            
        Returns:
            PIL Image in RGB format
        """
        result = await self.capture(region)
        # Convert BGR to RGB
        rgb_image = result.image[:, :, ::-1]
        return Image.fromarray(rgb_image)
    
    def get_screen_size(self) -> tuple[int, int]:
        """Get primary screen dimensions."""
        try:
            import mss
            # Create fresh MSS instance (thread-safe)
            with mss.mss() as sct:
                monitor = sct.monitors[1]
                return monitor["width"], monitor["height"]
        except Exception:
            return 1920, 1080  # Fallback
    
    async def start_continuous_capture(
        self,
        callback: callable,
        fps: int | None = None,
    ) -> None:
        """
        Start continuous capture loop.
        
        Args:
            callback: Async function to call with each frame
            fps: Override target FPS
        """
        frame_interval = 1.0 / (fps or self._target_fps)
        
        while True:
            try:
                result = await self.capture()
                await callback(result)
                
                # Maintain frame rate
                elapsed = time.perf_counter() - self._last_capture_time
                if elapsed < frame_interval:
                    await asyncio.sleep(frame_interval - elapsed)
                    
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error("continuous_capture_error", error=str(e))
                await asyncio.sleep(0.1)
    
    async def cleanup(self) -> None:
        """Clean up capture resources."""
        if self._dxcam_camera is not None:
            try:
                del self._dxcam_camera
            except Exception:
                pass
            self._dxcam_camera = None
        
        # Note: We don't cleanup _mss_sct because we don't store it anymore
        # It's created fresh in each worker thread and auto-cleaned with `with` statement
        
        self._executor.shutdown(wait=False)
        logger.debug("capture_cleanup_complete")
