import requests
import time
import cv2
import numpy as np
import io
import json
from PIL import Image
from dataclasses import dataclass, field
from typing import List, Tuple, Optional, Dict, Set
from enum import Enum
import logging
from datetime import datetime
from scipy.interpolate import splprep, splev
from scipy.spatial.distance import cdist
from scipy.spatial import ConvexHull
import colorsys
from collections import defaultdict

print(">>> INICIANDO SCRIPT VETORIZADOR...", flush=True)

# Configurações
VM_IP = "192.168.0.8"
BASE_URL = f"http://{VM_IP}:5008"




logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
    handlers=[
        logging.FileHandler('vetorizador_ultimate.log', encoding='utf-8'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)


class ShapeType(Enum):
    """Tipos de formas identificadas"""
    CIRCLE = "circle"
    ELLIPSE = "ellipse"
    RECTANGLE = "rectangle"
    POLYGON = "polygon"
    STAR = "star"
    CURVE = "curve"
    TEXT = "text"
    COMPLEX = "complex"


class DrawTool(Enum):
    """Ferramentas do CorelDRAW"""
    BEZIER = "bezier"
    CIRCLE = "circle"
    RECTANGLE = "rectangle"
    POLYGON = "polygon"
    ARTISTIC_MEDIA = "artistic_media"
    PEN = "pen"


class DrawStrategy(Enum):
    """Estratégias de desenho"""
    ULTRA_PRECISE = "ultra_precise"  # Máxima qualidade
    PRECISE = "precise"
    BALANCED = "balanced"
    FAST = "fast"
    ULTRA_FAST = "ultra_fast"


@dataclass
class Point:
    x: int
    y: int
    
    def distance_to(self, other: 'Point') -> float:
        return np.sqrt((self.x - other.x)**2 + (self.y - other.y)**2)
    
    def to_dict(self):
        return {"x": self.x, "y": self.y}
    
    def __hash__(self):
        return hash((self.x, self.y))
    
    def __eq__(self, other):
        return self.x == other.x and self.y == other.y


@dataclass
class ColorInfo:
    """Informações de cor"""
    rgb: Tuple[int, int, int]
    hsv: Tuple[float, float, float]
    hex: str
    is_grayscale: bool
    
    @staticmethod
    def from_rgb(rgb: Tuple[int, int, int]) -> 'ColorInfo':
        r, g, b = rgb
        hsv = colorsys.rgb_to_hsv(r/255, g/255, b/255)
        hex_color = f"#{r:02x}{g:02x}{b:02x}"
        is_gray = abs(r - g) < 15 and abs(g - b) < 15 and abs(r - b) < 15
        
        return ColorInfo(
            rgb=rgb,
            hsv=(hsv[0]*360, hsv[1]*100, hsv[2]*100),
            hex=hex_color,
            is_grayscale=is_gray
        )


@dataclass
class Contour:
    """Representação avançada de um contorno"""
    points: List[Point]
    area: float
    perimeter: float
    bbox: 'BoundingBox'
    complexity: float
    shape_type: ShapeType
    color_info: Optional[ColorInfo] = None
    convexity: float = 0.0
    solidity: float = 0.0
    circularity: float = 0.0
    aspect_ratio: float = 1.0
    children: List['Contour'] = field(default_factory=list)
    parent: Optional['Contour'] = None
    
    @property
    def center(self) -> Point:
        avg_x = sum(p.x for p in self.points) // len(self.points)
        avg_y = sum(p.y for p in self.points) // len(self.points)
        return Point(avg_x, avg_y)
    
    @property
    def recommended_strategy(self) -> DrawStrategy:
        """Estratégia baseada em complexidade e tipo"""
        if self.shape_type in [ShapeType.CIRCLE, ShapeType.ELLIPSE, ShapeType.RECTANGLE]:
            return DrawStrategy.FAST
        
        if self.complexity > 0.85:
            return DrawStrategy.ULTRA_PRECISE
        elif self.complexity > 0.65:
            return DrawStrategy.PRECISE
        elif self.complexity < 0.25:
            return DrawStrategy.ULTRA_FAST
        elif self.complexity < 0.45:
            return DrawStrategy.FAST
        return DrawStrategy.BALANCED
    
    @property
    def recommended_tool(self) -> DrawTool:
        """Ferramenta recomendada baseada no tipo de forma"""
        tool_map = {
            ShapeType.CIRCLE: DrawTool.CIRCLE,
            ShapeType.ELLIPSE: DrawTool.CIRCLE,
            ShapeType.RECTANGLE: DrawTool.RECTANGLE,
            ShapeType.POLYGON: DrawTool.POLYGON,
        }
        return tool_map.get(self.shape_type, DrawTool.BEZIER)


@dataclass
class BoundingBox:
    x: int
    y: int
    width: int
    height: int
    
    @property
    def center(self) -> Point:
        return Point(self.x + self.width // 2, self.y + self.height // 2)
    
    @property
    def aspect_ratio(self) -> float:
        return self.width / self.height if self.height > 0 else 1.0
    
    @property
    def area(self) -> int:
        return self.width * self.height
    
    def touches_border(self, container_width: int, container_height: int, margin: int = 5) -> bool:
        return (
            self.x <= margin or 
            self.y <= margin or 
            (self.x + self.width) >= container_width - margin or 
            (self.y + self.height) >= container_height - margin
        )
    
    def is_frame_size(self, container_width: int, container_height: int, threshold: float = 0.90) -> bool:
        return (
            self.width > container_width * threshold or 
            self.height > container_height * threshold
        )
    
    def intersects(self, other: 'BoundingBox') -> bool:
        """Verifica se há interseção com outro bbox"""
        return not (
            self.x + self.width < other.x or
            other.x + other.width < self.x or
            self.y + self.height < other.y or
            other.y + other.height < self.y
        )


class CorelAPIClient:
    """Cliente avançado com cache inteligente e otimizações"""
    
    def __init__(self, base_url: str, timeout: int = 15, max_retries: int = 3):
        self.base_url = base_url
        self.timeout = timeout
        self.max_retries = max_retries
        self.session = requests.Session()
        self._last_screenshot = None
        self._screenshot_time = 0
        self._cache = {}
    
    def _request(self, method: str, endpoint: str, data: Optional[dict] = None, retry: int = 0) -> Optional[dict]:
        """Requisição com retry automático"""
        try:
            url = f"{self.base_url}{endpoint}"
            
            if method.upper() == "GET":
                response = self.session.get(url, timeout=self.timeout)
            elif method.upper() == "POST":
                response = self.session.post(url, json=data, timeout=self.timeout)
            else:
                raise ValueError(f"Método HTTP não suportado: {method}")
            
            response.raise_for_status()
            return response.json()
            
        except Exception as e:
            if retry < self.max_retries:
                logger.warning(f"Retry {retry + 1}/{self.max_retries}...")
                time.sleep(0.3 * (retry + 1))
                return self._request(method, endpoint, data, retry + 1)
            
            logger.error(f"Falha após {self.max_retries} tentativas: {e}")
            return None
    
    def get(self, endpoint: str) -> Optional[dict]:
        return self._request("GET", endpoint)
    
    def post(self, endpoint: str, data: dict) -> Optional[dict]:
        return self._request("POST", endpoint, data)
    
    def get_windows(self) -> List[dict]:
        result = self.get("/api/windows")
        return result if result else []
    
    def activate_window(self, hwnd: int) -> bool:
        result = self.post("/api/window/activate", {"hwnd": hwnd})
        return result is not None
    
    def get_screenshot(self, force_refresh: bool = False) -> Optional[np.ndarray]:
        """Screenshot com cache (200ms)"""
        current_time = time.time()
        
        if not force_refresh and self._last_screenshot is not None:
            if current_time - self._screenshot_time < 0.2:
                return self._last_screenshot
        
        try:
            response = self.session.get(
                f"{self.base_url}/api/screen/download",
                timeout=self.timeout
            )
            response.raise_for_status()
            
            image = Image.open(io.BytesIO(response.content))
            screenshot = cv2.cvtColor(np.array(image), cv2.COLOR_RGB2BGR)
            
            self._last_screenshot = screenshot
            self._screenshot_time = current_time
            
            return screenshot
            
        except Exception as e:
            logger.error(f"Erro ao capturar screenshot: {e}")
            return None


class MouseController:
    """Controlador avançado com movimento humanizado"""
    
    def __init__(self, api_client: CorelAPIClient):
        self.api = api_client
        self.current_position = Point(0, 0)
        self.move_delay = 0.06
        self.click_delay = 0.10
        self.movement_speed = 1.0
    
    def set_speed(self, speed: float):
        """Ajusta velocidade global (0.5 = lento, 2.0 = rápido)"""
        self.movement_speed = speed
    
    def smart_move(self, target: Point, speed: float = 1.0):
        """Movimento com interpolação bezier humanizada"""
        distance = self.current_position.distance_to(target)
        effective_speed = speed * self.movement_speed
        
        if distance < 5:
            self._move_direct(target)
            return
        
        # Número de passos baseado na distância
        steps = max(3, int(distance / 40))
        
        # Pontos de controle para curva Bezier
        start = self.current_position
        end = target
        
        # Adiciona leve curvatura aleatória para parecer mais humano
        mid_offset_x = np.random.randint(-10, 10)
        mid_offset_y = np.random.randint(-10, 10)
        
        ctrl1 = Point(
            start.x + (end.x - start.x) // 3 + mid_offset_x,
            start.y + (end.y - start.y) // 3 + mid_offset_y
        )
        ctrl2 = Point(
            start.x + 2 * (end.x - start.x) // 3 - mid_offset_x,
            start.y + 2 * (end.y - start.y) // 3 - mid_offset_y
        )
        
        # Interpola ao longo da curva Bezier
        for i in range(1, steps + 1):
            t = i / steps
            # Easing com aceleração e desaceleração
            t_eased = self._ease_in_out_cubic(t)
            
            x, y = self._bezier_point(start, ctrl1, ctrl2, end, t_eased)
            self._move_direct(Point(int(x), int(y)))
            time.sleep(self.move_delay * 0.4 / effective_speed)
    
    def _bezier_point(self, p0: Point, p1: Point, p2: Point, p3: Point, t: float) -> Tuple[float, float]:
        """Calcula ponto na curva Bezier cúbica"""
        t2 = t * t
        t3 = t2 * t
        mt = 1 - t
        mt2 = mt * mt
        mt3 = mt2 * mt
        
        x = mt3 * p0.x + 3 * mt2 * t * p1.x + 3 * mt * t2 * p2.x + t3 * p3.x
        y = mt3 * p0.y + 3 * mt2 * t * p1.y + 3 * mt * t2 * p2.y + t3 * p3.y
        
        return x, y
    
    def _ease_in_out_cubic(self, t: float) -> float:
        """Função de easing suave"""
        if t < 0.5:
            return 4 * t * t * t
        else:
            p = 2 * t - 2
            return 1 + p * p * p / 2
    
    def _move_direct(self, point: Point):
        """Movimento direto"""
        self.api.post("/api/mouse/move", point.to_dict())
        self.current_position = point
        time.sleep(self.move_delay)
    
    def click(self, point: Optional[Point] = None, button: str = "left", double: bool = False):
        if point:
            self.smart_move(point)
        
        self.api.post("/api/mouse/down", {"button": button})
        time.sleep(0.04)
        self.api.post("/api/mouse/up", {"button": button})
        
        if double:
            time.sleep(0.08)
            self.api.post("/api/mouse/down", {"button": button})
            time.sleep(0.04)
            self.api.post("/api/mouse/up", {"button": button})
        
        time.sleep(self.click_delay)
    
    def hold_and_move(self, target: Point, duration: float = 2.0):
        """Mantém pressionado e move"""
        self.api.post("/api/mouse/down", {"button": "left"})
        time.sleep(duration)
        self.smart_move(target)
        self.api.post("/api/mouse/up", {"button": "left"})
    
    def drag(self, start: Point, end: Point):
        """Arrasta de um ponto a outro"""
        self.smart_move(start)
        self.api.post("/api/mouse/down", {"button": "left"})
        time.sleep(0.1)
        self.smart_move(end, speed=0.8)
        self.api.post("/api/mouse/up", {"button": "left"})
        time.sleep(0.2)



    def move(self, point: Point, duration: float = 0.0):
        """Alias para smart_move ou _move_direct dependendo da duração"""
        if duration == 0.0:
            self._move_direct(point)
        else:
            self.smart_move(point)

    def down(self, button: str = "left"):
        """Pressiona botão"""
        self.api.post("/api/mouse/down", {"button": button})

    def up(self, button: str = "left"):
        """Solta botão"""
        self.api.post("/api/mouse/up", {"button": button})


class KeyboardController:
    """Controlador de teclado avançado"""
    
    def __init__(self, api_client: CorelAPIClient):
        self.api = api_client
        self.key_delay = 0.2
    
    def press(self, key: str, delay: Optional[float] = None, repeat: int = 1):
        for _ in range(repeat):
            self.api.post("/api/keyboard/press", {"key": key})
            time.sleep(delay or self.key_delay)
    
    def hold(self, key: str, duration: float = 0.5):
        """Mantém tecla pressionada"""
        self.api.post("/api/keyboard/down", {"key": key})
        time.sleep(duration)
        self.api.post("/api/keyboard/up", {"key": key})
    
    def combo(self, *keys: str, delay: float = 0.1):
        """Atalho de teclado (ex: Ctrl+Z)"""
        for key in keys:
            self.api.post("/api/keyboard/down", {"key": key})
            time.sleep(0.05)
        
        time.sleep(delay)
        
        for key in reversed(keys):
            self.api.post("/api/keyboard/up", {"key": key})
            time.sleep(0.05)
        
        time.sleep(0.2)


class AdvancedImageProcessor:
    """Processador de imagens com IA e análise profunda"""
    
    def __init__(self):
        self.roi_margin = 0.15
        self.min_area = 80
        self.max_shapes = 100
        self.debug_mode = True
    
    def analyze_image_deeply(self, image: np.ndarray) -> Dict:
        """Análise profunda da imagem"""
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        
        # Métricas básicas
        mean_brightness = np.mean(gray)
        std_brightness = np.std(gray)
        
        # Detecta bordas
        edges = cv2.Canny(gray, 30, 100)
        edge_density = np.sum(edges > 0) / edges.size
        
        # Detecta cantos
        corners = cv2.goodFeaturesToTrack(gray, 100, 0.01, 10)
        num_corners = len(corners) if corners is not None else 0
        
        # Análise de textura
        laplacian = cv2.Laplacian(gray, cv2.CV_64F)
        texture_variance = laplacian.var()
        
        # Complexidade geral
        complexity = min(1.0, (edge_density * 8 + num_corners / 100 + texture_variance / 1000))
        
        return {
            'brightness': mean_brightness,
            'contrast': std_brightness,
            'edge_density': edge_density,
            'num_corners': num_corners,
            'texture_variance': texture_variance,
            'complexity': complexity,
            'is_high_contrast': std_brightness > 60,
            'is_dark': mean_brightness < 80,
            'is_bright': mean_brightness > 180,
            'has_many_details': edge_density > 0.1
        }
    
    def extract_color_palette(self, image: np.ndarray, n_colors: int = 8) -> List[ColorInfo]:
        """Extrai paleta de cores dominantes"""
        pixels = image.reshape(-1, 3)
        pixels = pixels[::20]  # Sample
        
        criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 200, 0.1)
        _, labels, centers = cv2.kmeans(
            pixels.astype(np.float32), 
            n_colors, 
            None, 
            criteria, 
            10, 
            cv2.KMEANS_PP_CENTERS
        )
        
        # Conta frequência de cada cor
        unique, counts = np.unique(labels, return_counts=True)
        color_freq = dict(zip(unique, counts))
        
        # Ordena por frequência
        sorted_colors = sorted(
            [(centers[i], color_freq.get(i, 0)) for i in range(len(centers))],
            key=lambda x: x[1],
            reverse=True
        )
        
        return [ColorInfo.from_rgb(tuple(map(int, color))) for color, _ in sorted_colors]
    
    def ultra_preprocessing(self, image: np.ndarray, analysis: Dict) -> List[np.ndarray]:
        """Pré-processamento ultra avançado com múltiplas técnicas"""
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        processed = []
        
        # 1. Denoising adaptativo
        if analysis['texture_variance'] > 500:
            denoised = cv2.fastNlMeansDenoising(gray, None, 10, 7, 21)
        else:
            denoised = cv2.GaussianBlur(gray, (3, 3), 0)
        
        processed.append(denoised)
        
        # 2. CLAHE adaptativo
        if analysis['is_dark']:
            clahe = cv2.createCLAHE(clipLimit=4.0, tileGridSize=(8, 8))
        elif analysis['is_bright']:
            clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
        else:
            clahe = cv2.createCLAHE(clipLimit=3.0, tileGridSize=(8, 8))
        
        enhanced = clahe.apply(denoised)
        processed.append(enhanced)
        
        # 3. Sharpening se necessário
        if analysis['edge_density'] < 0.05:
            kernel = np.array([[-1,-1,-1], [-1,9,-1], [-1,-1,-1]])
            sharpened = cv2.filter2D(enhanced, -1, kernel)
            processed.append(sharpened)
        
        return processed
    
    def multi_scale_detection(self, image: np.ndarray, analysis: Dict) -> List[np.ndarray]:
        """Detecção em múltiplas escalas e técnicas"""
        preprocessed = self.ultra_preprocessing(image, analysis)
        all_masks = []
        
        for proc_img in preprocessed:
            # Otsu threshold
            _, otsu = cv2.threshold(proc_img, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
            all_masks.append(otsu)
            all_masks.append(cv2.bitwise_not(otsu))
            
            # Adaptive threshold - múltiplos tamanhos de bloco
            for block_size in [11, 15, 21, 31]:
                adaptive = cv2.adaptiveThreshold(
                    proc_img, 255, 
                    cv2.ADAPTIVE_THRESH_GAUSSIAN_C, 
                    cv2.THRESH_BINARY, 
                    block_size, 2
                )
                all_masks.append(adaptive)
            
            # Canny em múltiplos níveis
            for low, high in [(20, 60), (40, 120), (60, 180)]:
                canny = cv2.Canny(proc_img, low, high)
                # Dilata para fechar contornos
                kernel = np.ones((2, 2), np.uint8)
                canny_dilated = cv2.dilate(canny, kernel, iterations=1)
                all_masks.append(canny_dilated)
        
        return all_masks
    
    def classify_shape(self, contour_cv: np.ndarray, area: float, perimeter: float) -> ShapeType:
        """Classifica tipo de forma com análise geométrica"""
        if len(contour_cv) < 5:
            return ShapeType.CURVE
        
        # Circularity
        circularity = (4 * np.pi * area) / (perimeter ** 2) if perimeter > 0 else 0
        
        # Aspect ratio
        x, y, w, h = cv2.boundingRect(contour_cv)
        aspect_ratio = w / h if h > 0 else 1
        
        # Aproximação poligonal
        epsilon = 0.02 * perimeter
        approx = cv2.approxPolyDP(contour_cv, epsilon, True)
        num_vertices = len(approx)
        
        # Convexidade
        hull = cv2.convexHull(contour_cv)
        hull_area = cv2.contourArea(hull)
        solidity = area / hull_area if hull_area > 0 else 0
        
        # Classificação
        if circularity > 0.85:
            if 0.9 < aspect_ratio < 1.1:
                return ShapeType.CIRCLE
            else:
                return ShapeType.ELLIPSE
        
        if num_vertices == 4:
            if 0.9 < aspect_ratio < 1.1:
                return ShapeType.RECTANGLE
        
        if 5 <= num_vertices <= 8:
            if solidity < 0.8:  # Pontiagudo = estrela
                return ShapeType.STAR
            return ShapeType.POLYGON
        
        if num_vertices > 15:
            return ShapeType.COMPLEX
        
        return ShapeType.CURVE
    
    def find_hierarchical_contours(self, image: np.ndarray, roi_offset: Tuple[int, int], analysis: Dict) -> List[Contour]:
        """Encontra contornos com hierarquia e análise avançada"""
        offset_x, offset_y = roi_offset
        roi_h, roi_w = image.shape[:2]
        
        logger.info("🔍 Análise profunda da imagem:")
        logger.info(f"   📊 Complexidade: {analysis['complexity']:.2%}")
        logger.info(f"   💡 Brilho: {analysis['brightness']:.1f}")
        logger.info(f"   🎨 Contraste: {analysis['contrast']:.1f}")
        logger.info(f"   ✨ Detalhes: {'Alto' if analysis['has_many_details'] else 'Baixo'}")
        
        # Extrai paleta
        colors = self.extract_color_palette(image)
        logger.info(f"   🎨 Cores dominantes: {len(colors)}")
        for i, color in enumerate(colors[:3], 1):
            logger.info(f"      {i}. {color.hex} (HSV: {color.hsv[0]:.0f}°, {color.hsv[1]:.0f}%, {color.hsv[2]:.0f}%)")
        
        # Multi-scale detection
        all_masks = self.multi_scale_detection(image, analysis)
        
        all_contours = []
        seen_shapes = set()
        
        for mask_idx, mask in enumerate(all_masks):
            # Morfologia para limpar
            kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
            mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)
            mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)
            
            # Encontra contornos com hierarquia
            contours_cv, hierarchy = cv2.findContours(
                mask, 
                cv2.RETR_TREE,  # Hierarquia completa
                cv2.CHAIN_APPROX_TC89_L1
            )
            
            if hierarchy is None:
                continue
            
            for idx, cnt in enumerate(contours_cv):
                area = cv2.contourArea(cnt)
                
                if area < self.min_area:
                    continue
                
                perimeter = cv2.arcLength(cnt, True)
                if perimeter < 30:
                    continue
                
                x, y, w, h = cv2.boundingRect(cnt)
                bbox = BoundingBox(x, y, w, h)
                
                # Filtros
                if bbox.touches_border(roi_w, roi_h, margin=5):
                    continue
                if bbox.is_frame_size(roi_w, roi_h, threshold=0.88):
                    continue
                
                # Evita duplicatas por posição e área
                shape_signature = (x // 10, y // 10, int(area / 100))
                if shape_signature in seen_shapes:
                    continue
                
                # Classifica forma
                shape_type = self.classify_shape(cnt, area, perimeter)
                
                # Calcula métricas
                circularity = (4 * np.pi * area) / (perimeter ** 2) if perimeter > 0 else 0
                
                hull = cv2.convexHull(cnt)
                hull_area = cv2.contourArea(hull)
                solidity = area / hull_area if hull_area > 0 else 0
                convexity = perimeter / cv2.arcLength(hull, True) if cv2.arcLength(hull, True) > 0 else 1
                
                # Complexidade baseada em múltiplos fatores
                complexity = self._calculate_advanced_complexity(
                    cnt, area, perimeter, circularity, solidity, shape_type
                )
                
                # Simplifica contorno adaptativamente - PRECISÃO AUMENTADA
                # Fatores muito menores para manter detalhes curvos
                epsilon_factor = 0.00001 if complexity > 0.8 else 0.0002
                epsilon = epsilon_factor * perimeter
                approx = cv2.approxPolyDP(cnt, epsilon, True)
                
                if len(approx) < 3:
                    continue
                
                # Converte para pontos absolutos
                points = [
                    Point(int(p[0][0]) + offset_x, int(p[0][1]) + offset_y)
                    for p in approx
                ]
                
                # Cor média da região
                mask_region = np.zeros(image.shape[:2], dtype=np.uint8)
                cv2.drawContours(mask_region, [cnt], -1, 255, -1)
                mean_color = cv2.mean(image, mask=mask_region)[:3]
                color_info = ColorInfo.from_rgb(tuple(map(int, mean_color)))
                
                contour_obj = Contour(
                    points=points,
                    area=area,
                    perimeter=perimeter,
                    bbox=bbox,
                    complexity=complexity,
                    shape_type=shape_type,
                    color_info=color_info,
                    circularity=circularity,
                    solidity=solidity,
                    convexity=convexity,
                    aspect_ratio=bbox.aspect_ratio
                )
                
                all_contours.append(contour_obj)
                seen_shapes.add(shape_signature)
        
        # Ordena por importância (área * complexidade * localização)
        def importance_score(c: Contour) -> float:
            # Prioriza: área grande, complexidade média-alta, centro da imagem
            center_score = 1.0 - (abs(c.center.x - roi_w/2) + abs(c.center.y - roi_h/2)) / (roi_w + roi_h)
            area_score = np.log1p(c.area) / 10
            complexity_score = c.complexity * 2
            return area_score * (1 + complexity_score) * (1 + center_score * 0.3)
        
        all_contours.sort(key=importance_score, reverse=True)
        
        # Remove formas muito sobrepostas
        filtered = self._remove_overlapping_shapes(all_contours)
        
        # Limita quantidade
        final_contours = filtered[:self.max_shapes]
        
        if self.debug_mode and len(final_contours) > 0:
            self._save_debug_image(image, final_contours, "debug_detection.png")
        
        return final_contours
    
    def _calculate_advanced_complexity(self, contour, area, perimeter, circularity, solidity, shape_type) -> float:
        """Cálculo avançado de complexidade"""
        # Base: compactness
        compactness = (perimeter ** 2) / (4 * np.pi * area) if area > 0 else 1
        
        # Número de vértices após simplificação
        epsilon = 0.01 * perimeter
        approx = cv2.approxPolyDP(contour, epsilon, True)
        vertex_score = len(approx) / 50
        
        # Não-circularidade
        circularity_score = 1 - circularity
        
        # Irregularidade (1 - solidity)
        irregularity = 1 - solidity
        
        # Peso por tipo de forma
        type_weights = {
            ShapeType.CIRCLE: 0.2,
            ShapeType.ELLIPSE: 0.3,
            ShapeType.RECTANGLE: 0.3,
            ShapeType.POLYGON: 0.5,
            ShapeType.STAR: 0.7,
            ShapeType.CURVE: 0.6,
            ShapeType.COMPLEX: 0.9,
            ShapeType.TEXT: 0.8
        }
        
        type_weight = type_weights.get(shape_type, 0.5)
        
        complexity = (
            compactness * 0.2 + 
            vertex_score * 0.3 + 
            circularity_score * 0.2 + 
            irregularity * 0.2 +
            type_weight * 0.1
        )
        
        return min(1.0, max(0.0, complexity))
    
    def _remove_overlapping_shapes(self, contours: List[Contour], overlap_threshold: float = 0.7) -> List[Contour]:
        """Remove formas muito sobrepostas"""
        if len(contours) < 2:
            return contours
        
        filtered = []
        
        for i, contour in enumerate(contours):
            is_duplicate = False
            
            for existing in filtered:
                # Verifica sobreposição de bbox
                if contour.bbox.intersects(existing.bbox):
                    # Calcula IoU (Intersection over Union)
                    intersection = self._bbox_intersection_area(contour.bbox, existing.bbox)
                    union = contour.bbox.area + existing.bbox.area - intersection
                    iou = intersection / union if union > 0 else 0
                    
                    if iou > overlap_threshold:
                        is_duplicate = True
                        break
            
            if not is_duplicate:
                filtered.append(contour)
        
        return filtered
    
    def _bbox_intersection_area(self, box1: BoundingBox, box2: BoundingBox) -> float:
        """Calcula área de interseção entre dois bboxes"""
        x_left = max(box1.x, box2.x)
        y_top = max(box1.y, box2.y)
        x_right = min(box1.x + box1.width, box2.x + box2.width)
        y_bottom = min(box1.y + box1.height, box2.y + box2.height)
        
        if x_right < x_left or y_bottom < y_top:
            return 0.0
        
        return (x_right - x_left) * (y_bottom - y_top)
    
    def _save_debug_image(self, image: np.ndarray, contours: List[Contour], filename: str):
        """Salva imagem de debug com contornos"""
        debug_img = image.copy()
        
        for i, contour in enumerate(contours):
            # Desenha contorno
            pts = np.array([[p.x, p.y] for p in contour.points], dtype=np.int32)
            color = (0, 255, 0) if i < 10 else (255, 255, 0)
            cv2.polylines(debug_img, [pts], True, color, 2)
            
            # Label
            cv2.putText(
                debug_img, 
                f"{i+1}:{contour.shape_type.value[:3]}", 
                (contour.center.x, contour.center.y),
                cv2.FONT_HERSHEY_SIMPLEX, 
                0.5, 
                (255, 0, 0), 
                2
            )
        
        cv2.imwrite(filename, debug_img)
        logger.info(f"💾 Debug salvo: {filename}")


class CorelToolManager:
    """Gerenciador de ferramentas do CorelDRAW"""
    
    def __init__(self, mouse: MouseController, keyboard: KeyboardController):
        self.mouse = mouse
        self.keyboard = keyboard
        self.current_tool = None
        
        # Posições das ferramentas (ajustar conforme layout)
        self.tool_positions = {
            DrawTool.BEZIER: Point(28, 230),
            DrawTool.CIRCLE: Point(28, 180),
            DrawTool.RECTANGLE: Point(28, 150),
            DrawTool.POLYGON: Point(28, 260),
        }
    
    def activate_tool(self, tool: DrawTool):
        """Ativa ferramenta específica"""
        logger.info(f"🔧 Ativando: {tool.value}")
        
        # Tenta atalho de teclado primeiro (mais confiável)
        if tool == DrawTool.BEZIER or tool == DrawTool.PEN:
            self.keyboard.press("F5")  # Atalho padrão para Freehand/Bézier
            time.sleep(0.5)
            # Se precisar de Bézier específico e F5 abrir Freehand, o usuário pode ter que ajustar
            # Mas para desenho ponto a ponto, Freehand ou Bézier funcionam
            
        elif tool == DrawTool.RECTANGLE:
            self.keyboard.press("F6")
            
        elif tool == DrawTool.CIRCLE:
            self.keyboard.press("F7")
            
        elif tool == DrawTool.POLYGON:
            self.keyboard.press("Y")
            
        else:
            # Fallback para coordenadas (menos confiável)
            if tool in self.tool_positions:
                pos = self.tool_positions[tool]
                self.mouse.click(pos)
                time.sleep(0.3)
        
        self.current_tool = tool
        time.sleep(0.5) # Tempo para UI responder
    
    def quick_switch_to_pick(self):
        """Troca rápida para Pick tool"""
        self.keyboard.press("space")
        time.sleep(0.15)


class ZoomManager:
    """Gerenciador de zoom inteligente"""
    
    def __init__(self, mouse: MouseController, keyboard: KeyboardController, api: CorelAPIClient):
        self.mouse = mouse
        self.keyboard = keyboard
        self.api = api
        self.current_zoom = 100
        self.zoom_history = []
    
    def zoom_to_fit(self):
        """Zoom para ajustar tudo na tela"""
        logger.info("🔍 Zoom: Ajustar à janela")
        self.keyboard.press("F4")
        time.sleep(0.5)
        self.current_zoom = 100
    
    def zoom_to_selection(self, bbox: BoundingBox):
        """Zoom na área selecionada"""
        logger.info(f"🔍 Zoom: Área selecionada")
        
        # Seleciona área
        top_left = Point(bbox.x, bbox.y)
        bottom_right = Point(bbox.x + bbox.width, bbox.y + bbox.height)
        
        self.keyboard.press("Z")  # Ferramenta Zoom
        time.sleep(0.2)
        
        self.mouse.drag(top_left, bottom_right)
        time.sleep(0.5)
    
    def zoom_in(self, levels: int = 1):
        """Zoom in"""
        for _ in range(levels):
            self.keyboard.press("F2")
            time.sleep(0.3)
        self.current_zoom *= (1.5 ** levels)
    
    def zoom_out(self, levels: int = 1):
        """Zoom out"""
        for _ in range(levels):
            self.keyboard.press("F3")
            time.sleep(0.3)
        self.current_zoom /= (1.5 ** levels)
    
    def zoom_percentage(self, percent: int):
        """Define zoom em porcentagem específica"""
        # Ctrl+A no campo de zoom e digita valor
        # (requer acesso mais avançado à UI)
        pass


class UltimateBezierDrawer:
    """Desenhador definitivo com todas as otimizações"""
    
    def __init__(self, mouse: MouseController, keyboard: KeyboardController, tool_manager: CorelToolManager):
        self.mouse = mouse
        self.keyboard = keyboard
        self.tools = tool_manager
        self.drawn_count = 0
        self.total_points_drawn = 0
    
    def draw_contour_ultimate(self, contour: Contour, strategy: DrawStrategy = None):
        """Desenho definitivo com melhor estratégia"""
        if strategy is None:
            strategy = contour.recommended_strategy
        
        tool = contour.recommended_tool
        
        # Ativa ferramenta apropriada
        if tool != DrawTool.BEZIER:
            self._draw_with_specialized_tool(contour, tool)
        else:
            self._draw_with_bezier(contour, strategy)
        
        self.drawn_count += 1
    
    def _draw_with_bezier(self, contour: Contour, strategy: DrawStrategy):
        """Desenha usando curvas Bézier (simuladas com cliques em nós)"""
        points = contour.points
        # Simplificação extra se tiver muitos pontos para evitar travar
        if len(points) > 50:
            logger.info(f"   ⚠️ Simplificando contorno de {len(points)} pontos...")
            # Pega 1 a cada 2 pontos para reduzir carga
            points = points[::2]
            logger.info(f"   📉 Reduzido para {len(points)} pontos")

        logger.info(f"   🎨 Bézier | Estratégia: {strategy.name.lower()} | Pontos: {len(points)} | Complexidade: {contour.complexity:.2f}")

        # Move para o primeiro ponto e clica para iniciar
        if not points:
            logger.warning("   ⚠️ Nenhum ponto para desenhar.")
            return

        first_point = points[0]
        self.mouse.move(first_point)
        time.sleep(0.1) # Pequena pausa antes do clique
        self.mouse.click() # Clica para definir o primeiro nó
        time.sleep(0.1) # Pequena pausa após o clique

        # Itera sobre os pontos restantes, movendo e clicando
        for i, p in enumerate(points[1:], start=1):
            self.mouse.move(p)
            time.sleep(0.06) # Pequena pausa entre movimentos (ajuste conforme necessário)
            self.mouse.click() # Clica para adicionar o nó
            time.sleep(0.06) # Pequena pausa após o clique (ajuste conforme necessário)

            # Log intermediário a cada 100 pontos para acompanhar progresso
            if i % 100 == 0:
                logger.info(f"      📍 {i}/{len(points)} pontos desenhados...")

        # Fecha a forma movendo de volta para o primeiro ponto e clicando novamente
        self.mouse.move(first_point)
        time.sleep(0.1)
        self.mouse.click()
        time.sleep(0.1)

        # Finaliza a curva Bézier (pode ser um clique duplo ou pressionar 'Enter'/'Esc',
        # dependendo da configuração do CorelDRAW, ou talvez outro comando específico da API).
        # Supondo que um clique adicional ou uma tecla finalize (ex: 'Enter').
        # A V1 usava espaço, clique, espaço - talvez seja necessário adaptar aqui também.
        # Exemplo com uma tecla:
        # self.keyboard.press('enter') # Descomente se necessário e ajuste

        self.total_points_drawn += len(points)
        logger.info("   ✅ Forma Bézier concluída")

    def _draw_with_specialized_tool(self, contour: Contour, tool: DrawTool):
        """Desenha usando ferramenta especializada"""
        self.tools.activate_tool(tool)
        
        if tool == DrawTool.CIRCLE:
            # Desenha círculo/elipse
            bbox = contour.bbox
            top_left = Point(bbox.x, bbox.y)
            bottom_right = Point(bbox.x + bbox.width, bbox.y + bbox.height)
            
            self.mouse.drag(top_left, bottom_right)
            logger.info(f"   ⭕ Círculo desenhado")
        
        elif tool == DrawTool.RECTANGLE:
            # Desenha retângulo
            bbox = contour.bbox
            top_left = Point(bbox.x, bbox.y)
            bottom_right = Point(bbox.x + bbox.width, bbox.y + bbox.height)
            
            self.mouse.drag(top_left, bottom_right)
            logger.info(f"   ▭ Retângulo desenhado")
        
        elif tool == DrawTool.POLYGON:
            # Desenha polígono
            points = contour.points
            for i, point in enumerate(points):
                self.mouse.click(point)
                if i == 0:
                    time.sleep(0.1)
            # Fecha
            self.mouse.click(points[0])
            logger.info(f"   ⬡ Polígono desenhado")




    def finalize_shape(self):
        """Finaliza e prepara próxima"""
        time.sleep(0.3)
        self.tools.quick_switch_to_pick()
        self.mouse.click(Point(80, 80))
        time.sleep(0.2)


class SmartVectorizer:
    """Vetorizador Ultimate com todas as features"""
    
    def __init__(self, vm_ip: str = VM_IP):
        self.api = CorelAPIClient(f"http://{vm_ip}:5008")
        self.mouse = MouseController(self.api)
        self.keyboard = KeyboardController(self.api)
        self.tool_manager = CorelToolManager(self.mouse, self.keyboard)
        self.zoom = ZoomManager(self.mouse, self.keyboard, self.api)
        self.processor = AdvancedImageProcessor()
        self.drawer = UltimateBezierDrawer(self.mouse, self.keyboard, self.tool_manager)
        
        # Calibração de Escala
        try:
            config = self.api.get("/api/config")
            self.server_w = config.get('screen_width', 1920)
            self.server_h = config.get('screen_height', 1080)
            logger.info(f"📐 Resolução do servidor: {self.server_w}x{self.server_h}")
        except:
            self.server_w, self.server_h = 1920, 1080
            
        self.scale_x = 1.0
        self.scale_y = 1.0
        
    def _calibrate_scale(self, img_w, img_h):
        """Calibra escala baseada na imagem recebida"""
        if img_w != self.server_w or img_h != self.server_h:
            self.scale_x = self.server_w / img_w
            self.scale_y = self.server_h / img_h
            logger.info(f"🔄 Escala ajustada: X={self.scale_x:.2f}, Y={self.scale_y:.2f} (Img: {img_w}x{img_h} -> Tela: {self.server_w}x{self.server_h})")
            
            # Patch no Drawer para usar escala
            original_move = self.mouse.move
            
            def scaled_move(point: Point, duration: float = 0.0):
                # Cria novo ponto escalado
                scaled_p = Point(int(point.x * self.scale_x), int(point.y * self.scale_y))
                original_move(scaled_p, duration)
                
            self.mouse.move = scaled_move
            # Click usa move internamente, então está ok
        else:
            logger.info("✅ Escala 1:1 verificada.")
        
        self.stats = {
            'total_shapes': 0,
            'shapes_drawn': 0,
            'total_points': 0,
            'start_time': 0,
            'end_time': 0,
            'by_type': defaultdict(int),
            'by_strategy': defaultdict(int)
        }
    
    def find_and_activate_corel(self) -> bool:
        logger.info(f"🔍 Localizando VM (VirtualBox) para conectar em {VM_IP}...")
        windows = self.api.get_windows()
        
        for window in windows:
            title = window.get('title', '')
            # Procura pela janela da VM
            if "Oracle VirtualBox" in title or "CorelDRAW" in title:
                logger.info(f"✅ Janela da VM encontrada: {title}")
                self.api.activate_window(window['hwnd'])
                time.sleep(1.0)
                return True
        
        logger.warning("⚠️  Janela do VirtualBox não encontrada automaticamente.")
        logger.warning("👉 Certifique-se que a VM está visível e o servidor rodando DENTRO dela.")
        return True # Retorna True para tentar conectar mesmo assim
    
    def vectorize(self, use_zoom: bool = True, speed_mode: str = "balanced"):
        """Processo definitivo de vetorização
        
        Args:
            use_zoom: Usar zoom inteligente para detalhes
            speed_mode: "quality" | "balanced" | "fast"
        """
        self.stats['start_time'] = time.time()
        
        # Header
        logger.info("\n" + "=" * 80)
        logger.info("🚀 VETORIZADOR INTELIGENTE v3.0 - ULTIMATE EDITION")
        logger.info("=" * 80)
        
        # Ativa Corel
        if not self.find_and_activate_corel():
            return
        
        # Ajusta velocidade global
        speed_map = {"quality": 0.7, "balanced": 1.0, "fast": 1.5}
        self.mouse.set_speed(speed_map.get(speed_mode, 1.0))
        
        # Zoom inicial
        if use_zoom:
            self.zoom.zoom_to_fit()
        
        # Captura e analisa
        logger.info("\n📸 CAPTURANDO E ANALISANDO...")
        image = self.api.get_screenshot(force_refresh=True)
        if image is None:
            return
            
        # Calibra escala
        h, w = image.shape[:2]
        self._calibrate_scale(w, h)
        
        h, w = image.shape[:2]
        cv2.imwrite("debug_original.png", image)
        logger.info(f"   Resolução: {w}x{h}px")
        
        # Análise profunda
        analysis = self.processor.analyze_image_deeply(image)
        
        # Extrai ROI
        margin_x = int(w * self.processor.roi_margin)
        margin_y = int(h * self.processor.roi_margin)
        roi = image[margin_y:h-margin_y, margin_x:w-margin_x]
        
        logger.info(f"\n📐 ROI: {roi.shape[1]}x{roi.shape[0]}px (margem: {self.processor.roi_margin*100:.0f}%)")
        
        # Processa e detecta
        logger.info("\n🔬 PROCESSAMENTO AVANÇADO...")
        contours = self.processor.find_hierarchical_contours(roi, (margin_x, margin_y), analysis)
        
        self.stats['total_shapes'] = len(contours)
        
        if len(contours) == 0:
            logger.warning("⚠️  Nenhuma forma detectada!")
            return
        
        # Estatísticas de detecção
        logger.info(f"\n✨ {len(contours)} FORMAS IDENTIFICADAS")
        logger.info("\n📊 Distribuição por tipo:")
        type_count = defaultdict(int)
        for c in contours:
            type_count[c.shape_type.value] += 1
        
        for shape_type, count in sorted(type_count.items(), key=lambda x: x[1], reverse=True):
            logger.info(f"   • {shape_type.capitalize()}: {count}")
        
        # Foca na área
        self.mouse.click(Point(w // 2, h // 2))
        time.sleep(0.5)
        
        # DESENHO
        logger.info("\n" + "=" * 80)
        logger.info("✏️  INICIANDO DESENHO")
        logger.info("=" * 80)
        print("Iniciando loop de desenho...", flush=True)
        
        for i, contour in enumerate(contours, 1):
            print(f"Processando forma {i}/{len(contours)}...", flush=True)
            logger.info(f"\n[{i}/{len(contours)}] {contour.shape_type.value.upper()}")
            logger.info(f"   📍 Centro: ({contour.center.x}, {contour.center.y})")
            logger.info(f"   📏 Área: {int(contour.area)}px² | Perímetro: {int(contour.perimeter)}px")
            
            try:
                # Zoom se necessário e forma complexa
                if use_zoom and contour.complexity > 0.7 and contour.area > 5000:
                # logger.info("   🔍 Aplicando Zoom...")
                    self.zoom.zoom_to_selection(contour.bbox)
                    time.sleep(0.5)
                
                # Desenha
                strategy = contour.recommended_strategy
                logger.info(f"   🎨 Desenhando com estratégia: {strategy.value}")
                self.drawer.draw_contour_ultimate(contour, strategy)
                self.drawer.finalize_shape()
                
                self.stats['shapes_drawn'] += 1
                self.stats['by_type'][contour.shape_type.value] += 1
                self.stats['by_strategy'][strategy.value] += 1
                
                # Volta zoom se alterou
                if use_zoom and contour.complexity > 0.7:
                # logger.info("   🔍 Restaurando Zoom...")
                    self.zoom.zoom_to_fit()
                    time.sleep(0.5)
                
            except Exception as e:
                logger.error(f"   ⚠️  Erro ao desenhar forma {i}: {e}")
                import traceback
                logger.error(traceback.format_exc())
                # Tenta recuperar estado
                try:
                    self.tools.quick_switch_to_pick()
                    self.zoom.zoom_to_fit()
                except:
                    pass
                continue
        
        # RESULTADO FINAL
        self.stats['end_time'] = time.time()
        self._print_final_stats()
    
    def _print_final_stats(self):
        """Imprime estatísticas finais"""
        duration = self.stats['end_time'] - self.stats['start_time']
        
        logger.info("\n" + "=" * 80)
        logger.info("🎉 VETORIZAÇÃO CONCLUÍDA!")
        logger.info("=" * 80)
        
        logger.info(f"\n📊 ESTATÍSTICAS:")
        logger.info(f"   ✅ Formas desenhadas: {self.stats['shapes_drawn']}/{self.stats['total_shapes']}")
        logger.info(f"   📝 Total de pontos: {self.drawer.total_points_drawn}")
        logger.info(f"   ⏱️  Tempo total: {duration:.1f}s")
        logger.info(f"   ⚡ Média por forma: {duration/max(1, self.stats['shapes_drawn']):.2f}s")
        logger.info(f"   🎯 Taxa de sucesso: {(self.stats['shapes_drawn']/self.stats['total_shapes']*100):.1f}%")
        
        if self.stats['by_type']:
            logger.info(f"\n🎨 Por tipo de forma:")
            for shape_type, count in sorted(self.stats['by_type'].items(), key=lambda x: x[1], reverse=True):
                logger.info(f"   • {shape_type.capitalize()}: {count}")
        
        if self.stats['by_strategy']:
            logger.info(f"\n⚙️  Por estratégia:")
            for strategy, count in sorted(self.stats['by_strategy'].items(), key=lambda x: x[1], reverse=True):
                logger.info(f"   • {strategy.replace('_', ' ').title()}: {count}")
        
        logger.info("\n" + "=" * 80)
        logger.info("💾 Logs salvos em: vetorizador_ultimate.log")
        logger.info("🖼️  Debug salvo em: debug_*.png")
        logger.info("=" * 80 + "\n")


def main():
    import argparse
    
    parser = argparse.ArgumentParser(description='Vetorizador Inteligente v3.0')
    parser.add_argument('--no-zoom', action='store_true', help='Desabilita zoom automático')
    parser.add_argument('--speed', choices=['quality', 'balanced', 'fast'], default='balanced', help='Modo de velocidade')
    parser.add_argument('--max-shapes', type=int, default=100, help='Máximo de formas a desenhar')
    
    args = parser.parse_args()
    
    try:
        vectorizer = SmartVectorizer()
        vectorizer.processor.max_shapes = args.max_shapes
        vectorizer.vectorize(use_zoom=not args.no_zoom, speed_mode=args.speed)
        
    except KeyboardInterrupt:
        logger.info("\n⚠️  Interrompido pelo usuário")
    except Exception as e:
        logger.error(f"\n❌ Erro fatal: {e}", exc_info=True)


if __name__ == "__main__":
    main()
