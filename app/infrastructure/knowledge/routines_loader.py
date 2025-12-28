"""
ONI v3.0 - Routines Loader
Loads and indexes automation routines from JSON files.
"""

import json
from pathlib import Path
from dataclasses import dataclass
from difflib import SequenceMatcher
import structlog

logger = structlog.get_logger()


@dataclass
class Routine:
    """A single automation routine."""
    objetivo: str
    acao_visual: str
    passos: list[str]
    atalhos_alternativos: list[str]
    validacao: str
    
    def to_prompt_text(self) -> str:
        """Convert routine to text for LLM prompt."""
        steps = "\n".join(f"  {i+1}. {p}" for i, p in enumerate(self.passos))
        alt = ""
        if self.atalhos_alternativos:
            alt = f"\n  Alternativas: {', '.join(self.atalhos_alternativos)}"
        return f"📋 {self.objetivo}\n{steps}{alt}"


class RoutinesLoader:
    """
    Loads and indexes automation routines from JSON files.
    
    Provides fast lookup of relevant routines based on:
    - Keywords (CorelDRAW, Photoshop, Windows)
    - Objective similarity
    - Action type (criar, abrir, salvar, etc.)
    """
    
    def __init__(self, routines_dir: str | Path | None = None):
        """
        Initialize routines loader.
        
        Args:
            routines_dir: Directory containing JSON files. Defaults to project root.
        """
        if routines_dir is None:
            # Default to project root
            routines_dir = Path(__file__).parent.parent.parent.parent
        self._routines_dir = Path(routines_dir)
        self._routines: list[Routine] = []
        self._by_app: dict[str, list[Routine]] = {
            "windows": [],
            "coreldraw": [],
            "photoshop": [],
            "general": [],
        }
        self._loaded = False
    
    async def initialize(self) -> None:
        """Load all routines from JSON files."""
        if self._loaded:
            return
        
        json_files = [
            "windows_routines_expanded (1).json",
            "advanced_automation_routines (1).json",
        ]
        
        for filename in json_files:
            filepath = self._routines_dir / filename
            if filepath.exists():
                await self._load_file(filepath)
        
        self._loaded = True
        logger.info(
            "routines_loaded",
            total=len(self._routines),
            windows=len(self._by_app["windows"]),
            coreldraw=len(self._by_app["coreldraw"]),
            photoshop=len(self._by_app["photoshop"]),
        )
    
    async def _load_file(self, filepath: Path) -> None:
        """Load routines from a single JSON file."""
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                data = json.load(f)
            
            # Handle different JSON structures
            routines_list = []
            if "rotinas_basicas_windows_corel_photoshop" in data:
                routines_list.extend(data["rotinas_basicas_windows_corel_photoshop"])
            if "rotinas_avancadas_windows_corel_photoshop" in data:
                routines_list.extend(data["rotinas_avancadas_windows_corel_photoshop"])
            
            for item in routines_list:
                if "objetivo" not in item:
                    continue
                
                routine = Routine(
                    objetivo=item.get("objetivo", ""),
                    acao_visual=item.get("acao_visual", ""),
                    passos=item.get("passos", []),
                    atalhos_alternativos=item.get("atalhos_alternativos", []),
                    validacao=item.get("validacao", ""),
                )
                self._routines.append(routine)
                
                # Index by app
                obj_lower = routine.objetivo.lower()
                if "[coreldraw]" in obj_lower or "corel" in obj_lower:
                    self._by_app["coreldraw"].append(routine)
                elif "[photoshop]" in obj_lower or "photoshop" in obj_lower:
                    self._by_app["photoshop"].append(routine)
                elif any(kw in obj_lower for kw in ["windows", "explorador", "prompt", "gerenciador"]):
                    self._by_app["windows"].append(routine)
                else:
                    self._by_app["general"].append(routine)
            
            logger.debug("routines_file_loaded", file=filepath.name, count=len(routines_list))
            
        except Exception as e:
            logger.warning("routines_file_failed", file=filepath.name, error=str(e))
    
    def find_relevant(
        self,
        query: str,
        apps: list[str] | None = None,
        limit: int = 5,
    ) -> list[Routine]:
        """
        Find routines relevant to a query.
        
        Args:
            query: The goal or task description
            apps: Filter by app names (coreldraw, photoshop, windows)
            limit: Maximum number of routines to return
            
        Returns:
            List of relevant routines, sorted by relevance
        """
        if not self._loaded:
            return []
        
        query_lower = query.lower()
        
        # Determine which apps to search
        search_apps = []
        if apps:
            search_apps = apps
        else:
            # Auto-detect from query
            if "corel" in query_lower:
                search_apps.append("coreldraw")
            if "photoshop" in query_lower:
                search_apps.append("photoshop")
            if not search_apps:
                search_apps = ["general", "windows"]
        
        # Collect candidates
        candidates: list[Routine] = []
        for app in search_apps:
            candidates.extend(self._by_app.get(app, []))
        
        # Score by similarity
        scored = []
        for routine in candidates:
            score = self._similarity_score(query_lower, routine)
            if score > 0.1:  # Minimum threshold
                scored.append((score, routine))
        
        # Sort by score descending
        scored.sort(key=lambda x: x[0], reverse=True)
        
        return [r for _, r in scored[:limit]]
    
    def _similarity_score(self, query: str, routine: Routine) -> float:
        """Calculate similarity score between query and routine."""
        obj_lower = routine.objetivo.lower()
        
        # Exact keyword matches get high scores
        keywords = query.split()
        keyword_matches = sum(1 for kw in keywords if kw in obj_lower)
        keyword_score = keyword_matches / max(len(keywords), 1)
        
        # Sequence matcher for fuzzy matching
        seq_score = SequenceMatcher(None, query, obj_lower).ratio()
        
        # Combine scores
        return keyword_score * 0.6 + seq_score * 0.4
    
    def get_prompt_context(self, query: str, limit: int = 3) -> str:
        """
        Get routines formatted for LLM prompt injection.
        
        Args:
            query: The current goal
            limit: Max routines to include
            
        Returns:
            Formatted string for prompt injection
        """
        routines = self.find_relevant(query, limit=limit)
        
        if not routines:
            return ""
        
        lines = ["# Relevant Shortcuts/Routines:"]
        for routine in routines:
            lines.append(routine.to_prompt_text())
        
        return "\n".join(lines)


# Global singleton
_loader: RoutinesLoader | None = None


async def get_routines_loader() -> RoutinesLoader:
    """Get the global routines loader instance."""
    global _loader
    if _loader is None:
        _loader = RoutinesLoader()
        await _loader.initialize()
    return _loader
