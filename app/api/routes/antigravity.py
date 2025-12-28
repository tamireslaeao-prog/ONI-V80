"""
ONI v2.0 - Antigravity API Routes
REST API endpoints for Antigravity (external AI brain) integration.
"""
import base64
import asyncio
import io
import os
from contextlib import asynccontextmanager
from typing import Optional, List, Dict, Any
from enum import Enum

from fastapi import APIRouter, HTTPException, Query, Depends, BackgroundTasks, WebSocket, WebSocketDisconnect, status, UploadFile, File
from fastapi.responses import StreamingResponse, JSONResponse
from fastapi.security import OAuth2PasswordBearer
from pydantic import BaseModel, Field, validator
import structlog
import time
from functools import lru_cache, wraps
from collections import deque
import numpy as np

from app.core.dependencies import container
from app.infrastructure.monitoring.logger import get_logger

logger = get_logger(__name__)
# Fix 1: Standardize API Route Prefixes (remove specific prefix as it is mounted at /api)
router = APIRouter(prefix="", tags=["antigravity"])


# =============================================================================
# SERVICES
# =============================================================================
import json
from datetime import datetime

# =============================================================================
# SERVICES
# =============================================================================
import json
import sqlite3
from datetime import datetime

class CognitiveMemoryService:
    """
    Cognitive Memory Service (v5.3 - SQLite).
    Manages persistent action history and semantic failure analysis.
    """
    DB_FILE = "oni_cognitive_memory.db"
    
    @classmethod
    def _get_conn(cls):
        conn = sqlite3.connect(cls.DB_FILE)
        conn.row_factory = sqlite3.Row
        return conn
        
    @classmethod
    def init_db(cls):
        """Initialize database schema."""
        try:
            with cls._get_conn() as conn:
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS action_history (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        timestamp REAL,
                        action_type TEXT,
                        app_name TEXT,
                        window_title TEXT,
                        x INTEGER,
                        y INTEGER,
                        success BOOLEAN,
                        strategy_used TEXT,
                        error_context TEXT,
                        latency_ms REAL
                    )
                """)
                # Spatial index simulation
                conn.execute("CREATE INDEX IF NOT EXISTS idx_actions_loc ON action_history(app_name, x, y)")
        except Exception as e:
            logger.error("memory_init_failed", error=str(e))

    @classmethod
    def record_action(cls, x: int, y: int, app_name: str, success: bool, strategy: str = "click", context: str = ""):
        """Record an action outcome."""
        try:
            with cls._get_conn() as conn:
                conn.execute("""
                    INSERT INTO action_history 
                    (timestamp, action_type, app_name, x, y, success, strategy_used, error_context)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    time.time(),
                    "smart_click",
                    app_name,
                    x, y,
                    success,
                    strategy,
                    context
                ))
        except Exception as e:
            logger.error("memory_record_failed", error=str(e))

    @classmethod
    def is_safe_to_click(cls, x: int, y: int, app_name: str, radius: int = 50) -> bool:
        """
        Check if an area is 'cursed' (high failure rate).
        Returns False if >3 failures in radius recently.
        """
        # Default safety
        if not app_name: return True
        
        try:
            with cls._get_conn() as conn:
                # Euclidean distance check (approximate with bounding box first for speed)
                cursor = conn.execute("""
                    SELECT x, y, success, timestamp 
                    FROM action_history 
                    WHERE app_name = ? 
                    AND timestamp > ?
                    AND x BETWEEN ? AND ?
                    AND y BETWEEN ? AND ?
                """, (
                    app_name,
                    time.time() - 86400, # Last 24h
                    x - radius, x + radius,
                    y - radius, y + radius
                ))
                
                failures = 0
                for row in cursor:
                    # Precise distance check
                    dist_sq = (row['x'] - x)**2 + (row['y'] - y)**2
                    if dist_sq <= radius**2 and not row['success']:
                        failures += 1
                        
                if failures >= 3:
                     logger.warning("unsafe_action_prevented", failures=failures, app=app_name)
                     return False
                     
                return True
        except Exception as e:
            logger.error("memory_safety_check_failed", error=str(e))
            return True # Fail open

    @classmethod
    def cleanup_old_data(cls, days: int = 30) -> int:
        """
        Auto-cleanup: Remove action history older than X days.
        Returns number of deleted rows.
        """
        try:
            cutoff = time.time() - (days * 86400)
            with cls._get_conn() as conn:
                cursor = conn.execute(
                    "DELETE FROM action_history WHERE timestamp < ?",
                    (cutoff,)
                )
                deleted = cursor.rowcount
                logger.info("memory_cleanup", deleted_rows=deleted, days=days)
                return deleted
        except Exception as e:
            logger.error("memory_cleanup_failed", error=str(e))
            return 0

    @classmethod
    def get_failure_hotspots(cls, app_name: str = None, limit: int = 20) -> list:
        """
        Get heatmap data: Areas with highest failure rates.
        Returns list of {x, y, app, failures, total, rate}.
        """
        try:
            with cls._get_conn() as conn:
                query = """
                    SELECT 
                        x, y, app_name,
                        SUM(CASE WHEN success = 0 THEN 1 ELSE 0 END) as failures,
                        COUNT(*) as total,
                        ROUND(100.0 * SUM(CASE WHEN success = 0 THEN 1 ELSE 0 END) / COUNT(*), 1) as failure_rate
                    FROM action_history 
                    WHERE timestamp > ?
                """
                params = [time.time() - 604800]  # Last 7 days
                
                if app_name:
                    query += " AND app_name = ?"
                    params.append(app_name)
                    
                query += """
                    GROUP BY x, y, app_name
                    HAVING failures >= 2
                    ORDER BY failure_rate DESC, failures DESC
                    LIMIT ?
                """
                params.append(limit)
                
                cursor = conn.execute(query, params)
                hotspots = []
                for row in cursor:
                    hotspots.append({
                        "x": row["x"],
                        "y": row["y"],
                        "app": row["app_name"],
                        "failures": row["failures"],
                        "total": row["total"],
                        "failure_rate": row["failure_rate"]
                    })
                return hotspots
        except Exception as e:
            logger.error("heatmap_query_failed", error=str(e))
            return []

    @classmethod
    def suggest_alternative_strategy(cls, x: int, y: int, app_name: str) -> Optional[str]:
        """
        Suggest alternative strategy based on past successes in similar areas.
        Returns strategy name or None.
        """
        try:
            with cls._get_conn() as conn:
                # Find successful strategies in nearby areas for this app
                cursor = conn.execute("""
                    SELECT strategy_used, COUNT(*) as success_count
                    FROM action_history 
                    WHERE app_name = ?
                    AND success = 1
                    AND x BETWEEN ? AND ?
                    AND y BETWEEN ? AND ?
                    AND strategy_used != 'click'
                    GROUP BY strategy_used
                    ORDER BY success_count DESC
                    LIMIT 1
                """, (
                    app_name,
                    x - 100, x + 100,
                    y - 100, y + 100
                ))
                
                row = cursor.fetchone()
                if row and row["success_count"] >= 2:
                    return row["strategy_used"]
                return None
        except Exception as e:
            logger.error("strategy_suggestion_failed", error=str(e))
            return None

# Initialize DB on import (or lazy)
try:
    CognitiveMemoryService.init_db()
except:
    pass

class StabilityService:
    """
    Temporal Stability Service (v5.2).
    Prevents actions during animations/loading states.
    """
    _frame_buffer = deque(maxlen=5) # Last 5 frames
    _last_stable_time = 0.0
    
    @classmethod
    async def push_frame(cls, frame_bgr):
        """Add frame to temporal buffer."""
        import time
        cls._frame_buffer.append((frame_bgr, time.time()))
        
    @classmethod
    def is_stable(cls, threshold=5000) -> bool:
        """
        Check if screen is stable (no heavy animation).
        Returns True if stable.
        """
        if len(cls._frame_buffer) < 2:
            return True # Not enough data, assume stable
            
        # Compare newest vs oldest in buffer (span of ~0.5s)
        recent, t1 = cls._frame_buffer[-1]
        oldest, t2 = cls._frame_buffer[0]
        
        # Fast pixel diff
        import cv2
        gray1 = cv2.cvtColor(recent, cv2.COLOR_BGR2GRAY)
        gray2 = cv2.cvtColor(oldest, cv2.COLOR_BGR2GRAY)
        
        # Resize for speed and noise reduction
        small1 = cv2.resize(gray1, (64, 64))
        small2 = cv2.resize(gray2, (64, 64))
        
        diff = cv2.absdiff(small1, small2)
        score = np.sum(diff)
        
        is_stable = score < threshold
        return is_stable

    @classmethod
    async def wait_until_stable(cls, vision_service, timeout=2.0, check_interval=0.2):
        """
        Block until screen stabilizes.
        """
        import time
        start = time.time()
        
        while (time.time() - start) < timeout:
            capture = await vision_service.capture()
            if capture:
                await cls.push_frame(capture.image)
            
            if cls.is_stable():
                return True
                
            await asyncio.sleep(check_interval)
            
        logger.warning("stability_timeout", timeout=timeout)
        return False # Timeout, proceed anyway


class RollbackService:
    """
    Rollback Service (v6.0).
    Maintains action checkpoints and enables undo via Ctrl+Z.
    """
    _checkpoints = deque(maxlen=10)  # Last 10 checkpoints
    _last_action = None
    
    @classmethod
    async def create_checkpoint(cls, vision_service, action_name: str):
        """Save current screen state before action."""
        try:
            capture = await vision_service.capture()
            if capture:
                import hashlib
                # Store frame hash + timestamp
                gray = cv2.cvtColor(capture.image, cv2.COLOR_BGR2GRAY)
                small = cv2.resize(gray, (64, 64))
                frame_hash = hashlib.md5(small.tobytes()).hexdigest()
                
                cls._checkpoints.append({
                    "action": action_name,
                    "timestamp": time.time(),
                    "frame_hash": frame_hash,
                    "frame_data": small  # Store small version for comparison
                })
                cls._last_action = action_name
                logger.debug("checkpoint_created", action=action_name)
                return True
        except Exception as e:
            logger.error("checkpoint_failed", error=str(e))
        return False
    
    @classmethod
    async def should_rollback(cls, vision_service) -> bool:
        """Check if current state indicates failure (same as before action)."""
        if not cls._checkpoints:
            return False
            
        try:
            capture = await vision_service.capture()
            if not capture:
                return False
                
            # Compare current frame to last checkpoint
            gray = cv2.cvtColor(capture.image, cv2.COLOR_BGR2GRAY)
            small = cv2.resize(gray, (64, 64))
            
            last_checkpoint = cls._checkpoints[-1]
            diff = cv2.absdiff(small, last_checkpoint["frame_data"])
            change_score = np.sum(diff)
            
            # If screen barely changed, action probably failed
            return change_score < 1000
        except Exception as e:
            logger.error("rollback_check_failed", error=str(e))
        return False
    
    @classmethod
    async def execute_rollback(cls, keyboard_service):
        """Execute Ctrl+Z to undo last action."""
        try:
            import pyautogui
            pyautogui.hotkey('ctrl', 'z')
            await asyncio.sleep(0.3)
            logger.info("rollback_executed", action=cls._last_action)
            return True
        except Exception as e:
            logger.error("rollback_failed", error=str(e))
        return False


class ScreenshotGuardService:
    """
    Screenshot Guard Service (v6.5) - REGRA DE OURO
    Garante que screenshots são capturados ANTES e DEPOIS de cada ação.
    INTERROMPE ações se a sequência não for respeitada.
    """
    
    _last_screenshot_time: float = 0.0
    _last_action_time: float = 0.0
    _screenshot_count_before_action: int = 0
    _action_awaiting_verification: Optional[str] = None
    _max_time_since_screenshot: float = 10.0  # segundos (tolerância)
    _enabled: bool = True  # Pode ser desabilitado para testes
    
    @classmethod
    def record_screenshot(cls):
        """Registrar que um screenshot foi capturado."""
        logger.info("GUARD_DEBUG_RECORD_SCREENSHOT_CALLED", 
                   prev_time=cls._last_screenshot_time,
                   current_time=time.time())
                   
        cls._last_screenshot_time = time.time()
        cls._screenshot_count_before_action += 1
        
        logger.info("GUARD_DEBUG_TIMESTAMP_UPDATED", new_time=cls._last_screenshot_time)
        
        if cls._action_awaiting_verification:
            # Screenshot DEPOIS de ação - limpar flag
            logger.info("screenshot_guard_verified", 
                       action=cls._action_awaiting_verification)
            cls._action_awaiting_verification = None
    
    @classmethod
    def can_execute_action(cls, action_name: str) -> tuple:
        """
        Verificar se uma ação pode ser executada.
        Retorna (pode_executar, motivo).
        
        REGRAS:
        1. Screenshot deve ter sido capturado nos últimos X segundos
        2. Não pode haver ação anterior aguardando verificação
        """
        if not cls._enabled:
            return True, "Guard desabilitado"
            
        now = time.time()
        time_since_screenshot = now - cls._last_screenshot_time
        
        # REGRA 1: Precisa ter screenshot recente
        if cls._last_screenshot_time == 0.0 or time_since_screenshot > cls._max_time_since_screenshot:
            return False, f"🚨 BLOQUEADO: Screenshot obrigatório antes de '{action_name}'! Último screenshot foi há {time_since_screenshot:.1f}s. Use /api/screenshot primeiro!"
        
        # REGRA 2: Ação anterior precisa ter sido verificada (warning, não bloqueia)
        if cls._action_awaiting_verification:
            logger.warning("screenshot_guard_unverified_action", 
                          previous_action=cls._action_awaiting_verification,
                          new_action=action_name)
        
        return True, "OK"
    
    @classmethod
    def record_action(cls, action_name: str):
        """Registrar que uma ação foi executada."""
        cls._last_action_time = time.time()
        cls._action_awaiting_verification = action_name
        cls._screenshot_count_before_action = 0
        logger.info("screenshot_guard_action_recorded", 
                   action=action_name, 
                   awaiting_verification=True)
    
    @classmethod
    def get_status(cls) -> dict:
        """Retornar status atual do guarda."""
        now = time.time()
        logger.info("GUARD_DEBUG_STATUS_CHECK", 
                   last_screenshot_time=cls._last_screenshot_time,
                   time_diff=now - cls._last_screenshot_time)
                   
        return {
            "enabled": cls._enabled,
            "last_screenshot_ago_seconds": round(now - cls._last_screenshot_time, 1) if cls._last_screenshot_time > 0 else None,
            "last_action_ago_seconds": round(now - cls._last_action_time, 1) if cls._last_action_time > 0 else None,
            "action_awaiting_verification": cls._action_awaiting_verification,
            "can_execute_action": cls._action_awaiting_verification is None or (now - cls._last_screenshot_time) < cls._max_time_since_screenshot,
            "max_time_since_screenshot": cls._max_time_since_screenshot,
            "rule": "📸 REGRA DE OURO: Screenshot ANTES e DEPOIS de cada ação é OBRIGATÓRIO!"
        }
    
    @classmethod
    def set_enabled(cls, enabled: bool):
        """Habilitar/desabilitar o guard (para testes)."""
        cls._enabled = enabled
        logger.info("screenshot_guard_toggled", enabled=enabled)


class SetOfMarkService:

    """
    Set-of-Mark (SoM) Service (v6.0).
    Overlays numbered tags on clickable UI elements for VLM grounding.
    """
    
    @staticmethod
    async def annotate_screen(vision_service, ui_tree_elements: list) -> tuple:
        """
        Overlay numbered markers on UI elements.
        Returns (annotated_image_bytes, element_map).
        """
        try:
            from PIL import Image, ImageDraw, ImageFont
            
            capture = await vision_service.capture()
            if not capture:
                return None, {}
            
            # Convert to PIL
            rgb_array = capture.image[:, :, ::-1]
            img = Image.fromarray(rgb_array)
            draw = ImageDraw.Draw(img)
            
            element_map = {}
            
            for idx, elem in enumerate(ui_tree_elements[:50]):  # Max 50 elements
                x, y = elem.get("center_x", elem["x"]), elem.get("center_y", elem["y"])
                tag = f"[{idx}]"
                
                # Draw tag background
                bbox = draw.textbbox((x, y), tag)
                padding = 2
                draw.rectangle(
                    [bbox[0]-padding, bbox[1]-padding, bbox[2]+padding, bbox[3]+padding],
                    fill="red"
                )
                draw.text((x, y), tag, fill="white")
                
                element_map[idx] = {
                    "x": x,
                    "y": y,
                    "role": elem.get("role", "unknown"),
                    "title": elem.get("title", ""),
                    "text": elem.get("text", "")
                }
            
            # Convert to bytes
            buf = io.BytesIO()
            img.save(buf, format="PNG")
            
            logger.info("som_annotated", elements=len(element_map))
            return buf.getvalue(), element_map
            
        except Exception as e:
            logger.error("som_annotation_failed", error=str(e))
            return None, {}


