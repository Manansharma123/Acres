"""Application configuration management."""

import os
from functools import lru_cache
from typing import Optional

from pydantic import Field
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""
    
    # LLM Configuration
    GOOGLE_API_KEY: str = Field(default="", description="Google Gemini API key")
    LLM_MODEL: str = Field(default="gemini-2.0-flash-exp", description="Gemini model to use")
    
    # Google Maps API
    GOOGLE_MAPS_API_KEY: str = Field(default="", description="Google Maps API key")
    
    # Meeting API Configuration
    MEETING_API_BASE_URL: str = Field(
        default="https://api.mrproptek.com/user/api/v1/meeting",
        description="Meeting API base URL"
    )
    MEETING_API_TOKEN: str = Field(default="", description="Meeting API authentication token")
    DEFAULT_USER_ID: str = Field(default="", description="Default user ID for meeting bookings")
    DEFAULT_PROJECT_ID: str = Field(default="", description="Default project ID for meeting bookings")
    
    # Google Calendar API Configuration
    GOOGLE_CALENDAR_SERVICE_ACCOUNT_FILE: str = Field(default="", description="Path to Google Calendar service account JSON file")
    GOOGLE_CALENDAR_ID: str = Field(default="primary", description="Google Calendar ID to use for scheduling")
    GOOGLE_CALENDAR_TIMEZONE: str = Field(default="Asia/Kolkata", description="Timezone for calendar events")
    
    # SMTP Email Configuration
    SMTP_SERVER: str = Field(default="smtp.gmail.com", description="SMTP server hostname")
    SMTP_PORT: int = Field(default=587, description="SMTP server port")
    SMTP_EMAIL: str = Field(default="", description="SMTP sender email address")
    SMTP_PASSWORD: str = Field(default="", description="SMTP sender email password")
    SMTP_USE_TLS: bool = Field(default=True, description="Use TLS for SMTP connection")
    
    # Database Configuration
    DATABASE_URL: str = Field(default="sqlite:///./proptek.db", description="Database URL")
    VECTOR_DB_PATH: str = Field(default="./vector_store", description="Vector database path")
    
    # Application Configuration
    APP_HOST: str = Field(default="0.0.0.0", description="Application host")
    APP_PORT: int = Field(default=8000, description="Application port")
    LOG_LEVEL: str = Field(default="INFO", description="Logging level")
    DEV_MODE: bool = Field(default=True, description="Development mode")
    
    # WebSocket Configuration
    WS_MAX_CONNECTIONS: int = Field(default=100, description="Maximum WebSocket connections")
    SESSION_TIMEOUT: int = Field(default=3600, description="Session timeout in seconds")
    
    # RAG Configuration
    CHUNK_SIZE: int = Field(default=500, description="Document chunk size")
    CHUNK_OVERLAP: int = Field(default=50, description="Document chunk overlap")
    TOP_K_DOCUMENTS: int = Field(default=5, description="Number of documents to retrieve")
    EMBEDDING_MODEL: str = Field(default="all-MiniLM-L6-v2", description="Embedding model")
    TFIDF_MAX_FEATURES: int = Field(default=50000, description="Maximum features for TF-IDF vectorizer")
    EMBEDDING_BATCH_SIZE: int = Field(default=32, description="Batch size for embedding computation")
    SHORTLIST_K: int = Field(default=50, description="Number of documents to shortlist with TF-IDF")
    SEMANTIC_WEIGHT: float = Field(default=0.8, description="Weight for semantic similarity in hybrid scoring")
    
    UPLOAD_DIR: str = os.getenv("UPLOAD_DIR", "data/uploads")
    MAX_FILE_SIZE: int = int(os.getenv("MAX_FILE_SIZE", "10485760"))
    
    # API Rate Limiting
    GOOGLE_MAPS_RATE_LIMIT: int = Field(default=100, description="Google Maps API rate limit")
    MEETING_API_RATE_LIMIT: int = Field(default=50, description="Meeting API rate limit")
    
    class Config:
        env_file = ".env"
        case_sensitive = True


@lru_cache()
def get_settings() -> Settings:
    """Get cached settings instance."""
    return Settings()
