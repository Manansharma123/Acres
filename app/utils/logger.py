"""Logging utility for the application."""

import logging
import sys
from pathlib import Path
from typing import Optional

from app.core.config import get_settings

def setup_logger(name: str, level: Optional[str] = None) -> logging.Logger:
    """Set up a logger with proper formatting."""
    if level is None:
        try:
            settings = get_settings()
            level = settings.LOG_LEVEL
        except:
            level = "INFO"
    
    logger = logging.getLogger(name)
    
    # Avoid adding multiple handlers
    if logger.handlers:
        return logger
    
    logger.setLevel(getattr(logging, level.upper()))
    
    # Create formatter
    formatter = logging.Formatter(
        '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )
    
    # Console handler
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(formatter)
    logger.addHandler(console_handler)
    
    # File handler (optional)
    log_dir = Path("logs")
    if not log_dir.exists():
        log_dir.mkdir(exist_ok=True)
    
    file_handler = logging.FileHandler(log_dir / "app.log")
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)
    
    return logger