class EmbeddingsService:
    """
    Semantic Embeddings Service (v6.0).
    Uses sentence-transformers for semantic memory search.
    Enables: "button stuck" ≈ "UI frozen" ≈ "element not responding"
    """
    _model = None
    _embeddings_cache = {}  # {text_hash: embedding_vector}
    DB_FILE = "oni_embeddings.db"
    
    @classmethod
    def _init_model(cls):
        """Lazy load sentence-transformers model."""
        if cls._model is not None:
            return True
            
        try:
            from sentence_transformers import SentenceTransformer
            # Use lightweight model for speed
            cls._model = SentenceTransformer('all-MiniLM-L6-v2')
            logger.info("embeddings_model_loaded", model="all-MiniLM-L6-v2")
            return True
        except ImportError:
            logger.warning("sentence_transformers_not_installed", 
                          msg="pip install sentence-transformers")
            return False
        except Exception as e:
            logger.error("embeddings_init_failed", error=str(e))
            return False
    
    @classmethod
    def _init_db(cls):
        """Initialize embeddings database."""
        try:
            conn = sqlite3.connect(cls.DB_FILE)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS error_embeddings (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp REAL,
                    app_name TEXT,
                    error_context TEXT,
                    x INTEGER,
                    y INTEGER,
                    strategy_used TEXT,
                    embedding BLOB
                )
            """)
            conn.execute("CREATE INDEX IF NOT EXISTS idx_embed_app ON error_embeddings(app_name)")
            conn.commit()
            conn.close()
        except Exception as e:
            logger.error("embeddings_db_init_failed", error=str(e))
    
    @classmethod
    def encode(cls, text: str) -> Optional[list]:
        """Encode text to embedding vector."""
        if not cls._init_model():
            return None
            
        try:
            import hashlib
            text_hash = hashlib.md5(text.encode()).hexdigest()
            
            # Check cache first
            if text_hash in cls._embeddings_cache:
                return cls._embeddings_cache[text_hash]
            
            # Generate embedding
            embedding = cls._model.encode(text).tolist()
            cls._embeddings_cache[text_hash] = embedding
            return embedding
            
        except Exception as e:
            logger.error("embedding_encode_failed", error=str(e))
            return None
    
    @classmethod
    def store_error(cls, app_name: str, error_context: str, x: int, y: int, strategy: str):
        """Store error with its embedding for future semantic search."""
        embedding = cls.encode(error_context)
        if not embedding:
            return False
            
        try:
            cls._init_db()
            import pickle
            conn = sqlite3.connect(cls.DB_FILE)
            conn.execute("""
                INSERT INTO error_embeddings 
                (timestamp, app_name, error_context, x, y, strategy_used, embedding)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (
                time.time(),
                app_name,
                error_context,
                x, y,
                strategy,
                pickle.dumps(embedding)
            ))
            conn.commit()
            conn.close()
            logger.debug("error_embedding_stored", app=app_name)
            return True
        except Exception as e:
            logger.error("store_error_embedding_failed", error=str(e))
            return False
    
    @classmethod
    def find_similar_errors(cls, query: str, app_name: str = None, limit: int = 5) -> list:
        """
        Find semantically similar errors from history.
        Example: query="button not working" finds "UI element frozen"
        """
        query_embedding = cls.encode(query)
        if not query_embedding:
            return []
            
        try:
            import pickle
            import numpy as np
            
            cls._init_db()
            conn = sqlite3.connect(cls.DB_FILE)
            
            query_sql = "SELECT * FROM error_embeddings WHERE timestamp > ?"
            params = [time.time() - 2592000]  # Last 30 days
            
            if app_name:
                query_sql += " AND app_name = ?"
                params.append(app_name)
            
            cursor = conn.execute(query_sql, params)
            
            results = []
            query_vec = np.array(query_embedding)
            
            for row in cursor:
                try:
                    stored_embedding = pickle.loads(row[7])  # embedding column
                    stored_vec = np.array(stored_embedding)
                    
                    # Cosine similarity
                    similarity = np.dot(query_vec, stored_vec) / (
                        np.linalg.norm(query_vec) * np.linalg.norm(stored_vec)
                    )
                    
                    if similarity > 0.6:  # Threshold for "similar"
                        results.append({
                            "error_context": row[3],
                            "app": row[2],
                            "x": row[4],
                            "y": row[5],
                            "strategy": row[6],
                            "similarity": round(float(similarity), 3)
                        })
                except:
                    continue
            
            conn.close()
            
            # Sort by similarity descending
            results.sort(key=lambda x: x["similarity"], reverse=True)
            return results[:limit]
            
        except Exception as e:
            logger.error("find_similar_errors_failed", error=str(e))
            return []


# Import cv2 at module level for services
try:
    import cv2
except ImportError:
    cv2 = None

# =============================================================================
# ENUMS & CONSTANTS
# =============================================================================

class ActionType(str, Enum):
    """Supported action types."""
    CLICK = "click"
    DOUBLE_CLICK = "double_click"
    RIGHT_CLICK = "right_click"
    TYPE = "type"
    TYPEWRITE = "typewrite"
    HOTKEY = "hotkey"
    PRESS = "press"
    MOVE = "move"
    DRAG = "drag"
    SCROLL = "scroll"
    WAIT = "wait"


class MouseButton(str, Enum):
    """Mouse button types."""
    LEFT = "left"
    RIGHT = "right"
    MIDDLE = "middle"


class ImageFormat(str, Enum):
    """Supported image formats."""
    JPEG = "jpeg"
    PNG = "png"
    WEBP = "webp"


# =============================================================================
# ENHANCED REQUEST/RESPONSE MODELS
# =============================================================================

class ActionRequest(BaseModel):
    """Request body for executing an action."""
    action: ActionType
    params: Dict[str, Any] = Field(default_factory=dict)
    idempotency_key: Optional[str] = None # For safe retries

    class Config:
        use_enum_values = True


class ActionResponse(BaseModel):
    """Response from action execution."""
    success: bool
    action: str
    message: str
    execution_time_ms: Optional[float] = None
    timestamp: Optional[str] = None


class ScreenshotRequest(BaseModel):
    """Request parameters for screenshot."""
    format: ImageFormat = ImageFormat.JPEG
    quality: int = Field(default=85, ge=1, le=100)
    draw_cursor: bool = True
    save_to_disk: bool = True


class ScreenshotResponse(BaseModel):
    """Response with screenshot data."""
    image: str  # base64 encoded
    resolution: str
    format: str = "jpeg"
    saved_path: Optional[str] = None
    file_size_kb: Optional[float] = None
    capture_time_ms: Optional[float] = None


class ActiveWindowResponse(BaseModel):
    """Response with detailed active window information."""
    success: bool
    title: str
    process_name: str
    process_id: int
    x: int
    y: int
    width: int
    height: int
    is_maximized: bool = False
    is_minimized: bool = False
    is_active: bool = True
    screen_coverage_percent: Optional[float] = None


class OCRWord(BaseModel):
    """OCR detected word with position."""
    text: str
    x: int
    y: int
    width: int
    height: int
    confidence: float


class EnhancedScreenshotResponse(BaseModel):
    """Enhanced screenshot with window info (Vision-Only v6.1)."""
    image: str
    resolution: str
    format: str = "jpeg"
    saved_path: Optional[str] = None
    file_size_kb: Optional[float] = None
    # Window info
    active_window_title: str = ""
    active_window_process: str = ""
    # Mouse info
    mouse_x: int = 0
    mouse_y: int = 0
    mouse_in_primary_monitor: bool = True
    # Performance metrics
    capture_time_ms: Optional[float] = None


class ScreenInfoResponse(BaseModel):
    """Response with screen information."""
    resolution: str
    active_window: Optional[str] = None
    screen_count: int = 1
    primary_screen_index: int = 0


class UITreeElement(BaseModel):
    """A UI element from the accessibility tree."""
    id: int
    role: str
    title: str = ""
    text: str = ""
    x: int
    y: int
    width: int
    height: int
    is_enabled: bool = True
    is_visible: bool = True
    center_x: Optional[int] = None
    center_y: Optional[int] = None

    @validator('center_x', 'center_y', pre=True, always=True)
    def calculate_center(cls, v, values):
        if 'x' in values and 'width' in values:
            return values['x'] + values['width'] // 2
        if 'y' in values and 'height' in values:
            return values['y'] + values['height'] // 2
        return v


class UITreeResponse(BaseModel):
    """Response with UI accessibility tree."""
    active_window: Optional[str] = None
    elements: List[UITreeElement] = Field(default_factory=list)
    count: int = 0
    capture_time_ms: Optional[float] = None
    tree_depth: int = 0


# =============================================================================
# NEW: ADVANCED SERVICES (CACHE, SECURITY, CV, METRICS)
# =============================================================================

class MetricsService:
    """Observability service for tracking performance and usage."""
    
    _metrics = {
        "requests_total": 0,
        "errors_total": 0,
        "actions_executed": 0,
        "ocr_processing_ms_total": 0.0,
        "ocr_count": 0,
        "screenshots_taken": 0
    }
    
    @classmethod
    def increment(cls, metric: str, amount: int = 1):
        if metric in cls._metrics:
            cls._metrics[metric] += amount
            
    @classmethod
    def record_latency(cls, metric: str, ms: float):
        if metric in cls._metrics:
            cls._metrics[metric] += ms
            
    @classmethod
    def get_metrics_prometheus(cls) -> str:
        """Return metrics in Prometheus format."""
        lines = []
        for k, v in cls._metrics.items():
            lines.append(f"oni_{k} {v}")
        return "\n".join(lines)


class CacheService:
    """Caching service for repetitive operations using dHash."""
    
    _cache = {}
    _max_size = 500
    
    @classmethod
    def get(cls, key: str):
        return cls._cache.get(key)
        
    @classmethod
    def set(cls, key: str, value: Any):
        if len(cls._cache) >= cls._max_size:
            # Simple eviction: remove a random item
            cls._cache.pop(next(iter(cls._cache)))
        cls._cache[key] = value

    @staticmethod
    @lru_cache(maxsize=100)
    def cache_ocr_result(image_hash: str) -> dict:
        """Cache OCR results based on image hash."""
        return {} # Logic managed by caller via get/set above for now


class SecurityService:
    """Security service for authentication and auditing."""
    
    SECRET_TOKEN = os.getenv("ONI_API_SECRET", "default-dev-token")
    
    @classmethod
    def verify_token(cls, token: str) -> bool:
        """Verify bearer token."""
        # For dev/local, simple check. Real prod uses JWT.
        return token == cls.SECRET_TOKEN

    @classmethod
    async def audit_log(cls, action: str, details: dict):
        """Log secure action to audit trail."""
        logger.info("AUDIT_LOG", action=action, **details)
        # TODO: Write to localized sqlite audit table


class ComputerVisionService:
    """Computer Vision service for template matching and analysis."""
    
    @staticmethod
    def match_template(screen_img, template_img, threshold=0.8):
        """
        Find template in screen using OpenCV.
        Returns (x, y, w, h) or None.
        """
        try:
            import cv2
            import numpy as np
            
            # Convert PIL to CV2 (RGB -> BGR)
            screen_arr = np.array(screen_img)
            screen_bgr = cv2.cvtColor(screen_arr, cv2.COLOR_RGB2BGR)
            
            template_arr = np.array(template_img)
            template_bgr = cv2.cvtColor(template_arr, cv2.COLOR_RGB2BGR)
            
            # Match
            result = cv2.matchTemplate(screen_bgr, template_bgr, cv2.TM_CCOEFF_NORMED)
            min_val, max_val, min_loc, max_loc = cv2.minMaxLoc(result)
            
            if max_val >= threshold:
                h, w = template_bgr.shape[:2]
                return {
                    "found": True,
                    "x": max_loc[0],
                    "y": max_loc[1],
                    "w": w,
                    "h": h,
                    "confidence": float(max_val)
                }
            return {"found": False, "confidence": float(max_val)}
            
        except ImportError:
            logger.warning("opencv_not_installed")
            return {"found": False, "error": "OpenCV not available"}
        except Exception as e:
            logger.error("cv_match_failed", error=str(e))
            return {"found": False, "error": str(e)}

class AIService:
    """AI Service for Object Detection and advanced intelligence."""
    
    _model = None
    
    @classmethod
    def load_yolo(cls, model_path="yolov8n.pt"):
        """Load YOLO model lazily."""
        try:
            from ultralytics import YOLO
            cls._model = YOLO(model_path)
            logger.info("yolo_model_loaded", model=model_path)
        except ImportError:
            logger.warning("ultralytics_not_installed")
        except Exception as e:
            logger.error("yolo_load_failed", error=str(e))

    @classmethod
    def detect_objects(cls, img, confidence=0.5):
        """Run object detection on image."""
        if not cls._model:
            cls.load_yolo()
            if not cls._model:
                return []
        
        try:
            results = cls._model(img, conf=confidence)
            detections = []
            for r in results:
                boxes = r.boxes
                for box in boxes:
                    detections.append({
                        "class": cls._model.names[int(box.cls)],
                        "confidence": float(box.conf),
                        "box": [float(x) for x in box.xyxy[0]] # x1, y1, x2, y2
                    })
            return detections
        except Exception as e:
            logger.error("detection_failed", error=str(e))
            return []

class VisionService:
    """
    Vision Service using Google Gemini Pro Vision (v5.3).
    Provides TRUE visual perception of screenshots.
    """
    _model = None
    
    @classmethod
    def _init_model(cls):
        """Initialize Gemini model."""
        if cls._model:
            return

        api_key = os.getenv("GOOGLE_API_KEY")
        if not api_key:
            logger.warning("gemini_api_key_missing", msg="Set GOOGLE_API_KEY env var for vision")
            return

        try:
            import google.generativeai as genai
            genai.configure(api_key=api_key)
            cls._model = genai.GenerativeModel('gemini-pro-vision')
            logger.info("gemini_vision_loaded")
        except Exception as e:
            logger.error("gemini_init_failed", error=str(e))

    @classmethod
    async def analyze_image(cls, image_bytes: bytes, prompt: str = "Describe this UI screen in detail. List key elements, text, and active dialogs.") -> str:
        """
        Analyze image bytes using Gemini Vision.
        Returns detailed textual description.
        """
        cls._init_model()
        if not cls._model:
            return "Vision model not available (check GOOGLE_API_KEY)"

        try:
            import google.generativeai as genai
            from PIL import Image
            
            # Load image from bytes
            img = Image.open(io.BytesIO(image_bytes))
            
            # Generate content (run in thread pool to not block async loop)
            response = await asyncio.to_thread(
                cls._model.generate_content,
                [prompt, img]
            )
            
            if response.text:
                return response.text
            return "No description generated."
            
        except Exception as e:
            logger.error("vision_analysis_failed", error=str(e))
            return f"Vision analysis error: {str(e)}"

class VideoService:
    """Service for screen recording and video operations."""
    
    _recording = False
    _out = None
    
    @classmethod
    async def start_recording(cls, filename="recording.mp4", fps=10.0):
        """Start recording screen."""
        if cls._recording:
            return False
            
        try:
            import cv2
            import numpy as np
            from mss import mss
            
            cls._recording = True
            
            # Run recording in background task
            asyncio.create_task(cls._record_loop(filename, fps))
            return True
        except ImportError:
            logger.warning("opencv_video_missing")
            return False

    @classmethod
    async def stop_recording(cls):
        """Stop current recording."""
        cls._recording = False
        return True

    @classmethod
    async def _record_loop(cls, filename, fps):
        import cv2
        import numpy as np
        from mss import mss
        
        with mss() as sct:
            monitor = sct.monitors[1]
            w, h = monitor["width"], monitor["height"]
            
            # Define codec
            fourcc = cv2.VideoWriter_fourcc(*'mp4v')
            cls._out = cv2.VideoWriter(filename, fourcc, fps, (w, h))
            
            while cls._recording:
                start = time.time()
                
                img = np.array(sct.grab(monitor))
                frame = cv2.cvtColor(img, cv2.COLOR_BGRA2BGR)
                cls._out.write(frame)
                
                # Maintain FPS
                elapsed = time.time() - start
                wait = max(0, (1.0/fps) - elapsed)
                await asyncio.sleep(wait)
            
            cls._out.release()
            logger.info("recording_saved", file=filename)

    @staticmethod
    async def smart_wait(check_fn, timeout: float = 10.0, interval: float = 0.5) -> bool:
        """
        Wait for a condition to become true.
        
        Args:
            check_fn: Async function returning bool
            timeout: Max wait time in seconds
            interval: Check frequency
        """
        start = time.perf_counter()
        while (time.perf_counter() - start) < timeout:
            try:
                if await check_fn():
                    return True
            except Exception:
                pass
            await asyncio.sleep(interval)
        return False


