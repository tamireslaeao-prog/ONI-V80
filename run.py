"""
OMEGA NEURAL INTERFACE (ONI) v2.0
Main Application Entrypoint
"""
import sys
from pathlib import Path

# Load environment variables first
from dotenv import load_dotenv
load_dotenv(override=True)

# Add app directory to path
sys.path.insert(0, str(Path(__file__).parent))


def main():
    """Start the ONI server."""
    import uvicorn
    from app.core.config import settings
    
    uvicorn.run(
        "app.main:app",
        host=settings.api.host,
        port=settings.api.port,
        reload=settings.debug,
        log_level="info",
    )


if __name__ == "__main__":
    main()
