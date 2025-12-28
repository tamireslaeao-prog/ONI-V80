"""
ONI v2.0 - Semantic Locator
Intelligent UI element location using fuzzy and semantic matching
"""
from dataclasses import dataclass, field
from typing import Any, Literal

import numpy as np
import structlog
from rapidfuzz import fuzz, process

from app.core.config import settings
from app.core.exceptions import ElementNotFoundError
from app.infrastructure.vision.ocr.tesseract import OCRBox

logger = structlog.get_logger()


@dataclass
class LocatorMatch:
    """Match result from semantic locator."""
    text: str
    confidence: float
    x: int
    y: int
    width: int
    height: int
    center_x: int
    center_y: int
    match_type: str  # "exact", "fuzzy", "semantic", "visual"
    original_query: str
    
    @property
    def center(self) -> tuple[int, int]:
        return (self.center_x, self.center_y)


class SemanticLocator:
    """
    Intelligent UI element locator.
    
    Strategies (cascading):
    1. Exact Match - Case-insensitive exact match
    2. Fuzzy Match - Levenshtein, Jaro-Winkler, etc.
    3. Semantic Match - Synonym/translation awareness
    4. Contextual Match - "button to the right of X"
    
    Features:
    - Multi-language support
    - Abbreviation expansion
    - Synonym awareness
    """
    
    def __init__(
        self,
        fuzzy_threshold: float = 0.7,
    ) -> None:
        """
        Initialize semantic locator.
        
        Args:
            fuzzy_threshold: Minimum fuzzy match score (0-1)
        """
        self._fuzzy_threshold = fuzzy_threshold
        
        # Common synonyms for UI actions
        self._synonyms = {
            "save": ["salvar", "gravar", "guardar", "save as"],
            "open": ["abrir", "open file", "carregar"],
            "close": ["fechar", "sair", "exit", "quit"],
            "cancel": ["cancelar", "abort", "abortar"],
            "ok": ["confirmar", "aceitar", "confirm", "accept"],
            "yes": ["sim", "si"],
            "no": ["não", "nao"],
            "file": ["arquivo", "ficheiro"],
            "edit": ["editar", "edição"],
            "view": ["visualizar", "ver", "exibir"],
            "help": ["ajuda", "socorro"],
            "search": ["pesquisar", "buscar", "procurar"],
            "settings": ["configurações", "opções", "options", "preferences"],
            "next": ["próximo", "seguinte", "avançar"],
            "back": ["voltar", "anterior", "previous"],
            "new": ["novo", "criar", "create"],
            "delete": ["excluir", "apagar", "remover", "remove"],
            "copy": ["copiar"],
            "paste": ["colar"],
            "cut": ["recortar"],
            "undo": ["desfazer"],
            "redo": ["refazer"],
        }
        
        # Common abbreviations
        self._abbreviations = {
            "Arq.": "Arquivo",
            "Ed.": "Editar",
            "Vis.": "Visualizar",
            "Config.": "Configurações",
            "Pref.": "Preferências",
        }
    
    def find(
        self,
        query: str,
        elements: list[OCRBox] | list[dict[str, Any]],
        strategy: Literal["auto", "exact", "fuzzy", "semantic"] = "auto",
    ) -> LocatorMatch | None:
        """
        Find element matching query.
        
        Args:
            query: Text to find
            elements: List of OCR boxes or dicts with text and bounds
            strategy: Matching strategy
            
        Returns:
            Best match or None
        """
        if not elements:
            return None
        
        # Normalize elements to common format
        normalized = self._normalize_elements(elements)
        
        if strategy == "exact" or strategy == "auto":
            match = self._exact_match(query, normalized)
            if match:
                return match
            if strategy == "exact":
                return None
        
        if strategy == "fuzzy" or strategy == "auto":
            match = self._fuzzy_match(query, normalized)
            if match:
                return match
            if strategy == "fuzzy":
                return None
        
        if strategy == "semantic" or strategy == "auto":
            match = self._semantic_match(query, normalized)
            if match:
                return match
        
        return None
    
    def find_all(
        self,
        query: str,
        elements: list[OCRBox] | list[dict[str, Any]],
        threshold: float | None = None,
    ) -> list[LocatorMatch]:
        """
        Find all elements matching query.
        
        Args:
            query: Text to find
            elements: OCR results
            threshold: Minimum match score
            
        Returns:
            All matching elements sorted by confidence
        """
        threshold = threshold or self._fuzzy_threshold
        normalized = self._normalize_elements(elements)
        
        matches = []
        query_lower = query.lower().strip()
        
        for elem in normalized:
            text = elem["text"]
            text_lower = text.lower().strip()
            
            # Calculate match score
            if text_lower == query_lower:
                score = 1.0
                match_type = "exact"
            else:
                score = fuzz.ratio(query_lower, text_lower) / 100.0
                match_type = "fuzzy"
            
            if score >= threshold:
                matches.append(LocatorMatch(
                    text=text,
                    confidence=score,
                    x=elem["x"],
                    y=elem["y"],
                    width=elem["width"],
                    height=elem["height"],
                    center_x=elem["x"] + elem["width"] // 2,
                    center_y=elem["y"] + elem["height"] // 2,
                    match_type=match_type,
                    original_query=query,
                ))
        
        # Sort by confidence
        matches.sort(key=lambda m: m.confidence, reverse=True)
        return matches
    
    def _normalize_elements(
        self,
        elements: list[OCRBox] | list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        """Normalize elements to common dict format."""
        normalized = []
        for elem in elements:
            if isinstance(elem, OCRBox):
                normalized.append({
                    "text": elem.text,
                    "x": elem.x,
                    "y": elem.y,
                    "width": elem.width,
                    "height": elem.height,
                    "confidence": elem.confidence,
                })
            elif isinstance(elem, dict):
                normalized.append(elem)
        return normalized
    
    def _exact_match(
        self,
        query: str,
        elements: list[dict[str, Any]],
    ) -> LocatorMatch | None:
        """Find exact case-insensitive match."""
        query_lower = query.lower().strip()
        
        for elem in elements:
            if elem["text"].lower().strip() == query_lower:
                return self._create_match(elem, 1.0, "exact", query)
        
        return None
    
    def _fuzzy_match(
        self,
        query: str,
        elements: list[dict[str, Any]],
    ) -> LocatorMatch | None:
        """Find fuzzy match using multiple algorithms."""
        texts = [e["text"] for e in elements]
        
        if not texts:
            return None
        
        # Use rapidfuzz for fast fuzzy matching
        result = process.extractOne(
            query,
            texts,
            scorer=fuzz.WRatio,
            score_cutoff=self._fuzzy_threshold * 100,
        )
        
        if result:
            matched_text, score, index = result
            return self._create_match(
                elements[index],
                score / 100.0,
                "fuzzy",
                query,
            )
        
        return None
    
    def _semantic_match(
        self,
        query: str,
        elements: list[dict[str, Any]],
    ) -> LocatorMatch | None:
        """Find match using synonyms and semantic similarity."""
        query_lower = query.lower().strip()
        
        # Check synonyms
        synonyms = self._get_synonyms(query_lower)
        
        for elem in elements:
            text_lower = elem["text"].lower().strip()
            
            # Check if text matches any synonym
            if text_lower in synonyms:
                return self._create_match(elem, 0.85, "semantic", query)
            
            # Check expanded abbreviations
            expanded = self._expand_abbreviation(elem["text"])
            if expanded.lower() == query_lower:
                return self._create_match(elem, 0.9, "semantic", query)
        
        return None
    
    def _get_synonyms(self, word: str) -> set[str]:
        """Get synonyms for a word."""
        synonyms = {word}
        
        for key, values in self._synonyms.items():
            if word == key or word in values:
                synonyms.add(key)
                synonyms.update(values)
        
        return synonyms
    
    def _expand_abbreviation(self, text: str) -> str:
        """Expand known abbreviations."""
        for abbr, full in self._abbreviations.items():
            if abbr in text:
                text = text.replace(abbr, full)
        return text
    
    def _create_match(
        self,
        elem: dict[str, Any],
        confidence: float,
        match_type: str,
        query: str,
    ) -> LocatorMatch:
        """Create a LocatorMatch from element dict."""
        return LocatorMatch(
            text=elem["text"],
            confidence=confidence,
            x=elem["x"],
            y=elem["y"],
            width=elem["width"],
            height=elem["height"],
            center_x=elem["x"] + elem["width"] // 2,
            center_y=elem["y"] + elem["height"] // 2,
            match_type=match_type,
            original_query=query,
        )
    
    # =========================================================================
    # Contextual Matching
    # =========================================================================
    
    def find_relative(
        self,
        anchor_query: str,
        direction: Literal["above", "below", "left", "right"],
        elements: list[OCRBox] | list[dict[str, Any]],
        target_query: str | None = None,
    ) -> LocatorMatch | None:
        """
        Find element relative to anchor.
        
        Args:
            anchor_query: Text of anchor element
            direction: Direction from anchor
            elements: OCR results
            target_query: Optional text filter for target
            
        Returns:
            Nearest element in given direction
        """
        normalized = self._normalize_elements(elements)
        
        # Find anchor
        anchor = self.find(anchor_query, normalized)
        if not anchor:
            return None
        
        # Filter elements by direction
        candidates = []
        for elem in normalized:
            if self._is_in_direction(anchor, elem, direction):
                if target_query:
                    if fuzz.ratio(target_query.lower(), elem["text"].lower()) < 50:
                        continue
                candidates.append(elem)
        
        if not candidates:
            return None
        
        # Find nearest
        nearest = min(candidates, key=lambda e: self._distance(anchor, e))
        return self._create_match(nearest, 0.8, "contextual", f"{anchor_query} -> {direction}")
    
    def _is_in_direction(
        self,
        anchor: LocatorMatch,
        elem: dict[str, Any],
        direction: str,
    ) -> bool:
        """Check if element is in given direction from anchor."""
        elem_cx = elem["x"] + elem["width"] // 2
        elem_cy = elem["y"] + elem["height"] // 2
        
        if direction == "above":
            return elem_cy < anchor.center_y
        elif direction == "below":
            return elem_cy > anchor.center_y
        elif direction == "left":
            return elem_cx < anchor.center_x
        elif direction == "right":
            return elem_cx > anchor.center_x
        return False
    
    def _distance(self, anchor: LocatorMatch, elem: dict[str, Any]) -> float:
        """Calculate distance between anchor and element."""
        elem_cx = elem["x"] + elem["width"] // 2
        elem_cy = elem["y"] + elem["height"] // 2
        return ((anchor.center_x - elem_cx) ** 2 + (anchor.center_y - elem_cy) ** 2) ** 0.5