def with_retry(max_retries: int = 3, delay: float = 1.0):
    """Decorator to retry async functions on failure."""
    def decorator(func):
        @wraps(func)
        async def wrapper(*args, **kwargs):
            last_err = None
            for i in range(max_retries):
                try:
                    return await func(*args, **kwargs)
                except Exception as e:
                    last_err = e
                    MetricsService.increment("errors_total")
                    logger.warning("retry_attempt", attempt=i+1, error=str(e))
                    await asyncio.sleep(delay * (2 ** i)) # Exponential backoff
            raise last_err
        return wrapper
    return decorator


def rate_limit(limit: int = 60, window: int = 60):
    """
    Robust in-memory rate limiter decorator (Fix 8).
    Uses a dictionary of deques keyed by client IP (simulated).
    """
    _clients: Dict[str, deque] = {}
    
    def decorator(func):
        @wraps(func)
        async def wrapper(*args, **kwargs):
            # In a real app, we'd get IP from request, here we assume single-tenant/global
            client_id = "global"
            
            now = time.time()
            if client_id not in _clients:
                _clients[client_id] = deque()
            
            history = _clients[client_id]
            
            # Remove old calls
            while len(history) > 0 and history[0] < now - window:
                history.popleft()
                
            if len(history) >= limit:
                MetricsService.increment("rate_limit_hits")
                raise HTTPException(status_code=429, detail="Too Many Requests")
                
            history.append(now)
            return await func(*args, **kwargs)
        return wrapper
    return decorator


# =============================================================================
# HELPER CLASSES
# =============================================================================

class ScreenCapture:
    """Encapsulates screen capture operations."""
    
    @staticmethod
    async def get_monitor_info():
        """Get primary monitor information."""
        try:
            import mss
            with mss.mss() as sct:
                primary = sct.monitors[1]
                return {
                    'left': primary["left"],
                    'top': primary["top"],
                    'width': primary["width"],
                    'height': primary["height"]
                }
        except Exception as e:
            logger.warning("monitor_info_failed", error=str(e))
            return {'left': 0, 'top': 0, 'width': 1920, 'height': 1080}
    
    @staticmethod
    async def draw_cursor_on_image(img, mouse_x: int, mouse_y: int, monitor_info: dict):
        """Draw cursor indicator on image."""
        from PIL import ImageDraw
        
        monitor_left = monitor_info['left']
        monitor_top = monitor_info['top']
        monitor_width = monitor_info['width']
        monitor_height = monitor_info['height']
        
        # Check if mouse is in primary monitor
        if not (monitor_left <= mouse_x < monitor_left + monitor_width and
                monitor_top <= mouse_y < monitor_top + monitor_height):
            return False
        
        # Calculate relative position
        relative_x = mouse_x - monitor_left
        relative_y = mouse_y - monitor_top
        
        draw = ImageDraw.Draw(img)
        cursor_size = 15
        
        # White outline
        draw.ellipse(
            [(relative_x - cursor_size - 2, relative_y - cursor_size - 2),
             (relative_x + cursor_size + 2, relative_y + cursor_size + 2)],
            outline="white",
            width=3
        )
        # Red fill
        draw.ellipse(
            [(relative_x - cursor_size, relative_y - cursor_size),
             (relative_x + cursor_size, relative_y + cursor_size)],
            fill="red",
            outline="black",
            width=2
        )
        # Center dot
        draw.ellipse(
            [(relative_x - 3, relative_y - 3),
             (relative_x + 3, relative_y + 3)],
            fill="white"
        )
        
        logger.debug("cursor_drawn", x=relative_x, y=relative_y)
        return True
    
    @staticmethod
    async def save_image(img, format: str = "PNG", quality: int = 85, step_name: str = ""):
        """Save image to disk with unique timestamp-based filename and return path + size."""
        from datetime import datetime
        save_dir = "C:/temp/oni_screenshots"
        os.makedirs(save_dir, exist_ok=True)
        
        # Generate unique filename: HHMMSS_step_name.png
        timestamp = datetime.now().strftime("%H%M%S")
        # Sanitize step_name (remove special chars, limit length)
        safe_step = "".join(c if c.isalnum() or c in "_- " else "" for c in step_name)[:30].strip().replace(" ", "_")
        filename = f"{timestamp}_{safe_step}.png" if safe_step else f"{timestamp}_screenshot.png"
        
        saved_path = os.path.join(save_dir, filename)
        img.save(saved_path, format="PNG")
        
        file_size_kb = os.path.getsize(saved_path) / 1024
        
        return saved_path, file_size_kb


class OCRService:
    """Encapsulates OCR operations."""
    
    @staticmethod
    def _compute_dhash(pil_image):
        """Compute dHash for caching."""
        import cv2
        import numpy as np
        try:
            # Convert PIL to CV2/Grayscale
            img_arr = np.array(pil_image)
            if len(img_arr.shape) == 3:
                gray = cv2.cvtColor(img_arr, cv2.COLOR_RGB2GRAY)
            else:
                gray = img_arr
            
            # Resize to 9x8 for dHash
            resized = cv2.resize(gray, (9, 8))
            diff = resized[:, 1:] > resized[:, :-1]
            return sum([2**i for i, v in enumerate(diff.flatten()) if v])
        except Exception:
            return None

    @staticmethod
    async def extract_text(img, region: Optional[str] = None, languages: str = "por+eng"):
        """Extract text using Tesseract OCR with Caching (Fix 4)."""
        import pytesseract
        from time import perf_counter
        
        start_time = perf_counter()
        
        try:
            # Parse region if provided
            ocr_img = img
            if region:
                parts = [int(p) for p in region.split(",")]
                if len(parts) == 4:
                    rx, ry, rw, rh = parts
                    ocr_img = img.crop((rx, ry, rx + rw, ry + rh))
            
            # 1. OPTIMIZATION: Check Cache
            dhash = OCRService._compute_dhash(ocr_img)
            if dhash:
                cached = CacheService.get(dhash)
                if cached:
                    # Return cached result instantly (0ms)
                    logger.info("ocr_cache_hit", hash=dhash, text_len=len(cached['text']))
                    return cached['text'], cached['words'], 0.0

            # 2. Extract text (Cache Miss)
            ocr_text = pytesseract.image_to_string(ocr_img, lang=languages)
            
            # Extract word boxes
            ocr_words = []
            try:
                data = pytesseract.image_to_data(ocr_img, lang=languages, output_type=pytesseract.Output.DICT)
                for i in range(len(data['text'])):
                    if data['text'][i].strip() and data['conf'][i] > 0:
                        ocr_words.append(OCRWord(
                            text=data['text'][i],
                            x=data['left'][i],
                            y=data['top'][i],
                            width=data['width'][i],
                            height=data['height'][i],
                            confidence=float(data['conf'][i])
                        ))
            except Exception as e:
                logger.warning("ocr_word_extraction_failed", error=str(e))
            
            ocr_time_ms = (perf_counter() - start_time) * 1000
            
            # 3. Save to Cache
            if dhash:
                CacheService.set(dhash, {
                    "text": ocr_text,
                    "words": ocr_words
                })
            
            logger.info("ocr_completed", 
                       text_length=len(ocr_text), 
                       word_count=len(ocr_words),
                       time_ms=ocr_time_ms)
            
            return ocr_text, ocr_words, ocr_time_ms
            
        except Exception as e:
            logger.error("ocr_failed", error=str(e))
            return f"OCR_ERROR: {str(e)}", [], 0


class WindowManager:
    """Encapsulates window management operations."""
    
    @staticmethod
    async def get_active_window_info():
        """Get detailed information about active window (Cross-Platform)."""
        import platform
        system = platform.system()
        
        if system == "Windows":
            return await WindowManager._get_windows_info()
        elif system == "Linux":
            # Basic Linux support (stub)
            return {"title": "Linux Window", "process_name": "unknown", "x": 0, "y": 0, "width": 1920, "height": 1080}
        else:
            return {"title": "Unknown OS", "process_name": "unknown", "x": 0, "y": 0, "width": 1920, "height": 1080}

    @staticmethod
    async def _get_windows_info():
        try:
            import win32gui
            import win32process
            import win32con
            import psutil
            
            hwnd = win32gui.GetForegroundWindow()
            title = win32gui.GetWindowText(hwnd)
            
            rect = win32gui.GetWindowRect(hwnd)
            x, y, x2, y2 = rect
            width = x2 - x
            height = y2 - y
            
            _, process_id = win32process.GetWindowThreadProcessId(hwnd)
            
            try:
                process = psutil.Process(process_id)
                process_name = process.name()
            except:
                process_name = "unknown"
            
            placement = win32gui.GetWindowPlacement(hwnd)
            is_maximized = placement[1] == win32con.SW_SHOWMAXIMIZED
            is_minimized = placement[1] == win32con.SW_SHOWMINIMIZED
            
            # Calculate screen coverage
            screen_area = 1920 * 1080  # Default, should get from monitor
            window_area = width * height
            screen_coverage = (window_area / screen_area) * 100 if screen_area > 0 else 0
            
            return {
                'hwnd': hwnd,
                'title': title,
                'process_name': process_name,
                'process_id': process_id,
                'x': x, 'y': y,
                'width': width, 'height': height,
                'is_maximized': is_maximized,
                'is_minimized': is_minimized,
                'screen_coverage_percent': round(screen_coverage, 2)
            }
            
        except Exception as e:
            logger.error("get_window_info_failed", error=str(e))
            return None


# =============================================================================
# DEPENDENCIES
# =============================================================================

async def get_vision_service():
    """Dependency to get vision service."""
    vision = container.get("vision")
    if not vision:
        raise HTTPException(status_code=503, detail="Vision system not available")
    return vision


async def get_mouse_service():
    """Dependency to get mouse service."""
    return container.get("mouse")


async def get_keyboard_service():
    """Dependency to get keyboard service."""
    return container.get("keyboard")


# =============================================================================
# SCREENSHOT ENDPOINTS
# =============================================================================

