"""
Configuration management for KYC Agent
"""

from typing import Optional
from pydantic import Field, validator
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Application settings"""
    
    # Application settings
    APP_NAME: str = "KYC Agent"
    APP_VERSION: str = "1.0.0"
    DEBUG: bool = False
    HOST: str = "0.0.0.0"
    PORT: int = 8080
    
    # Security settings
    SECRET_KEY: str = Field(..., description="Secret key for JWT tokens")
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    
    # Google Cloud settings
    GOOGLE_CLOUD_PROJECT: str = Field(..., description="Google Cloud Project ID")
    GOOGLE_APPLICATION_CREDENTIALS: Optional[str] = Field(
        None, 
        description="Path to Google Cloud service account key file"
    )
    
    # Firestore settings
    FIRESTORE_DATABASE: str = "(default)"
    
    # Google Cloud Storage settings
    GCS_BUCKET_NAME: str = Field(..., description="GCS bucket for document storage")
    
    # Document AI settings
    DOC_AI_PROJECT_ID: str = Field(..., description="Document AI project ID")
    DOC_AI_LOCATION: str = "us"
    DOC_AI_PROCESSOR_ID: str = Field(..., description="Document AI processor ID")
    
    # Vertex AI settings
    VERTEX_AI_PROJECT_ID: str = Field(..., description="Vertex AI project ID")
    VERTEX_AI_LOCATION: str = "us-central1"
    
    # Email integration settings
    EMAIL_IMAP_SERVER: str = Field(..., description="IMAP server for email fetching")
    EMAIL_IMAP_PORT: int = 993
    EMAIL_USERNAME: str = Field(..., description="Email username")
    EMAIL_PASSWORD: str = Field(..., description="Email password")
    EMAIL_USE_SSL: bool = True
    EMAIL_FOLDER: str = "INBOX"
    
    # Risk assessment settings
    RISK_SCORE_WEIGHTS: dict = Field(
        default={
            "identity_verification": 0.25,
            "financial_due_diligence": 0.35,
            "enhanced_due_diligence": 0.25,
            "document_authenticity": 0.15
        }
    )
    
    # Processing settings
    MAX_DOCUMENT_SIZE_MB: int = 50
    ALLOWED_DOCUMENT_TYPES: list = Field(
        default=["pdf", "jpg", "jpeg", "png", "tiff", "doc", "docx"]
    )
    
    # Logging settings
    LOG_LEVEL: str = "INFO"
    LOG_FORMAT: str = "json"
    
    # Database settings
    REDIS_URL: Optional[str] = None
    
    # Background task settings
    CELERY_BROKER_URL: Optional[str] = None
    CELERY_RESULT_BACKEND: Optional[str] = None
    
    # API rate limiting
    RATE_LIMIT_REQUESTS_PER_MINUTE: int = 60
    
    # Monitoring and observability
    ENABLE_METRICS: bool = True
    METRICS_PORT: int = 9090
    
    @validator("GOOGLE_CLOUD_PROJECT")
    def validate_gcp_project(cls, v):
        if not v:
            raise ValueError("GOOGLE_CLOUD_PROJECT is required")
        return v
    
    @validator("SECRET_KEY")
    def validate_secret_key(cls, v):
        if len(v) < 32:
            raise ValueError("SECRET_KEY must be at least 32 characters long")
        return v
    
    @validator("ALLOWED_DOCUMENT_TYPES")
    def validate_document_types(cls, v):
        allowed_types = ["pdf", "jpg", "jpeg", "png", "tiff", "doc", "docx", "txt"]
        for doc_type in v:
            if doc_type.lower() not in allowed_types:
                raise ValueError(f"Document type {doc_type} is not supported")
        return [t.lower() for t in v]
    
    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"
        case_sensitive = True


# Global settings instance
settings = Settings()