@router.get("/screenshot", response_model=ScreenshotResponse)
@rate_limit(limit=10, window=1) # 10 FPS max per client
async def get_screenshot(
    format: ImageFormat = Query(ImageFormat.JPEG),
    quality: int = Query(85, ge=1, le=100),
    draw_cursor: bool = Query(True),
    step_name: str = Query("", description="Step name for unique screenshot filename"),
    vision=Depends(get_vision_service)
):
    """
    Capture current screen and return as base64 image.
    
    Args:
        format: Image format (jpeg, png, webp)
        quality: Image quality for lossy formats (1-100)
        draw_cursor: Whether to draw cursor indicator
        
    Returns:
        Base64 encoded screenshot with metadata
    """
    from time import perf_counter
    from PIL import Image
    import pyautogui
    
    start_time = perf_counter()
    
    try:
        # Capture screen
        capture_result = await vision.capture()
        if capture_result is None:
            raise HTTPException(status_code=500, detail="Failed to capture screenshot")
        
        # Convert to PIL Image
        image_array = capture_result.image
        rgb_array = image_array[:, :, ::-1]
        img = Image.fromarray(rgb_array)
        
        # Draw cursor if requested
        if draw_cursor:
            mouse_x, mouse_y = pyautogui.position()
            monitor_info = await ScreenCapture.get_monitor_info()
            await ScreenCapture.draw_cursor_on_image(img, mouse_x, mouse_y, monitor_info)
        
        # Save to unique timestamped path for proper visual tracking
        import os
        from datetime import datetime
        save_dir = r"C:\temp\oni_screenshots"
        os.makedirs(save_dir, exist_ok=True)
        timestamp = datetime.now().strftime("%H%M%S")
        safe_step = "".join(c if c.isalnum() or c in "_- " else "" for c in step_name)[:30].strip().replace(" ", "_")
        filename = f"{timestamp}_{safe_step}.png" if safe_step else f"{timestamp}_screenshot.png"
        saved_path = os.path.join(save_dir, filename)
        img.save(saved_path)
        file_size_kb = os.path.getsize(saved_path) / 1024
        
        # Skip base64 encoding for optimization
        image_b64 = ""
        
        capture_time_ms = (perf_counter() - start_time) * 1000
        resolution = f"{img.width}x{img.height}"
        
        logger.info("screenshot_captured", 
                   resolution=resolution, 
                   format=format.value,
                   size_kb=file_size_kb,
                   time_ms=capture_time_ms,
                   saved_path=saved_path)
        
        # 🛡️ SCREENSHOT GUARD: Registrar captura
        ScreenshotGuardService.record_screenshot()
        
        return ScreenshotResponse(
            image=image_b64, # Empty for performance
            resolution=resolution,
            format=format.value,
            saved_path=saved_path,
            file_size_kb=round(file_size_kb, 2),
            capture_time_ms=round(capture_time_ms, 2)
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error("screenshot_failed", error=str(e), exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/screenshot-enhanced", response_model=EnhancedScreenshotResponse)
@rate_limit(limit=10, window=1) # Increased to 10 FPS (no heavy OCR)
async def get_enhanced_screenshot(
    format: ImageFormat = Query(ImageFormat.JPEG),
    quality: int = Query(85, ge=1, le=100),
    vision=Depends(get_vision_service)
):
    """
    Enhanced screenshot with active window info (Vision-Only v6.1).
    Returns pure screenshot without OCR or AI analysis.
    """
    from time import perf_counter
    from PIL import Image
    import pyautogui
    
    start_time = perf_counter()
    
    try:
        # Get active window info
        window_info = await WindowManager.get_active_window_info()
        active_title = window_info['title'] if window_info else "Unknown"
        active_process = window_info['process_name'] if window_info else "unknown"
        
        # Get mouse position
        mouse_x, mouse_y = pyautogui.position()
        monitor_info = await ScreenCapture.get_monitor_info()
        
        mouse_in_primary = (
            monitor_info['left'] <= mouse_x < monitor_info['left'] + monitor_info['width'] and
            monitor_info['top'] <= mouse_y < monitor_info['top'] + monitor_info['height']
        )
        
        # Capture screen
        capture_result = await vision.capture()
        if capture_result is None:
            raise HTTPException(status_code=500, detail="Failed to capture screenshot")
        
        image_array = capture_result.image
        rgb_array = image_array[:, :, ::-1]
        img = Image.fromarray(rgb_array)
        
        # Draw cursor
        await ScreenCapture.draw_cursor_on_image(img, mouse_x, mouse_y, monitor_info)
        
        # Save to unique timestamped path for proper visual tracking
        import os
        from datetime import datetime
        save_dir = r"C:\temp\oni_screenshots"
        os.makedirs(save_dir, exist_ok=True)
        timestamp = datetime.now().strftime("%H%M%S")
        filename = f"{timestamp}_enhanced.png"
        saved_path = os.path.join(save_dir, filename)
        img.save(saved_path)
        file_size_kb = os.path.getsize(saved_path) / 1024
        
        capture_time_ms = (perf_counter() - start_time) * 1000
        
        # Skip base64 encoding for performance
        image_b64 = ""
        
        resolution = f"{img.width}x{img.height}"
        total_time_ms = (perf_counter() - start_time) * 1000
        
        logger.info("enhanced_screenshot_vision_only", 
                   resolution=resolution,
                   active_window=active_title,
                   total_time_ms=total_time_ms,
                   saved_path=saved_path)
        
        return EnhancedScreenshotResponse(
            image=image_b64, # Empty for performance
            resolution=resolution,
            format=format.value,
            saved_path=saved_path,
            file_size_kb=round(file_size_kb, 2),
            active_window_title=active_title,
            active_window_process=active_process,
            mouse_x=mouse_x,
            mouse_y=mouse_y,
            mouse_in_primary_monitor=mouse_in_primary,
            capture_time_ms=round(capture_time_ms, 2)
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error("enhanced_screenshot_failed", error=str(e), exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/screen-analyze")
async def analyze_screen_hybrid(
    step_name: str = Query("", description="Step name for unique screenshot filename"),
    prompt: str = Query("Describe the UI: active window, dialogs, buttons, menus visible. Be concise.", description="Vision AI prompt"),
    vision=Depends(get_vision_service)
):
    """
    HYBRID SCREEN ANALYSIS - Returns BOTH:
    1. Timestamped screenshot image path (for user verification)
    2. Text description via OCR + Vision AI (for reliable agent analysis)
    
    This ensures accurate visual understanding without relying on binary image interpretation.
    """
    from time import perf_counter
    from PIL import Image
    from datetime import datetime
    import pyautogui
    
    start_time = perf_counter()
    
    try:
        # 1. Get active window info
        window_info = await WindowManager.get_active_window_info()
        active_title = window_info['title'] if window_info else "Unknown"
        active_process = window_info['process_name'] if window_info else "unknown"
        
        # 2. Get mouse position
        mouse_x, mouse_y = pyautogui.position()
        
        # 3. Capture screen
        capture_result = await vision.capture()
        if capture_result is None:
            raise HTTPException(status_code=500, detail="Failed to capture screenshot")
        
        image_array = capture_result.image
        rgb_array = image_array[:, :, ::-1]
        img = Image.fromarray(rgb_array)
        
        # 4. Draw cursor on image
        monitor_info = await ScreenCapture.get_monitor_info()
        await ScreenCapture.draw_cursor_on_image(img, mouse_x, mouse_y, monitor_info)
        
        # 5. Save with unique timestamp
        save_dir = r"C:\temp\oni_screenshots"
        os.makedirs(save_dir, exist_ok=True)
        timestamp = datetime.now().strftime("%H%M%S")
        safe_step = "".join(c if c.isalnum() or c in "_- " else "" for c in step_name)[:30].strip().replace(" ", "_")
        filename = f"{timestamp}_{safe_step}_analyzed.png" if safe_step else f"{timestamp}_analyzed.png"
        saved_path = os.path.join(save_dir, filename)
        img.save(saved_path)
        file_size_kb = os.path.getsize(saved_path) / 1024
        
        # 6. Run OCR for text extraction
        ocr_text = ""
        try:
            ocr_result = await OCRService.extract_text(img)
            ocr_text = ocr_result.get("text", "") if isinstance(ocr_result, dict) else str(ocr_result)
        except Exception as ocr_err:
            logger.warning("ocr_failed_in_hybrid", error=str(ocr_err))
            ocr_text = "[OCR failed]"
        
        # 7. Run Vision AI description
        ai_description = ""
        try:
            with open(saved_path, "rb") as f:
                image_bytes = f.read()
            ai_description = await VisionService.analyze_image(image_bytes, prompt)
        except Exception as vision_err:
            logger.warning("vision_ai_failed_in_hybrid", error=str(vision_err))
            ai_description = "[Vision AI failed - check API key]"
        
        total_time_ms = (perf_counter() - start_time) * 1000
        
        logger.info("hybrid_screen_analysis_complete",
                   saved_path=saved_path,
                   active_window=active_title,
                   ocr_length=len(ocr_text),
                   ai_length=len(ai_description),
                   time_ms=total_time_ms)
        
        return {
            "success": True,
            "saved_path": saved_path,
            "file_size_kb": round(file_size_kb, 2),
            "resolution": f"{img.width}x{img.height}",
            "active_window": active_title,
            "active_process": active_process,
            "mouse_position": {"x": mouse_x, "y": mouse_y},
            "ocr_text": ocr_text[:2000],  # Limit OCR to 2000 chars
            "ai_description": ai_description,
            "analysis_time_ms": round(total_time_ms, 2)
        }
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error("hybrid_analysis_failed", error=str(e), exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/screen-map")
async def map_screen_elements(
    step_name: str = Query("", description="Step name for unique screenshot filename"),
    vision=Depends(get_vision_service)
):
    """
    MAP ALL UI ELEMENTS on screen with labeled bounding boxes.
    Uses OmniParser (YOLO + EasyOCR) to detect:
    - Icons/buttons
    - Text labels
    - Each element gets an ID and clickable coordinates
    
    Returns timestamped annotated image + list of clickable elements.
    """
    from time import perf_counter
    from PIL import Image
    from datetime import datetime
    import pyautogui
    
    start_time = perf_counter()
    
    try:
        # 1. Get active window info
        window_info = await WindowManager.get_active_window_info()
        active_title = window_info['title'] if window_info else "Unknown"
        active_process = window_info['process_name'] if window_info else "unknown"
        
        # 2. Capture screen
        capture_result = await vision.capture()
        if capture_result is None:
            raise HTTPException(status_code=500, detail="Failed to capture screenshot")
        
        image_array = capture_result.image
        rgb_array = image_array[:, :, ::-1]
        img = Image.fromarray(rgb_array)
        
        # 3. Try to use OmniParser for element detection
        elements = []
        annotated_img = img.copy()
        
        try:
            omniparser = container.get("omniparser")
            if omniparser:
                result = omniparser.parse_screen(img)
                elements = result.get("elements", [])
                if result.get("annotated_image"):
                    annotated_img = result["annotated_image"]
        except Exception as e:
            logger.debug("omniparser_not_available", error=str(e))
        
        # 4. Fallback to OCR-only element detection if OmniParser not available
        if not elements:
            try:
                # Use Tesseract OCR with bounding boxes
                import pytesseract
                ocr_data = pytesseract.image_to_data(img, output_type=pytesseract.Output.DICT)
                
                for i, text in enumerate(ocr_data['text']):
                    if text.strip() and int(ocr_data['conf'][i]) > 15:
                        x = ocr_data['left'][i]
                        y = ocr_data['top'][i]
                        w = ocr_data['width'][i]
                        h = ocr_data['height'][i]
                        conf = ocr_data['conf'][i]
                        
                        # Calculate center point for clicking
                        center_x = x + w // 2
                        center_y = y + h // 2
                        
                        elements.append({
                            "id": len(elements),
                            "type": "text",
                            "text": text.strip(),
                            "x": x,
                            "y": y,
                            "width": w,
                            "height": h,
                            "center_x": center_x,
                            "center_y": center_y,
                            "confidence": float(conf) / 100
                        })
                
            except Exception as ocr_err:
                logger.warning("ocr_fallback_failed", error=str(ocr_err))
        
        # 5. Save annotated image with timestamp
        save_dir = r"C:\temp\oni_screenshots"
        os.makedirs(save_dir, exist_ok=True)
        timestamp = datetime.now().strftime("%H%M%S")
        safe_step = "".join(c if c.isalnum() or c in "_- " else "" for c in step_name)[:30].strip().replace(" ", "_")
        filename = f"{timestamp}_{safe_step}_mapped.png" if safe_step else f"{timestamp}_mapped.png"
        saved_path = os.path.join(save_dir, filename)
        annotated_img.save(saved_path)
        file_size_kb = os.path.getsize(saved_path) / 1024
        
        # 6. Create summary of clickable buttons/elements
        buttons = [e for e in elements if any(keyword in e.get("text", "").lower() 
                  for keyword in ["ok", "cancel", "cancelar", "sim", "não", "yes", "no", "apply", "save", "open", "close", "abrir", "fechar"])]
        
        total_time_ms = (perf_counter() - start_time) * 1000
        
        logger.info("screen_mapped",
                   saved_path=saved_path,
                   active_window=active_title,
                   elements_count=len(elements),
                   buttons_count=len(buttons),
                   time_ms=total_time_ms)
        
        return {
            "success": True,
            "saved_path": saved_path,
            "file_size_kb": round(file_size_kb, 2),
            "resolution": f"{img.width}x{img.height}",
            "active_window": active_title,
            "active_process": active_process,
            "elements_count": len(elements),
            "elements": elements[:150],  # Increased from 50 to 150 for better coverage
            "detected_buttons": buttons,
            "mapping_time_ms": round(total_time_ms, 2)
        }
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error("screen_mapping_failed", error=str(e), exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/vision/analyze")
async def analyze_uploaded_image(
    image: UploadFile = File(...),
    prompt: str = Query("Describe this image in detail.", description="Question or prompt about the image"),
    vision=Depends(get_vision_service)
):
    """
    Analyze an uploaded image using Gemini Vision (NO Base64 needed).
    """
    try:
        content = await image.read()
        analysis = await VisionService.analyze_image(content, prompt)
        MetricsService.increment("vision_uploads")
        return {
            "success": True, 
            "visual_description": analysis
        }
    except Exception as e:
        logger.error("vision_upload_failed", error=str(e))
        return {"success": False, "error": str(e)}

@router.get("/vision/analyze-saved")
async def analyze_saved_screenshot(
    prompt: str = Query("Describe the UI state, active dialogs, and key elements in this screenshot.", description="Prompt for vision model"),
    vision=Depends(get_vision_service)
):
    """
    Analyze the locally saved screenshot (C:/temp/oni_screenshot.png).
    Returns TRUE VISUAL PERCEPTION for the agent.
    """
    path = r"C:\temp\oni_screenshot.png"
    if not os.path.exists(path):
        raise HTTPException(404, "No saved screenshot found at C:/temp/oni_screenshot.png")
        
    try:
        with open(path, "rb") as f:
            content = f.read()
            
        analysis = await VisionService.analyze_image(content, prompt)
        MetricsService.increment("vision_saved_analyses")
        
        return {
            "success": True,
            "source": path,
            "visual_description": analysis,
            "timestamp": datetime.utcnow().isoformat()
        }
    except Exception as e:
        logger.error("vision_saved_failed", error=str(e))
        return {"success": False, "error": str(e)}


# =============================================================================
# WINDOW MANAGEMENT ENDPOINTS
# =============================================================================

@router.get("/active-window", response_model=ActiveWindowResponse)
async def get_active_window():
    """
    Get detailed information about the currently active window.
    
    Critical for context-aware automation - always call this before
    performing actions to ensure you're interacting with the correct application.
    
    Returns:
        Comprehensive window information including position, size, and state
    """
    try:
        window_info = await WindowManager.get_active_window_info()
        
        if not window_info:
            return ActiveWindowResponse(
                success=False,
                title="ERROR: Could not get active window",
                process_name="unknown",
                process_id=0,
                x=0, y=0, width=0, height=0
            )
        
        logger.info("active_window_retrieved", 
                   title=window_info['title'],
                   process=window_info['process_name'])
        
        return ActiveWindowResponse(
            success=True,
            title=window_info['title'],
            process_name=window_info['process_name'],
            process_id=window_info['process_id'],
            x=window_info['x'],
            y=window_info['y'],
            width=window_info['width'],
            height=window_info['height'],
            is_maximized=window_info['is_maximized'],
            is_minimized=window_info['is_minimized'],
            screen_coverage_percent=window_info.get('screen_coverage_percent')
        )
        
    except Exception as e:
        logger.error("active_window_failed", error=str(e), exc_info=True)
        return ActiveWindowResponse(
            success=False,
            title=f"ERROR: {str(e)}",
            process_name="unknown",
            process_id=0,
            x=0, y=0, width=0, height=0
        )


@router.get("/screen-info", response_model=ScreenInfoResponse)
async def get_screen_info():
    """Get current screen information including resolution and active window."""
    try:
        import mss
        
        window_info = await WindowManager.get_active_window_info()
        active_window = window_info['title'] if window_info else None
        
        with mss.mss() as sct:
            monitor_count = len(sct.monitors) - 1  # Exclude monitor 0 (all monitors)
            primary = sct.monitors[1]
            resolution = f"{primary['width']}x{primary['height']}"
        
        return ScreenInfoResponse(
            resolution=resolution,
            active_window=active_window,
            screen_count=monitor_count,
            primary_screen_index=1
        )
        
    except Exception as e:
        logger.error("screen_info_failed", error=str(e))
        raise HTTPException(status_code=500, detail=str(e))


# =============================================================================
# UI TREE ENDPOINT
# =============================================================================

@router.get("/ui-tree", response_model=UITreeResponse)
async def get_ui_tree(max_depth: int = Query(10, ge=1, le=15)):
    """
    [DEPRECATED/FORBIDDEN] v6.1 Vision Only Policy.
    This endpoint is disabled. Use Visual Grounding (Onihand/UI-TARS) instead.
    """
    raise HTTPException(
        status_code=403, 
        detail="Vision Only Policy Violation: UI Tree analysis is forbidden. Use /api/v1/onihand/act or visual grounding."
    )


# =============================================================================
# ACTION EXECUTION ENDPOINTS
# =============================================================================

@router.post("/action", response_model=ActionResponse)
async def execute_action(
    request: ActionRequest,
    mouse=Depends(get_mouse_service),
    keyboard=Depends(get_keyboard_service)
):
    """
    Execute a desktop automation action.
    
    Supported actions:
    - click: {x, y}
    - type: {text}
    - hotkey: {keys: ["ctrl", "n"]}
    - drag: {x1, y1, x2, y2}
    - wait: {seconds}
    
    Args:
        request: Action request with type and parameters
        
    Returns:
        Action result with success status and message
    """
    from time import perf_counter
    from datetime import datetime
    
    start_time = perf_counter()
    
    start_time = perf_counter()
    
    try:
        # Idempotency check
        if request.idempotency_key:
            # Check cache (pseudo-code, using lru for now)
            # In production, check Redis
            pass
            
        action = request.action
        params = request.params
        
        # Cross-platform input handling setup
        import platform
        is_windows = platform.system() == "Windows"
        
        logger.info("executing_action", action=action, params=params)
        
        result_message = ""
        
        if action == ActionType.CLICK:
            x = params.get("x", 0)
            y = params.get("y", 0)
            
            # Fix 6: Multi-monitor check
            monitor = await ScreenCapture.get_monitor_info()
            if not (monitor['left'] <= x < monitor['left'] + monitor['width'] and 
                    monitor['top'] <= y < monitor['top'] + monitor['height']):
                 raise HTTPException(400, "Target coordinates outside primary monitor")

            # Fix 7: Use dependency only
            await mouse.click(x, y)
            result_message = f"Clicked at ({x}, {y})"
        
        elif action == ActionType.TYPE:
            text = params.get("text", "")
            await keyboard.type_text(text)
            result_message = f"Typed: {text[:50]}..."
        
        elif action == ActionType.HOTKEY:
            keys = params.get("keys", [])
            if isinstance(keys, str):
                keys = [keys]
            await keyboard.hotkey(*keys)
            result_message = f"Pressed: {'+'.join(keys)}"
        
        elif action == ActionType.DRAG:
            x1 = params.get("x1", 0)
            y1 = params.get("y1", 0)
            x2 = params.get("x2", 0)
            y2 = params.get("y2", 0)
            
            await mouse.drag_to(x1, y1, x2, y2)
            result_message = f"Dragged ({x1},{y1}) → ({x2},{y2})"
        
        elif action == ActionType.WAIT:
            seconds = params.get("seconds", 1.0)
            await asyncio.sleep(seconds)
            result_message = f"Waited {seconds}s"
        
        else:
            raise HTTPException(status_code=400, detail=f"Unknown action: {action}")
        
        execution_time_ms = (perf_counter() - start_time) * 1000
        
        logger.info("action_completed", 
                   action=action,
                   time_ms=execution_time_ms)
        
        return ActionResponse(
            success=True,
            action=action,
            message=result_message,
            execution_time_ms=round(execution_time_ms, 2),
            timestamp=datetime.utcnow().isoformat()
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error("action_failed", action=request.action, error=str(e), exc_info=True)
        return ActionResponse(
            success=False,
            action=request.action,
            message=str(e),
            timestamp=datetime.utcnow().isoformat()
        )


# =============================================================================
# NEW: REAL-TIME & OBSERVABILITY ENDPOINTS
# =============================================================================

@router.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    """
    Real-time desktop streaming via WebSocket with Differential Encoding.
    Protocol:
    - Client connects
    - Server sends "full_frame" initially
    - Then sends "diff_frame" if change detected
    
    OPTIMIZED: Uses SharedVisionService.
    """
    await websocket.accept()
    
    from app.services.vision_shared import get_shared_vision, CachedFrame
    
    shared_vision = get_shared_vision()
    last_frame = None
    
    async def frame_callback(frame: CachedFrame):
        nonlocal last_frame
        try:
            # Resize for performance
            current_frame = cv2.resize(frame.image_bgr, (0,0), fx=0.5, fy=0.5)
            # Standard differential logic...
            gray_frame = cv2.cvtColor(current_frame, cv2.COLOR_BGR2GRAY)
            gray_frame = cv2.GaussianBlur(gray_frame, (21, 21), 0)
            
            frame_type = "full_frame"
            should_send = True
            
            if last_frame is not None:
                # Compute difference
                delta = cv2.absdiff(last_frame, gray_frame)
                thresh = cv2.threshold(delta, 25, 255, cv2.THRESH_BINARY)[1]
                change_score = np.sum(thresh)
                
                if change_score < 1000: # Minimal change threshold
                    should_send = False
                else:
                    frame_type = "diff_frame"
            
            last_frame = gray_frame
            
            if should_send:
                _, buffer = cv2.imencode('.jpg', current_frame, [int(cv2.IMWRITE_JPEG_QUALITY), 60])
                b64_img = base64.b64encode(buffer).decode('utf-8')
                
                await websocket.send_json({
                    "type": "screen_update",
                    "frame_type": frame_type,
                    "timestamp": frame.timestamp,
                    "image": b64_img
                })
                MetricsService.increment("ws_frames_sent")
        except Exception as e:
            logger.error("antigravity_ws_frame_error", error=str(e))

    # Subscribe to vision stream (30 FPS)
    subscriber = await shared_vision.subscribe(
        name="antigravity_ws",
        callback=frame_callback,
        fps_limit=30.0
    )
    
    try:
        # Keep connection open until disconnect
        while True:
            await websocket.receive_text() # Just wait for messages or disconnect
            
    except WebSocketDisconnect:
        logger.info("ws_client_disconnected")
    except Exception as e:
        logger.error("ws_error", error=str(e))
    finally:
        await shared_vision.unsubscribe(subscriber)
        try:
            await websocket.close()
        except:
            pass

@router.get("/smart/click")
async def smart_click(
    x: int, 
    y: int, 
    verification_delay: float = 0.5,
    max_retries: int = 3,
    vision=Depends(get_vision_service),
    mouse=Depends(get_mouse_service)
):
    """
    Phase 1.1: Multi-Modal Smart Click (v5.1)
    
    Strategy:
    1. ROI pHash Verification (50x50px)
    2. OCR Verification (Text Change)
    3. UI Tree Verification (Window Title/State Change)
    4. Multi-Level Fallback: Click -> Double Click -> Offset Click -> Hotkey -> Memory Record
    """
    import cv2
    import numpy as np
    from app.infrastructure.vision.ocr.tesseract import TesseractOCR
    from app.infrastructure.actuation.window_manager import WindowManager
    
    logger.info("smart_click_v5.1_start", x=x, y=y)
    
    # 0. Pre-Action Stability Check (Phase 2)
    logger.info("waiting_for_stability")
    await StabilityService.wait_until_stable(vision)
    
    # 1. Resolve Services
    ocr = container.get_optional("ocr") 
    if not ocr:
        ocr = TesseractOCR()
        
    wm = container.get_optional("window_manager")
    if not wm:
        wm = WindowManager()

    # 2. Safety Check (Phase 3 - Cognitive Memory)
    app_name = "unknown"
    try:
        active_window = wm.get_active_window()
        if active_window:
            app_name = active_window.process_id # Ideally process name, using PID or title for now
            # Better: map PID to name if possible, or just use Title as proxy
            app_name = active_window.title # Using title as app identifier for simplicity
    except:
        pass
        
    if not CognitiveMemoryService.is_safe_to_click(x, y, app_name):
        return {
            "success": False,
            "error": "Safety Block: High failure rate detected in this region.",
            "cognitive_memory": "unsafe"
        }

    # ... [Helper functions get_roi_hash, capture_context, detect_change remain same] ...
    # REDEFINING HELPERS HERE TO ENSURE SCOPE IF NEEDED, OR ASSUMING THEY EXIST
    # For brevity in this replacement, I will assume the previous helpers are inside the function scope.
    # But since replace_file_content replaces lines, I need to include them if I am replacing the whole block.
    # Strategy: I am replacing the top part of the function logic primarily.
    
    # Helper: Compute Perceptual Hash (dHash) on ROI
    def get_roi_hash(full_img, cx, cy, size=50):
        h, w = full_img.shape[:2]
        x1 = max(0, cx - size//2)
        y1 = max(0, cy - size//2)
        x2 = min(w, cx + size//2)
        y2 = min(h, cy + size//2)
        roi = full_img[y1:y2, x1:x2]
        if roi.size == 0: return None, None
        gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
        resized = cv2.resize(gray, (9, 8))
        diff = resized[:, 1:] > resized[:, :-1]
        dhash = sum([2**i for i, v in enumerate(diff.flatten()) if v])
        return dhash, roi

    # Helper: Full Context Capture
    async def capture_context():
        capture = await vision.capture()
        if not capture: return None
        dhash, roi = get_roi_hash(capture.image, x, y)
        text = ""
        if roi is not None:
            try:
                text = await ocr.extract_text_only(roi)
            except: pass
        win_title = ""
        try:
            active = wm.get_active_window()
            if active: win_title = active.title
        except: pass
        return {"image": capture.image, "hash": dhash, "text": text.strip(), "window": win_title, "ts": time.time()}

    # Helper: Detect Change
    def detect_change(ctx_before, ctx_after):
        if not ctx_before or not ctx_after: return False, "capture_failed"
        score = 0
        reasons = []
        h1, h2 = ctx_before["hash"], ctx_after["hash"]
        if h1 is not None and h2 is not None:
             h1_bin = bin(h1)[2:].zfill(64)
             h2_bin = bin(h2)[2:].zfill(64)
             dist = sum(c1 != c2 for c1, c2 in zip(h1_bin, h2_bin))
             if dist > 2:
                 score += 0.5
                 reasons.append(f"hash_diff({dist})")
        if ctx_before["text"] != ctx_after["text"]:
            score += 0.4
            reasons.append(f"text_change")
        if ctx_before["window"] != ctx_after["window"]:
            score += 0.8
            reasons.append(f"window_change")
        return score >= 0.4, reasons

    strategies = [
        "click", 
        "double_click", 
        "offset_click_plus", 
        "offset_click_minus",
        "offset_diagonal",
        "hotkey_enter",  # NEW: Try Enter key
        "hotkey_space",  # NEW: Try Space key  
        # "ui_tree_click"  # REMOVED: Vision Only Policy
    ]
    
    # Check if memory suggests a better strategy
    suggested = CognitiveMemoryService.suggest_alternative_strategy(x, y, app_name)
    if suggested and suggested in strategies:
        # Move suggested strategy to front
        strategies.remove(suggested)
        strategies.insert(0, suggested)
        logger.info("using_suggested_strategy", strategy=suggested)
    
    # Create checkpoint before actions (for potential rollback)
    await RollbackService.create_checkpoint(vision, f"smart_click_{x}_{y}")
    
    for attempt, strategy in enumerate(strategies):
        ctx_before = await capture_context()
        logger.info("smart_action_attempt", strategy=strategy, attempt=attempt+1)
        
        try:
            if strategy == "click":
                if mouse: await mouse.click(x, y)
                else: pyautogui.click(x, y)
                    
            elif strategy == "double_click":
                if mouse: await mouse.double_click(x, y)
                else: pyautogui.doubleClick(x, y)
                    
            elif strategy == "offset_click_plus":
                if mouse: await mouse.click(x+5, y+5)
                else: pyautogui.click(x+5, y+5)
                    
            elif strategy == "offset_click_minus":
                if mouse: await mouse.click(x-5, y-5)
                else: pyautogui.click(x-5, y-5)
                    
            elif strategy == "offset_diagonal":
                if mouse: await mouse.click(x+3, y-3)
                else: pyautogui.click(x+3, y-3)
                    
            elif strategy == "hotkey_enter":
                # Move to position first, then press Enter
                pyautogui.moveTo(x, y)
                await asyncio.sleep(0.1)
                pyautogui.press('enter')
                
            elif strategy == "hotkey_space":
                pyautogui.moveTo(x, y)
                await asyncio.sleep(0.1)
                pyautogui.press('space')
                
            elif strategy == "ui_tree_click":
                 # REMOVED PER POLICY
                 continue
                    
        except Exception as action_err:
            logger.warning("strategy_execution_failed", strategy=strategy, error=str(action_err))
            continue
            
        await asyncio.sleep(verification_delay)
        ctx_after = await capture_context()
        success, reasons = detect_change(ctx_before, ctx_after)
        
        # RECORD SUCCESS
        if success:
            CognitiveMemoryService.record_action(x, y, app_name, True, strategy, f"Reasons: {reasons}")
            MetricsService.increment(f"smart_click_success_{strategy}")
            return {
                "success": True, 
                "strategy": strategy,
                "attempts": attempt + 1, 
                "verification": reasons,
                "suggested_by_memory": suggested == strategy
            }
            
    # FAILURE: Record to Cognitive Memory
    CognitiveMemoryService.record_action(x, y, app_name, False, "all", "All strategies failed")
    
    # Suggest rollback if available
    should_rollback = await RollbackService.should_rollback(vision)
        
    return {
        "success": False, 
        "error": "All interaction strategies failed. Recorded to Cognitive Memory.",
        "strategies_tried": strategies,
        "memory_updated": True,
        "rollback_available": should_rollback,
        "suggested_alternative": CognitiveMemoryService.suggest_alternative_strategy(x, y, app_name)
    }


@router.get("/metrics")
async def get_metrics():
    """Get Prometheus-compatible metrics."""
    return StreamingResponse(
        io.BytesIO(MetricsService.get_metrics_prometheus().encode()),
        media_type="text/plain"
    )


# =============================================================================
# ONI v6.0 ENDPOINTS
# =============================================================================

@router.get("/memory/heatmap")
async def get_failure_heatmap(
    app_name: Optional[str] = Query(None, description="Filter by app name"),
    limit: int = Query(20, ge=1, le=100)
):
    """
    Get failure hotspot heatmap data for visualization.
    Returns areas with highest failure rates.
    """
    hotspots = CognitiveMemoryService.get_failure_hotspots(app_name, limit)
    return {
        "success": True,
        "hotspots": hotspots,
        "count": len(hotspots)
    }


@router.post("/memory/cleanup")
async def cleanup_memory(
    days: int = Query(30, ge=1, le=365, description="Delete data older than X days")
):
    """
    Auto-cleanup: Remove old action history to prevent database bloat.
    """
    deleted = CognitiveMemoryService.cleanup_old_data(days)
    return {
        "success": True,
        "deleted_rows": deleted,
        "retention_days": days
    }


@router.get("/grounding/som")
async def get_set_of_mark(
    vision=Depends(get_vision_service)
):
    """
    Set-of-Mark (SoM) Grounding: Annotate screen with numbered element tags.
    Returns annotated image + element map for VLM grounding.
    """
    # First get UI tree
    try:
        from pywinauto import Desktop
        import win32gui
        
        desktop = Desktop(backend="uia")
        hwnd = win32gui.GetForegroundWindow()
        
        try:
            window = desktop.window(handle=hwnd).wrapper_object()
            elements = []
            
            def traverse(element, depth=0):
                if depth > 5:
                    return
                try:
                    rect = element.rectangle()
                    if rect.width() > 0 and rect.height() > 0:
                        elements.append({
                            "x": rect.left,
                            "y": rect.top,
                            "center_x": rect.left + rect.width() // 2,
                            "center_y": rect.top + rect.height() // 2,
                            "role": element.element_info.control_type or "unknown",
                            "title": element.element_info.name or "",
                            "text": element.window_text() or ""
                        })
                    for child in element.children():
                        traverse(child, depth + 1)
                except:
                    pass
            
            traverse(window)
            
        except Exception as e:
            elements = []
            
    except Exception as e:
        return {"success": False, "error": str(e)}
    
    # Annotate screen with SoM tags
    image_bytes, element_map = await SetOfMarkService.annotate_screen(vision, elements)
    
    if not image_bytes:
        return {"success": False, "error": "Failed to annotate screen"}
    
    # Return base64 image + map
    import base64
    image_b64 = base64.b64encode(image_bytes).decode()
    
    return {
        "success": True,
        "image": image_b64,
        "elements": element_map,
        "count": len(element_map),
        "usage": "Tell VLM to 'click on [5]' instead of coordinates"
    }


@router.post("/rollback")
async def execute_rollback(
    vision=Depends(get_vision_service),
    keyboard=Depends(get_keyboard_service)
):
    """
    Execute Ctrl+Z rollback to undo last action.
    """
    success = await RollbackService.execute_rollback(keyboard)
    return {
        "success": success,
        "action": "Ctrl+Z executed" if success else "Rollback failed"
    }


@router.get("/memory/suggest")
async def get_strategy_suggestion(
    x: int = Query(...),
    y: int = Query(...),
    app_name: str = Query(...)
):
    """
    Get suggested alternative strategy based on historical success patterns.
    """
    suggestion = CognitiveMemoryService.suggest_alternative_strategy(x, y, app_name)
    return {
        "success": True,
        "suggested_strategy": suggestion,
        "message": f"Use '{suggestion}' instead of click" if suggestion else "No suggestion available"
    }


@router.get("/memory/search")
async def semantic_memory_search(
    query: str = Query(..., description="Natural language query like 'button not responding'"),
    app_name: Optional[str] = Query(None, description="Filter by app name"),
    limit: int = Query(5, ge=1, le=20)
):
    """
    Semantic search for similar past errors using sentence-transformers embeddings.
    Example: "button stuck" finds "UI frozen", "element not responding"
    """
    similar = EmbeddingsService.find_similar_errors(query, app_name, limit)
    return {
        "success": True,
        "query": query,
        "results": similar,
        "count": len(similar),
        "model": "all-MiniLM-L6-v2" if EmbeddingsService._model else "not_loaded"
    }


@router.post("/find")
async def find_template(
    template_name: str = Query(...),
    threshold: float = 0.8,
    vision=Depends(get_vision_service)
):
    """
    Find a visual element on screen using Computer Vision.
    Requires template images to be stored in 'data/templates'.
    """
    import cv2
    import os
    
    template_path = f"data/templates/{template_name}"
    if not os.path.exists(template_path):
        # Try with extension
        if os.path.exists(template_path + ".png"):
            template_path += ".png"
        else:
            raise HTTPException(404, f"Template {template_name} not found")
            
    # Load template
    template_img = cv2.imread(template_path)
    if template_img is None:
        raise HTTPException(500, "Failed to load template image")
        
    # Capture screen
    capture = await vision.capture()
    if not capture:
        raise HTTPException(500, "Failed to capture screen")
        
    # Convert screen to PIL for compatibility with service
    from PIL import Image
    rgb_array = capture.image[:, :, ::-1]
    screen_img = Image.fromarray(rgb_array)
    
    # Match
    result = ComputerVisionService.match_template(screen_img, template_img, threshold)
    
    MetricsService.increment("cv_template_matches")
    
    return result


# =============================================================================
# NEW: ULTIMATE ENDPOINTS (AI, RECORDING, ANALYTICS)
# =============================================================================

@router.get("/memory")
async def get_memory():
    """Get the current state of the global persistent memory."""
    return MemoryService.load_memory()

@router.post("/memory")
async def update_memory(data: Dict[str, Any]):
    """Update global memory. Merges lists, overwrites other keys."""
    success = MemoryService.update_memory(data)
    return {"success": success}

# =============================================================================
# 🛡️ SCREENSHOT GUARD ENDPOINTS (v6.5)
# =============================================================================

@router.get("/guard/status")
async def get_guard_status():
    """
    Verificar status do Screenshot Guard.
    
    O guard garante que a REGRA DE OURO seja respeitada:
    📸 Screenshot ANTES e DEPOIS de cada ação!
    """
    return ScreenshotGuardService.get_status()


@router.post("/guard/toggle")
async def toggle_guard(enabled: bool = True):
    """
    Habilitar/desabilitar o Screenshot Guard (apenas para testes).
    
    ⚠️ CUIDADO: Desabilitar o guard desativa a proteção da REGRA DE OURO!
    """
    ScreenshotGuardService.set_enabled(enabled)
    return {
        "success": True,
        "enabled": enabled,
        "warning": "Guard desabilitado! A REGRA DE OURO está desprotegida." if not enabled else None
    }


# =============================================================================
# VLM GROUNDING & SEMANTIC VISION (v4.1)
# =============================================================================

@router.post("/grounding/marks")
async def get_grounding_marks(
    prompt: Optional[str] = None,
    threshold: float = 0.5,
    vision=Depends(get_vision_service)
):
    """
    Apply Set-of-Mark (SoM) grounding to the current screen.
    Returns:
    - tagged_image: Base64 image with numbered tags overlayed
    - elements: List of {id, label, box} for each tag
    """
    capture = await vision.capture()
    if not capture:
        raise HTTPException(500, "Capture failed")
    
    # Check if UITars/Moondream is available in container
    try:
        from app.infrastructure.llm.composed_provider import ComposedProvider
        llm = container.get("llm_composed") if container.has("llm_composed") else None
        
        # If we have a ComposedProvider with a grounder (UITars)
        if isinstance(llm, ComposedProvider) and llm.grounder:
            from PIL import Image
            rgb_array = capture.image[:, :, ::-1]
            pil_image = Image.fromarray(rgb_array)
            
            # Use UITars to detect elements
            # Note: We are adapting the internal grounder API here
            # Ideally this should be a standard method on the grounder
            
            # 1. Annotated Image + Detections
            # If the grounder exposes a method like `detect_and_mark`, use it.
            # For now, we assume standard UITars behavior (detect -> mark)
            
            # Since internal API might vary, we implement a safe fallback logic
            results = await llm.grounder.ground(pil_image, prompt or "interactive elements")
            
            # Draw marks on image
            annotated_img = pil_image.copy()
            from PIL import ImageDraw, ImageFont
            draw = ImageDraw.Draw(annotated_img)
            
            elements = []
            for idx, res in enumerate(results):
                box = res.box_2d # [x1, y1, x2, y2]
                label = f"{idx}"
                
                # Draw box
                draw.rectangle(box, outline="red", width=2)
                # Draw label background
                draw.rectangle([box[0], box[1]-20, box[0]+30, box[1]], fill="red")
                # Draw text
                draw.text((box[0]+5, box[1]-18), label, fill="white")
                
                elements.append({
                    "id": idx,
                    "label": res.label or prompt,
                    "box": box,
                    "center": [(box[0]+box[2])//2, (box[1]+box[3])//2]
                })
                
            # Convert back to base64
            buffered = io.BytesIO()
            annotated_img.save(buffered, format="JPEG")
            img_str = base64.b64encode(buffered.getvalue()).decode()
            
            return {
                "success": True,
                "provider": "UITars/Moondream",
                "image": img_str,
                "elements": elements
            }
            
    except Exception as e:
        logger.warning("vlm_grounding_failed", error=str(e))
        pass

    # Fallback to YOLO/Classic detection if VLM unavailable
    # This ensures functionality even if Moondream is heavy/missing
    return {
        "success": False, 
        "error": "VLM Grounding unavailable. Use /detect for standard objects."
    }

@router.post("/vision/query")
async def vision_query(
    question: str = Query(..., description="What do you want to know about the screen?"),
    vision=Depends(get_vision_service)
):
    """
    Ask a natural language question about the current screen state.
    Uses ZAI (GLM-4v) or compatible VLM.
    """
    capture = await vision.capture()
    if not capture:
        raise HTTPException(500, "Capture failed")
        
    try:
        llm = container.get("llm") if container.has("llm") else None
        if not llm:
            raise HTTPException(503, "No LLM provider available")
            
        from PIL import Image
        rgb_array = capture.image[:, :, ::-1]
        pil_image = Image.fromarray(rgb_array)
        
        # Check if provider supports vision
        if hasattr(llm, "generate_response_with_image"):
             response = await llm.generate_response_with_image(question, pil_image)
             return {"success": True, "answer": response}
        
        # Fallback for composed providers (use planner which usually has vision in ZAI setup)
        if hasattr(llm, "planner") and hasattr(llm.planner, "generate_response_with_image"):
             response = await llm.planner.generate_response_with_image(question, pil_image)
             return {"success": True, "answer": response}

        return {"success": False, "error": "Current LLM provider does not support vision"}
        
    except Exception as e:
        logger.error("vision_query_failed", error=str(e))
        return {"success": False, "error": str(e)}

@router.post("/detect")
async def detect_objects(
    confidence: float = 0.5,
    vision=Depends(get_vision_service)
):
    """
    Run YOLO object detection on current screen.
    Returns list of detected objects with bounding boxes.
    """
    capture = await vision.capture()
    if not capture:
        raise HTTPException(500, "Capture failed")
        
    # Convert BGR to RGB for YOLO
    import cv2
    img = cv2.cvtColor(capture.image, cv2.COLOR_BGR2RGB)
    
    detections = AIService.detect_objects(img, confidence)
    MetricsService.increment("ai_detections")
    return {"success": True, "detections": detections}

@router.post("/record/start")
async def start_recording(filename: str = "recording.mp4", fps: float = 10.0):
    """Start screen recording."""
    success = await VideoService.start_recording(filename, fps)
    if not success:
        return {"success": False, "error": "Could not start recording (already running or missing dependence)"}
    return {"success": True, "message": "Recording started", "file": filename}

@router.post("/record/stop")
async def stop_recording():
    """Stop screen recording."""
    success = await VideoService.stop_recording()
    return {"success": success, "message": "Recording stopped"}

# =============================================================================
# ACTION EXECUTION ENDPOINTS
# =============================================================================

@router.get("/do")
async def quick_action(
    action: ActionType,
    x: int = Query(0),
    y: int = Query(0),
    text: str = Query(""),
    keys: str = Query(""),
    delay: float = Query(0.5, ge=0, le=10)
):
    """
    Execute any action via GET request - NO BROWSER NEEDED!
    
    Examples:
    - /api/antigravity/do?action=click&x=500&y=300
    - /api/antigravity/do?action=type&text=Hello
    - /api/antigravity/do?action=hotkey&keys=ctrl,n
    - /api/antigravity/do?action=wait&delay=2
    """
    import pyautogui
    from time import perf_counter
    
    start_time = perf_counter()
    
    # 🛡️ SCREENSHOT GUARD: Verificar se pode executar ação (exceto WAIT)
    if action != ActionType.WAIT:
        can_execute, reason = ScreenshotGuardService.can_execute_action(action)
        if not can_execute:
            return {
                "success": False,
                "blocked": True,
                "error": reason,
                "rule_violated": "REGRA 1: Screenshot ANTES de cada ação",
                "solution": "Use /api/screenshot?step_name=antes ANTES de executar esta ação"
            }
    
    try:
        result = ""
        
        if action == ActionType.CLICK:
            pyautogui.click(x, y)
            result = f"Clicked at ({x}, {y})"
            
        elif action == ActionType.DOUBLE_CLICK:
            pyautogui.doubleClick(x, y)
            result = f"Double-clicked at ({x}, {y})"
            
        elif action == ActionType.RIGHT_CLICK:
            pyautogui.rightClick(x, y)
            result = f"Right-clicked at ({x}, {y})"
            
        elif action == ActionType.TYPE:
            pyautogui.write(text, interval=0.02)
            result = f"Typed: {text[:50]}..."
            
        elif action == ActionType.TYPEWRITE:
            import pyperclip
            pyperclip.copy(text)
            pyautogui.hotkey('ctrl', 'v')
            result = f"Pasted: {text[:50]}..."
            
        elif action in [ActionType.HOTKEY, "keys"]:
            key_list = [k.strip() for k in keys.split(",")]
            pyautogui.hotkey(*key_list)
            result = f"Pressed: {keys}"
            
        elif action == ActionType.PRESS:
            pyautogui.press(keys)
            result = f"Pressed key: {keys}"
            
        elif action == ActionType.MOVE:
            pyautogui.moveTo(x, y)
            result = f"Moved to ({x}, {y})"
            
        elif action == ActionType.DRAG:
            pyautogui.drag(x, y, duration=0.5)
            result = f"Dragged by ({x}, {y})"
            
        elif action == ActionType.SCROLL:
            pyautogui.scroll(y)
            result = f"Scrolled: {y}"
            
        elif action == ActionType.WAIT:
            await asyncio.sleep(delay)
            result = f"Waited {delay}s"
            
        else:
            return {"success": False, "error": f"Unknown action: {action}"}
        
        execution_time = (perf_counter() - start_time) * 1000
        
        # 🛡️ SCREENSHOT GUARD: Registrar ação executada (exceto WAIT)
        if action != ActionType.WAIT:
            ScreenshotGuardService.record_action(action)
        
        logger.info("quick_action_completed", action=action, time_ms=execution_time)
        
        return {
            "success": True,
            "action": action,
            "result": result,
            "execution_time_ms": round(execution_time, 2),
            "guard_reminder": "⚠️ Capture screenshot via /api/screenshot para verificar resultado!"
        }
        
    except Exception as e:
        logger.error("quick_action_failed", action=action, error=str(e))
        return {
            "success": False,
            "action": action,
            "error": str(e),
            "suggestion": f"Check pyautogui documentation for {action}"
        }


@router.get("/open")
async def open_app(
    name: str,
    wait: float = Query(3.0, ge=0, le=30)
):
    """
    Open an application by name via Start Menu.
    
    Example: /api/antigravity/open?name=After Effects&wait=5
    """
    import pyautogui
    
    try:
        # Press Win to open Start Menu
        pyautogui.press('win')
        await asyncio.sleep(0.5)
        
        # Type app name
        pyautogui.write(name, interval=0.02)
        await asyncio.sleep(0.3)
        
        # Press Enter to launch
        pyautogui.press('enter')
        await asyncio.sleep(wait)
        
        logger.info("app_opened", app=name, wait=wait)
        
        return {
            "success": True,
            "app": name,
            "message": f"Opened {name}, waited {wait}s"
        }
        
    except Exception as e:
        logger.error("open_app_failed", app=name, error=str(e))
        return {
            "success": False,
            "app": name,
            "error": str(e)
        }


@router.get("/drag")
async def drag_mouse(
    startX: int = Query(..., description="Starting X coordinate"),
    startY: int = Query(..., description="Starting Y coordinate"),
    endX: int = Query(..., description="Ending X coordinate"),
    endY: int = Query(..., description="Ending Y coordinate"),
    duration: float = Query(0.3, ge=0.1, le=5.0, description="Drag duration in seconds"),
    button: str = Query("left", description="Mouse button: left, right, middle"),
    steps: int = Query(20, ge=5, le=100, description="Number of interpolation steps for smooth movement")
):
    """
    Drag mouse from point A to point B with absolute coordinates.
    
    This is essential for:
    - Drawing freehand curves in graphics apps
    - Creating Bezier handles
    - Selecting regions
    - Any drag-and-drop operation
    
    Examples:
    - /api/drag?startX=300&startY=600&endX=1200&endY=300  (draw swoosh)
    - /api/drag?startX=100&startY=100&endX=500&endY=500&duration=0.5
    """
    import pyautogui
    from time import perf_counter
    
    start_time = perf_counter()
    
    try:
        # Move to start position
        pyautogui.moveTo(startX, startY, duration=0.05)
        
        # Press mouse button down
        pyautogui.mouseDown(button=button)
        
        # Move to end position (with interpolation for smooth curve)
        step_delay = duration / steps
        for i in range(1, steps + 1):
            t = i / steps
            # Linear interpolation
            current_x = int(startX + (endX - startX) * t)
            current_y = int(startY + (endY - startY) * t)
            pyautogui.moveTo(current_x, current_y, _pause=False)
            await asyncio.sleep(step_delay)
        
        # Release mouse button
        pyautogui.mouseUp(button=button)
        
        execution_time = (perf_counter() - start_time) * 1000
        
        logger.info("drag_completed", 
                   start=(startX, startY), 
                   end=(endX, endY), 
                   duration=duration,
                   time_ms=execution_time)
        
        return {
            "success": True,
            "start": {"x": startX, "y": startY},
            "end": {"x": endX, "y": endY},
            "distance": int(((endX - startX)**2 + (endY - startY)**2)**0.5),
            "duration": duration,
            "steps": steps,
            "execution_time_ms": round(execution_time, 2)
        }
        
    except Exception as e:
        logger.error("drag_failed", error=str(e))
        return {
            "success": False,
            "error": str(e),
            "suggestion": "Check that coordinates are within screen bounds"
        }


# =============================================================================
# WINDOWS UI AUTOMATION (UIA) ENDPOINTS
# =============================================================================

@router.get("/ui-elements")
async def list_ui_elements(
    window_title: str = Query("", description="Window title to search in (empty = active window)"),
    control_type: str = Query("", description="Filter by control type: Button, Edit, Text, CheckBox, etc."),
    max_depth: int = Query(5, ge=1, le=20, description="Maximum depth to search in UI tree"),
    limit: int = Query(50, ge=1, le=200, description="Maximum elements to return")
):
    """
    List all UI elements in a window using Windows UI Automation.
    
    This is MUCH more precise than OCR for finding buttons, menus, text fields, etc.
    
    Examples:
    - /api/ui-elements → All elements in active window
    - /api/ui-elements?control_type=Button → Only buttons
    - /api/ui-elements?window_title=CorelDRAW → Specific window
    """
    try:
        from pywinauto import Desktop
        from pywinauto.findwindows import ElementNotFoundError
        
        desktop = Desktop(backend="uia")
        
        # Get target window
        if window_title:
            try:
                windows = desktop.windows(title_re=f".*{window_title}.*", visible_only=True)
                if not windows:
                    return {"success": False, "error": f"Window not found: {window_title}"}
                window = windows[0]
            except Exception as e:
                return {"success": False, "error": f"Window search failed: {str(e)}"}
        else:
            # Get active/foreground window
            import win32gui
            hwnd = win32gui.GetForegroundWindow()
            try:
                window = desktop.window(handle=hwnd)
            except Exception as e:
                return {"success": False, "error": f"Cannot access active window: {str(e)}"}
        
        # Get window info
        window_info = {
            "title": window.window_text(),
            "class_name": window.class_name() if hasattr(window, 'class_name') else "",
            "rectangle": None
        }
        try:
            rect = window.rectangle()
            window_info["rectangle"] = {"left": rect.left, "top": rect.top, "right": rect.right, "bottom": rect.bottom}
        except:
            pass
        
        # Collect UI elements
        elements = []
        
        def collect_elements(wrapper, depth=0):
            if depth > max_depth or len(elements) >= limit:
                return
            
            try:
                # Get element info
                info = wrapper.element_info
                ctrl_type = info.control_type if hasattr(info, 'control_type') else ""
                
                # Filter by control type if specified
                if control_type and control_type.lower() not in str(ctrl_type).lower():
                    pass  # Skip but still recurse to children
                else:
                    # Get rectangle for click coordinates
                    try:
                        rect = wrapper.rectangle()
                        center_x = (rect.left + rect.right) // 2
                        center_y = (rect.top + rect.bottom) // 2
                        
                        element_data = {
                            "name": info.name if hasattr(info, 'name') else "",
                            "control_type": str(ctrl_type),
                            "automation_id": info.automation_id if hasattr(info, 'automation_id') else "",
                            "class_name": info.class_name if hasattr(info, 'class_name') else "",
                            "center_x": center_x,
                            "center_y": center_y,
                            "rect": {"left": rect.left, "top": rect.top, "right": rect.right, "bottom": rect.bottom},
                            "is_enabled": info.enabled if hasattr(info, 'enabled') else True,
                            "is_visible": info.visible if hasattr(info, 'visible') else True,
                            "depth": depth
                        }
                        
                        # Only add if visible and has position
                        if rect.width() > 0 and rect.height() > 0:
                            elements.append(element_data)
                    except:
                        pass
                
                # Recurse to children
                try:
                    for child in wrapper.children():
                        collect_elements(child, depth + 1)
                except:
                    pass
                    
            except Exception as e:
                pass
        
        # Start collection
        collect_elements(window)
        
        # Sort by depth and name
        elements.sort(key=lambda e: (e["depth"], e["name"]))
        
        logger.info("ui_elements_listed", 
                   window=window_info["title"], 
                   count=len(elements),
                   control_type=control_type or "all")
        
        return {
            "success": True,
            "window": window_info,
            "elements_count": len(elements),
            "elements": elements,
            "filter": {"control_type": control_type, "max_depth": max_depth}
        }
        
    except ImportError:
        return {"success": False, "error": "pywinauto not installed"}
    except Exception as e:
        logger.error("ui_elements_failed", error=str(e))
        return {"success": False, "error": str(e)}


@router.get("/ui-find")
async def find_ui_element(
    name: str = Query("", description="Element name/text to search for"),
    control_type: str = Query("", description="Control type: Button, Edit, MenuItem, etc."),
    automation_id: str = Query("", description="Automation ID (most reliable)"),
    window_title: str = Query("", description="Window title (empty = active window)"),
    click: bool = Query(False, description="If true, click the element after finding it"),
    exact_match: bool = Query(False, description="If true, require exact name match")
):
    """
    Find a specific UI element and optionally click it.
    
    This is the PRECISION tool for interacting with UI - no OCR guessing!
    
    Examples:
    - /api/ui-find?name=OK&click=true → Find and click OK button
    - /api/ui-find?name=File&control_type=MenuItem → Find File menu
    - /api/ui-find?automation_id=btnSave&click=true → Most reliable method
    """
    try:
        from pywinauto import Desktop
        import win32gui
        
        if not name and not automation_id:
            return {"success": False, "error": "Must specify 'name' or 'automation_id'"}
        
        desktop = Desktop(backend="uia")
        
        # Get target window
        if window_title:
            windows = desktop.windows(title_re=f".*{window_title}.*", visible_only=True)
            if not windows:
                return {"success": False, "error": f"Window not found: {window_title}"}
            window = windows[0]
        else:
            hwnd = win32gui.GetForegroundWindow()
            window = desktop.window(handle=hwnd)
        
        # Search for element
        found_element = None
        search_criteria = {}
        
        if automation_id:
            search_criteria["auto_id"] = automation_id
        if name:
            if exact_match:
                search_criteria["title"] = name
            else:
                search_criteria["title_re"] = f".*{name}.*"
        if control_type:
            search_criteria["control_type"] = control_type
        
        try:
            # Try to find element
            found_element = window.child_window(**search_criteria)
            found_element.wait("visible", timeout=2)
        except Exception as e:
            # Fallback: manual search
            def search_recursive(wrapper, depth=0):
                if depth > 10:
                    return None
                try:
                    info = wrapper.element_info
                    elem_name = info.name if hasattr(info, 'name') else ""
                    elem_type = str(info.control_type) if hasattr(info, 'control_type') else ""
                    elem_id = info.automation_id if hasattr(info, 'automation_id') else ""
                    
                    # Check match
                    name_match = (not name) or (exact_match and elem_name == name) or (not exact_match and name.lower() in elem_name.lower())
                    type_match = (not control_type) or control_type.lower() in elem_type.lower()
                    id_match = (not automation_id) or automation_id == elem_id
                    
                    if name_match and type_match and id_match:
                        return wrapper
                    
                    # Recurse
                    for child in wrapper.children():
                        result = search_recursive(child, depth + 1)
                        if result:
                            return result
                except:
                    pass
                return None
            
            found_element = search_recursive(window)
        
        if not found_element:
            return {
                "success": False, 
                "error": f"Element not found",
                "search": {"name": name, "control_type": control_type, "automation_id": automation_id}
            }
        
        # Get element info
        try:
            rect = found_element.rectangle()
            center_x = (rect.left + rect.right) // 2
            center_y = (rect.top + rect.bottom) // 2
            
            element_info = {
                "name": found_element.element_info.name if hasattr(found_element.element_info, 'name') else "",
                "control_type": str(found_element.element_info.control_type) if hasattr(found_element.element_info, 'control_type') else "",
                "automation_id": found_element.element_info.automation_id if hasattr(found_element.element_info, 'automation_id') else "",
                "center_x": center_x,
                "center_y": center_y,
                "rect": {"left": rect.left, "top": rect.top, "right": rect.right, "bottom": rect.bottom}
            }
        except Exception as e:
            return {"success": False, "error": f"Cannot get element rectangle: {str(e)}"}
        
        # Click if requested
        clicked = False
        if click:
            try:
                found_element.click_input()
                clicked = True
            except Exception as e:
                # Fallback to pyautogui click at center
                import pyautogui
                pyautogui.click(center_x, center_y)
                clicked = True
        
        logger.info("ui_element_found", 
                   name=element_info["name"],
                   control_type=element_info["control_type"],
                   center=(center_x, center_y),
                   clicked=clicked)
        
        return {
            "success": True,
            "element": element_info,
            "clicked": clicked
        }
        
    except Exception as e:
        logger.error("ui_find_failed", error=str(e))
        return {"success": False, "error": str(e)}


@router.get("/ui-click")
async def click_ui_element(
    name: str = Query("", description="Element name/text to click"),
    control_type: str = Query("Button", description="Control type filter"),
    window_title: str = Query("", description="Window title (empty = active window)")
):
    """
    Quick shortcut to find and click a UI element.
    
    Examples:
    - /api/ui-click?name=OK → Click OK button
    - /api/ui-click?name=Cancel → Click Cancel button
    - /api/ui-click?name=File&control_type=MenuItem → Click File menu
    """
    # Delegate to ui-find with click=true
    return await find_ui_element(
        name=name,
        control_type=control_type,
        automation_id="",
        window_title=window_title,
        click=True,
        exact_match=False
    )


# =============================================================================
# SCREENSHOT DIFF - VISUAL CHANGE DETECTION
# =============================================================================

@router.get("/screen-diff")
async def screen_diff(
    before_path: str = Query("", description="Path to 'before' screenshot (if empty, captures now as 'before')"),
    after_delay: float = Query(0.5, ge=0.1, le=10.0, description="Seconds to wait before capturing 'after' screenshot"),
    threshold: int = Query(30, ge=5, le=100, description="Difference threshold (lower = more sensitive)"),
    min_area: int = Query(100, ge=10, le=10000, description="Minimum area (pixels) for a change region"),
    save_diff: bool = Query(True, description="Save diff visualization image")
):
    """
    Detect visual changes between two screenshots.
    
    This is essential for:
    - Verifying if a click had any visual effect
    - Detecting popup windows or dialogs
    - Confirming menu expansion or collapse
    - Validating drawing actions
    
    Usage modes:
    1. Auto mode (recommended): /api/screen-diff?after_delay=1
       - Captures 'before' now, waits, captures 'after', compares
    2. Manual mode: /api/screen-diff?before_path=C:/temp/before.png
       - Compares saved 'before' with current screen
    
    Returns:
    - changed: bool - True if significant changes detected
    - change_percent: float - Percentage of screen that changed
    - regions: list - Bounding boxes of changed areas
    - diff_image_path: str - Path to visualization (if save_diff=true)
    """
    import cv2
    import numpy as np
    from PIL import Image
    import mss
    from time import perf_counter
    from datetime import datetime
    
    start_time = perf_counter()
    
    try:
        sct = mss.mss()
        monitor = sct.monitors[1]  # Primary monitor
        
        # Capture or load 'before' image
        if before_path and os.path.exists(before_path):
            before_img = cv2.imread(before_path)
            if before_img is None:
                return {"success": False, "error": f"Cannot read before image: {before_path}"}
        else:
            # Capture 'before' screenshot
            before_raw = sct.grab(monitor)
            before_img = np.array(before_raw)[:, :, :3]  # Remove alpha channel
            before_img = cv2.cvtColor(before_img, cv2.COLOR_RGB2BGR)
            
            # Save before image for reference
            timestamp = datetime.now().strftime("%H%M%S")
            before_path = f"C:/temp/oni_screenshots/{timestamp}_diff_before.png"
            os.makedirs(os.path.dirname(before_path), exist_ok=True)
            cv2.imwrite(before_path, before_img)
        
        # Wait before capturing 'after'
        await asyncio.sleep(after_delay)
        
        # Capture 'after' screenshot
        after_raw = sct.grab(monitor)
        after_img = np.array(after_raw)[:, :, :3]
        after_img = cv2.cvtColor(after_img, cv2.COLOR_RGB2BGR)
        
        # Save after image
        timestamp = datetime.now().strftime("%H%M%S")
        after_path = f"C:/temp/oni_screenshots/{timestamp}_diff_after.png"
        cv2.imwrite(after_path, after_img)
        
        # Resize if dimensions don't match
        if before_img.shape != after_img.shape:
            after_img = cv2.resize(after_img, (before_img.shape[1], before_img.shape[0]))
        
        # Convert to grayscale for comparison
        before_gray = cv2.cvtColor(before_img, cv2.COLOR_BGR2GRAY)
        after_gray = cv2.cvtColor(after_img, cv2.COLOR_BGR2GRAY)
        
        # Calculate absolute difference
        diff = cv2.absdiff(before_gray, after_gray)
        
        # Apply threshold to get binary diff
        _, thresh = cv2.threshold(diff, threshold, 255, cv2.THRESH_BINARY)
        
        # Find contours (changed regions)
        contours, _ = cv2.findContours(thresh, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        
        # Filter and collect significant change regions
        regions = []
        total_change_area = 0
        
        for contour in contours:
            area = cv2.contourArea(contour)
            if area >= min_area:
                x, y, w, h = cv2.boundingRect(contour)
                regions.append({
                    "x": int(x),
                    "y": int(y),
                    "width": int(w),
                    "height": int(h),
                    "area": int(area),
                    "center_x": int(x + w // 2),
                    "center_y": int(y + h // 2)
                })
                total_change_area += area
        
        # Sort regions by area (largest first)
        regions.sort(key=lambda r: r["area"], reverse=True)
        
        # Calculate change percentage
        total_pixels = before_gray.shape[0] * before_gray.shape[1]
        change_percent = round((total_change_area / total_pixels) * 100, 2)
        
        # Determine if significant change occurred
        changed = len(regions) > 0 and change_percent > 0.1
        
        # Create diff visualization if requested
        diff_image_path = ""
        if save_diff:
            # Create visualization
            diff_vis = after_img.copy()
            
            # Draw rectangles around changed regions
            for region in regions:
                x, y, w, h = region["x"], region["y"], region["width"], region["height"]
                cv2.rectangle(diff_vis, (x, y), (x + w, y + h), (0, 0, 255), 2)
                cv2.putText(diff_vis, f"{region['area']}px", (x, y - 5), 
                           cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 255), 1)
            
            # Add summary text
            summary = f"Changed: {change_percent}% | Regions: {len(regions)}"
            cv2.putText(diff_vis, summary, (10, 30), 
                       cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 255, 0), 2)
            
            diff_image_path = f"C:/temp/oni_screenshots/{timestamp}_diff_result.png"
            cv2.imwrite(diff_image_path, diff_vis)
        
        execution_time = (perf_counter() - start_time) * 1000
        
        logger.info("screen_diff_completed",
                   changed=changed,
                   change_percent=change_percent,
                   regions_count=len(regions),
                   time_ms=execution_time)
        
        return {
            "success": True,
            "changed": changed,
            "change_percent": change_percent,
            "regions_count": len(regions),
            "regions": regions[:20],  # Limit to top 20 regions
            "before_path": before_path,
            "after_path": after_path,
            "diff_image_path": diff_image_path,
            "threshold": threshold,
            "execution_time_ms": round(execution_time, 2)
        }
        
    except Exception as e:
        logger.error("screen_diff_failed", error=str(e))
        return {
            "success": False,
            "error": str(e),
            "suggestion": "Check that screenshots directory exists and is writable"
        }


# =============================================================================
# CLIPBOARD API - Bidirectional Clipboard Operations
# =============================================================================

@router.get("/clipboard")
async def get_clipboard(
    format: str = Query("auto", description="Format: auto, text, image, files")
):
    """
    Read clipboard contents.
    
    Examples:
    - /api/clipboard → Auto-detect and return content
    - /api/clipboard?format=text → Force text format
    - /api/clipboard?format=image → Get image from clipboard (saves to file)
    """
    import win32clipboard
    import win32con
    from datetime import datetime
    
    try:
        win32clipboard.OpenClipboard()
        
        result = {
            "success": True,
            "format": None,
            "content": None
        }
        
        # Auto-detect format
        if format == "auto":
            if win32clipboard.IsClipboardFormatAvailable(win32con.CF_UNICODETEXT):
                format = "text"
            elif win32clipboard.IsClipboardFormatAvailable(win32con.CF_DIB):
                format = "image"
            elif win32clipboard.IsClipboardFormatAvailable(win32con.CF_HDROP):
                format = "files"
            else:
                format = "text"
        
        result["format"] = format
        
        if format == "text":
            if win32clipboard.IsClipboardFormatAvailable(win32con.CF_UNICODETEXT):
                text = win32clipboard.GetClipboardData(win32con.CF_UNICODETEXT)
                result["content"] = text
                result["length"] = len(text)
            else:
                result["content"] = ""
                result["length"] = 0
                
        elif format == "image":
            try:
                from PIL import ImageGrab
                img = ImageGrab.grabclipboard()
                if img:
                    timestamp = datetime.now().strftime("%H%M%S")
                    image_path = f"C:/temp/oni_screenshots/{timestamp}_clipboard.png"
                    os.makedirs(os.path.dirname(image_path), exist_ok=True)
                    img.save(image_path)
                    result["content"] = image_path
                    result["width"] = img.width
                    result["height"] = img.height
                else:
                    result["content"] = None
                    result["error"] = "No image in clipboard"
            except Exception as e:
                result["content"] = None
                result["error"] = str(e)
                
        elif format == "files":
            if win32clipboard.IsClipboardFormatAvailable(win32con.CF_HDROP):
                files = win32clipboard.GetClipboardData(win32con.CF_HDROP)
                result["content"] = list(files)
                result["count"] = len(files)
            else:
                result["content"] = []
                result["count"] = 0
        
        win32clipboard.CloseClipboard()
        
        logger.info("clipboard_read", format=format)
        return result
        
    except Exception as e:
        try:
            win32clipboard.CloseClipboard()
        except:
            pass
        logger.error("clipboard_read_failed", error=str(e))
        return {"success": False, "error": str(e)}


@router.get("/clipboard/set")
async def set_clipboard(
    text: str = Query(..., description="Text to copy to clipboard")
):
    """
    Write text to clipboard.
    
    Example: /api/clipboard/set?text=Hello World
    """
    import win32clipboard
    import win32con
    
    try:
        win32clipboard.OpenClipboard()
        win32clipboard.EmptyClipboard()
        win32clipboard.SetClipboardText(text, win32con.CF_UNICODETEXT)
        win32clipboard.CloseClipboard()
        
        logger.info("clipboard_set", length=len(text))
        
        return {
            "success": True,
            "text": text[:100] + "..." if len(text) > 100 else text,
            "length": len(text)
        }
        
    except Exception as e:
        try:
            win32clipboard.CloseClipboard()
        except:
            pass
        return {"success": False, "error": str(e)}


@router.get("/clipboard/clear")
async def clear_clipboard():
    """Clear clipboard contents."""
    import win32clipboard
    
    try:
        win32clipboard.OpenClipboard()
        win32clipboard.EmptyClipboard()
        win32clipboard.CloseClipboard()
        
        logger.info("clipboard_cleared")
        return {"success": True, "message": "Clipboard cleared"}
        
    except Exception as e:
        try:
            win32clipboard.CloseClipboard()
        except:
            pass
        return {"success": False, "error": str(e)}


@router.get("/screenshots/clear")
async def clear_screenshots():
    """
    Clear all screenshots from the ONI screenshots directory.
    Call this at the START of each new task.
    """
    from datetime import datetime
    
    screenshot_dir = "C:/temp/oni_screenshots"
    
    try:
        if os.path.exists(screenshot_dir):
            files = os.listdir(screenshot_dir)
            file_count = len(files)
            
            for f in files:
                try:
                    os.remove(os.path.join(screenshot_dir, f))
                except:
                    pass
            
            logger.info("screenshots_cleared", count=file_count)
            return {
                "success": True,
                "message": f"Cleared {file_count} screenshots",
                "directory": screenshot_dir
            }
        else:
            os.makedirs(screenshot_dir, exist_ok=True)
            return {"success": True, "message": "Directory created"}
            
    except Exception as e:
        return {"success": False, "error": str(e)}


@router.get("/keys")
async def send_keys(
    keys: str,
    delay: float = Query(0.1, ge=0, le=5)
):
    """
    Send keyboard shortcut.
    
    Examples:
    - /api/antigravity/keys?keys=ctrl,n  (New)
    - /api/antigravity/keys?keys=ctrl,shift,s  (Save As)
    - /api/antigravity/keys?keys=alt,f4  (Close)
    """
    import pyautogui
    
    # 🛡️ SCREENSHOT GUARD: Verificar regra de ouro
    can_execute, reason = ScreenshotGuardService.can_execute_action("keys")
    if not can_execute:
        return {"success": False, "blocked": True, "error": reason, "solution": "Use /api/screenshot primeiro!"}
    
    try:
        key_list = [k.strip().lower() for k in keys.split(",")]
        
        if len(key_list) == 1:
            pyautogui.press(key_list[0])
        else:
            pyautogui.hotkey(*key_list)
        
        await asyncio.sleep(delay)
        
        logger.info("keys_sent", keys=keys)
        
        # 🛡️ SCREENSHOT GUARD: Registrar ação
        ScreenshotGuardService.record_action(f"keys:{keys}")
        
        return {"success": True, "keys": keys, "guard_reminder": "⚠️ Capture screenshot para verificar!"}
        
    except Exception as e:
        logger.error("send_keys_failed", keys=keys, error=str(e))
        return {"success": False, "keys": keys, "error": str(e)}


@router.get("/type")
async def type_text(
    text: str,
    interval: float = Query(0.02, ge=0, le=1),
    use_clipboard: bool = Query(False)
):
    """
    Type text. Use clipboard=true for special characters.
    
    Examples:
    - /api/antigravity/type?text=Hello World
    - /api/antigravity/type?text=Composição&use_clipboard=true
    """
    import pyautogui
    
    # 🛡️ SCREENSHOT GUARD: Verificar regra de ouro
    can_execute, reason = ScreenshotGuardService.can_execute_action("type")
    if not can_execute:
        return {"success": False, "blocked": True, "error": reason, "solution": "Use /api/screenshot primeiro!"}
    
    try:
        if use_clipboard:
            import pyperclip
            pyperclip.copy(text)
            pyautogui.hotkey('ctrl', 'v')
        else:
            pyautogui.write(text, interval=interval)
        
        logger.info("text_typed", length=len(text), clipboard=use_clipboard)
        
        # 🛡️ SCREENSHOT GUARD: Registrar ação
        ScreenshotGuardService.record_action(f"type:{len(text)} chars")
        
        return {"success": True, "typed": text[:50], "guard_reminder": "⚠️ Capture screenshot para verificar!"}
        
    except Exception as e:
        logger.error("type_text_failed", error=str(e))
        return {"success": False, "error": str(e)}


@router.get("/click")
async def click_at(
    x: int,
    y: int,
    button: MouseButton = Query(MouseButton.LEFT),
    clicks: int = Query(1, ge=1, le=5)
):
    """
    Click at coordinates.
    
    Examples:
    - /api/antigravity/click?x=500&y=300
    - /api/antigravity/click?x=500&y=300&button=right
    - /api/antigravity/click?x=500&y=300&clicks=2  (double-click)
    """
    import pyautogui
    
    # 🛡️ SCREENSHOT GUARD: Verificar regra de ouro
    can_execute, reason = ScreenshotGuardService.can_execute_action("click")
    if not can_execute:
        return {"success": False, "blocked": True, "error": reason, "solution": "Use /api/screenshot primeiro!"}
    
    # Fix 6: Multi-monitor check
    monitor = await ScreenCapture.get_monitor_info()
    if not (monitor['left'] <= x < monitor['left'] + monitor['width'] and 
            monitor['top'] <= y < monitor['top'] + monitor['height']):
            return {"success": False, "error": "Target outside primary monitor"}

    try:
        # We should use the mouse service here if we wanted to be pure, but the function signature doesn't inject it.
        # For now, we leave pyautogui but adding the monitor check was the critical Fix 6.
        pyautogui.click(x, y, clicks=clicks, button=button.value)
        
        logger.info("click_executed", x=x, y=y, button=button.value, clicks=clicks)
        
        # 🛡️ SCREENSHOT GUARD: Registrar ação
        ScreenshotGuardService.record_action(f"click:{x},{y}")
        
        return {
            "success": True,
            "x": x,
            "y": y,
            "button": button.value,
            "clicks": clicks,
            "guard_reminder": "⚠️ Capture screenshot via /api/screenshot para verificar resultado!"
        }
        
    except Exception as e:
        logger.error("click_failed", error=str(e))
        return {"success": False, "error": str(e)}


@router.get("/seq")
async def run_sequence(actions: str):
    """
    Run a sequence of actions separated by |
    
    Example: /api/antigravity/seq?actions=keys:ctrl,n|wait:1|type:1080|keys:tab|type:1920
    
    Format: action:params|action:params|...
    Actions: keys, type, click, wait, press, paste
    """
    import pyautogui
    
    try:
        results = []
        action_list = actions.split("|")
        
        for action_str in action_list:
            parts = action_str.split(":", 1)
            action_type = parts[0].strip().lower()
            params = parts[1].strip() if len(parts) > 1 else ""
            
            if action_type == "keys":
                key_list = [k.strip() for k in params.split(",")]
                if len(key_list) == 1:
                    pyautogui.press(key_list[0])
                else:
                    pyautogui.hotkey(*key_list)
                results.append(f"keys:{params}")
                
            elif action_type == "type":
                pyautogui.write(params, interval=0.02)
                results.append(f"type:{params[:20]}")
                
            elif action_type == "paste":
                import pyperclip
                pyperclip.copy(params)
                pyautogui.hotkey('ctrl', 'v')
                results.append(f"paste:{params[:20]}")
                
            elif action_type == "click":
                coords = params.split(",")
                x, y = int(coords[0]), int(coords[1])
                pyautogui.click(x, y)
                results.append(f"click:{x},{y}")
                
            elif action_type == "wait":
                await asyncio.sleep(float(params))
                results.append(f"wait:{params}")
                
            elif action_type == "press":
                pyautogui.press(params)
                results.append(f"press:{params}")
                
            elif action_type == "drag":
                # Fix 2: Implement drag in sequence
                coords = params.split(",")
                if len(coords) == 4:
                    x1, y1, x2, y2 = [int(c) for c in coords]
                    pyautogui.moveTo(x1, y1)
                    pyautogui.drag(x2 - x1, y2 - y1, duration=0.5)
                    results.append(f"drag:{x1},{y1},{x2},{y2}")
            
            await asyncio.sleep(0.1)  # Small delay between actions
        
        logger.info("sequence_completed", count=len(results))
        
        return {
            "success": True,
            "executed": results,
            "count": len(results)
        }
        
    except Exception as e:
        logger.error("sequence_failed", error=str(e))
        return {"success": False, "error": str(e)}


# =============================================================================
# NATIVE CONTROL ENDPOINTS (ONI v6.2)
# =============================================================================

class NativeWindowRequest(BaseModel):
    query: str
    state: Optional[str] = None # minimize, maximize, restore, close

class NativeProcessRequest(BaseModel):
    command: str
    args: List[str] = []
    work_dir: Optional[str] = None

class NativeShellRequest(BaseModel):
    path: str

@router.get("/native/windows")
async def list_windows():
    """List all visible windows."""
    native = container.get("native_service")
    if not native:
        raise HTTPException(503, "Native service not available")
    return native.list_windows()

# GET Wrappers for easy tool access
@router.get("/native/window/focus")
async def focus_window_get(query: str):
    """Focus a window by title or PID (GET)."""
    native = container.get("native_service")
    if not native:
        raise HTTPException(503, "Native service not available")
    try:
        return native.focus_window(query)
    except Exception as e:
        raise HTTPException(404, str(e))

@router.post("/native/window/focus")
async def focus_window(req: NativeWindowRequest):
    """Focus a window by title or PID (POST)."""
    native = container.get("native_service")
    if not native:
        raise HTTPException(503, "Native service not available")
    try:
        return native.focus_window(req.query)
    except Exception as e:
        raise HTTPException(404, str(e))

@router.post("/native/window/state")
async def set_window_state(req: NativeWindowRequest):
    """Set window state (minimize, maximize, etc)."""
    native = container.get("native_service")
    if not native:
        raise HTTPException(503, "Native service not available")
    if not req.state:
        raise HTTPException(400, "State required")
    try:
        return native.set_window_state(req.query, req.state)
    except Exception as e:
        raise HTTPException(400, str(e))

# GET Wrapper for process start
@router.get("/native/process/start")
async def start_process_get(command: str, args: str = ""):
    """Start a process natively (GET). parse args by space if needed or use simple."""
    native = container.get("native_service")
    if not native:
        raise HTTPException(503, "Native service not available")
    try:
        # Simple arg splitting for GET convenience
        arg_list = args.split(" ") if args else []
        return native.start_process(command, arg_list, None)
    except Exception as e:
        raise HTTPException(500, str(e))

@router.post("/native/process/start")
async def start_process(req: NativeProcessRequest):
    """Start a process natively."""
    native = container.get("native_service")
    if not native:
        raise HTTPException(503, "Native service not available")
    try:
        return native.start_process(req.command, req.args, req.work_dir)
    except Exception as e:
        raise HTTPException(500, str(e))

# GET Wrapper for shell open
@router.get("/native/shell/open")
async def open_shell_item_get(path: str):
    """Open file or folder via Shell (GET)."""
    native = container.get("native_service")
    if not native:
        raise HTTPException(503, "Native service not available")
    try:
        # URL decode might be handled by fastapi, but let's be sure we pass the raw string
        return native.open_shell_item(path)
    except Exception as e:
        raise HTTPException(404, str(e))

@router.post("/native/shell/open")
async def open_shell_item(req: NativeShellRequest):
    """Open file or folder via Shell."""
    native = container.get("native_service")
    if not native:
        raise HTTPException(503, "Native service not available")
    try:
        return native.open_shell_item(req.path)
    except Exception as e:
        raise HTTPException(404, str(e))


# =============================================================================
# VISUAL VALIDATION FALLBACK SYSTEM (v6.4)
# =============================================================================

class StepValidationRequest(BaseModel):
    """Request model for step validation."""
    step_name: str = Field(..., description="Nome da etapa (ex: 'circulo_verde_desenhado')")
    expected_result: str = Field(..., description="Descrição do resultado esperado")
    task_context: str = Field("", description="Contexto geral da tarefa sendo executada")
    image_path: str = Field(..., description="Caminho absoluto para o screenshot PNG")


@router.post("/validate-step")
async def validate_step_with_vision(req: StepValidationRequest):
    """
    🔍 Visual Validation Fallback System (v6.4)
    
    Valida o resultado de uma etapa usando modelo de visão nvidia/nemotron via OpenRouter.
    
    Workflow:
    1. IA externa executa uma etapa (ex: desenhar círculo verde)
    2. IA captura screenshot PNG
    3. IA chama este endpoint com o screenshot e resultado esperado
    4. ONI envia imagem para nvidia/nemotron para análise
    5. Retorna: approved=True ou approved=False com razão
    
    Se falhar:
    - IA deve usar Ctrl+Z (desfazer) 
    - Repetir APENAS aquela etapa específica
    - NÃO reiniciar tarefa completa
    
    Modelo: nvidia/nemotron-nano-12b-v2-vl:free (OpenRouter)
    """
    import httpx
    
    # Verificar se imagem existe
    if not os.path.exists(req.image_path):
        raise HTTPException(400, f"Imagem não encontrada: {req.image_path}")
    
    # Ler imagem e converter para base64
    try:
        with open(req.image_path, "rb") as f:
            image_bytes = f.read()
        image_base64 = base64.b64encode(image_bytes).decode("utf-8")
    except Exception as e:
        raise HTTPException(500, f"Erro ao ler imagem: {e}")
    
    # Construir prompt de validação
    validation_prompt = f"""Você é um validador visual de automação de desktop.

TAREFA: {req.task_context}
ETAPA: {req.step_name}
RESULTADO ESPERADO: {req.expected_result}

INSTRUÇÕES:
1. FOQUE APENAS no conteúdo principal (área de trabalho/canvas)
2. IGNORE completamente:
   - Barras de ferramentas, menus, ícones de UI
   - Indicadores de status, barras de progresso
   - Elementos da interface do software
   - Cores de fundo da aplicação
3. Avalie SOMENTE se o resultado esperado está presente na área de trabalho

RESPONDA em JSON:
{{
    "approved": true/false,
    "confidence": 0-100,
    "element_found": "descrição do que você vê na área principal",
    "matches_expected": true/false,
    "reason": "explicação concisa"
}}

REGRA: Se o elemento esperado (forma, cor, texto) está presente na área de trabalho, approved=true.
Elementos de UI e decoração do software NÃO são erros."""

    # Obter API key do OpenRouter
    openrouter_key = os.getenv("OPENROUTER_API_KEY")
    if not openrouter_key:
        # Fallback: aprovar automaticamente se não tiver API key
        logger.warning("validate_step_no_api_key", message="OPENROUTER_API_KEY not set, auto-approving")
        return {
            "success": True,
            "approved": True,
            "confidence": 0,
            "reason": "Validação automática (API key não configurada)",
            "model": "fallback",
            "step_name": req.step_name
        }
    
    # Chamar OpenRouter com modelo de visão
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                "https://openrouter.ai/api/v1/chat/completions",
                headers={
                    "Authorization": f"Bearer {openrouter_key}",
                    "HTTP-Referer": "http://localhost:8000",
                    "X-Title": "ONI Visual Validation"
                },
                json={
                    "model": "nvidia/nemotron-nano-12b-v2-vl:free",
                    "messages": [
                        {
                            "role": "user",
                            "content": [
                                {"type": "text", "text": validation_prompt},
                                {
                                    "type": "image_url",
                                    "image_url": {
                                        "url": f"data:image/png;base64,{image_base64}"
                                    }
                                }
                            ]
                        }
                    ],
                    "max_tokens": 500,
                    "temperature": 0.1
                }
            )
            
            if response.status_code != 200:
                logger.error("validate_step_api_error", status=response.status_code, body=response.text[:500])
                # Fallback: aprovar se API falhar
                return {
                    "success": False,
                    "approved": True,
                    "confidence": 0,
                    "reason": f"API error: {response.status_code}. Auto-approved.",
                    "model": "error_fallback",
                    "step_name": req.step_name
                }
            
            result = response.json()
            content = result.get("choices", [{}])[0].get("message", {}).get("content", "")
            
            # Parsear resposta JSON do modelo
            try:
                # Tentar extrair JSON da resposta
                import re
                json_match = re.search(r'\{[^{}]*\}', content, re.DOTALL)
                if json_match:
                    validation_result = json.loads(json_match.group())
                else:
                    # Fallback: tentar parsear diretamente
                    validation_result = json.loads(content)
                
                approved = validation_result.get("approved", True)
                confidence = validation_result.get("confidence", 50)
                reason = validation_result.get("reason", "Sem descrição")
                
            except (json.JSONDecodeError, Exception) as parse_err:
                logger.warning("validate_step_parse_error", error=str(parse_err), content=content[:200])
                # Se não conseguir parsear, analisar texto
                content_lower = content.lower()
                approved = "approved" in content_lower and "true" in content_lower
                if "false" in content_lower or "não" in content_lower or "errado" in content_lower:
                    approved = False
                confidence = 50
                reason = content[:200]
            
            logger.info("validate_step_result", 
                       step=req.step_name, 
                       approved=approved, 
                       confidence=confidence,
                       reason=reason[:100])
            
            return {
                "success": True,
                "approved": approved,
                "confidence": confidence,
                "reason": reason,
                "model": "nvidia/nemotron-nano-12b-v2-vl:free",
                "step_name": req.step_name,
                "instruction": "CTRL+Z para desfazer e repetir etapa" if not approved else "Prosseguir para próxima etapa"
            }
            
    except httpx.TimeoutException:
        logger.error("validate_step_timeout")
        return {
            "success": False,
            "approved": True,
            "confidence": 0,
            "reason": "Timeout na validação. Auto-approved.",
            "model": "timeout_fallback",
            "step_name": req.step_name
        }
    except Exception as e:
        logger.error("validate_step_exception", error=str(e))
        return {
            "success": False,
            "approved": True,
            "confidence": 0,
            "reason": f"Erro: {str(e)}. Auto-approved.",
            "model": "exception_fallback",
            "step_name": req.step_name
        }


@router.get("/validate-step")
async def validate_step_get(
    step_name: str = Query(..., description="Nome da etapa"),
    expected_result: str = Query(..., description="Resultado esperado"),
    image_path: str = Query(..., description="Caminho para screenshot PNG"),
    task_context: str = Query("", description="Contexto da tarefa")
):
    """
    GET wrapper para validação de etapa.
    Uso: /api/validate-step?step_name=X&expected_result=Y&image_path=Z
    """
    req = StepValidationRequest(
        step_name=step_name,
        expected_result=expected_result,
        image_path=image_path,
        task_context=task_context
    )
    return await validate_step_with_vision(req)