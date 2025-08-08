"""
KYC Agent Backend Application
Main FastAPI application entry point
"""

import logging
import sys
from contextlib import asynccontextmanager
from typing import AsyncGenerator

import structlog
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse

try:
    from app.api.routes import api_router
    from app.services.firestore_service import FirestoreService
    from app.utils.config import Settings
except ImportError:
    # Fallback to minimal setup if dependencies are missing
    from fastapi import APIRouter
    from app.api.cases_minimal import router as cases_router
    
    api_router = APIRouter()
    api_router.include_router(cases_router, prefix="/cases", tags=["cases"])
    
    Settings = None
    FirestoreService = None

# Configure structured logging
structlog.configure(
    processors=[
        structlog.stdlib.filter_by_level,
        structlog.stdlib.add_logger_name,
        structlog.stdlib.add_log_level,
        structlog.stdlib.PositionalArgumentsFormatter(),
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
        structlog.processors.JSONRenderer()
    ],
    context_class=dict,
    logger_factory=structlog.stdlib.LoggerFactory(),
    cache_logger_on_first_use=True,
)

logger = structlog.get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Application lifespan context manager"""
    logger.info("Starting KYC Agent application")
    
    try:
        # Initialize services if available
        if Settings and FirestoreService:
            settings = Settings()
            app.state.settings = settings
            
            # Initialize Firestore
            firestore_service = FirestoreService(settings)
            await firestore_service.initialize()
            app.state.firestore = firestore_service
            
            logger.info("Application started with full services")
        else:
            logger.info("Application started in minimal mode (no Google Cloud services)")
        
        yield
        
    except Exception as e:
        logger.error("Failed to start application", error=str(e))
        # Don't exit in minimal mode, just log the error
        if Settings and FirestoreService:
            sys.exit(1)
        yield
    finally:
        logger.info("Shutting down KYC Agent application")


# Create FastAPI application
app = FastAPI(
    title="KYC Agent API",
    description="AI-Powered KYC Enhancement Agent Backend API",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan
)

# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:8000", "http://127.0.0.1:8000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Add trusted host middleware for security
app.add_middleware(
    TrustedHostMiddleware,
    allowed_hosts=["localhost", "127.0.0.1", "*.kyc-agent.local"]
)

# Include API routes
app.include_router(api_router, prefix="/api")


@app.get("/health")
async def health_check():
    """Health check endpoint"""
    return {
        "status": "healthy",
        "service": "KYC Agent Backend",
        "version": "1.0.0"
    }


@app.exception_handler(HTTPException)
async def http_exception_handler(request, exc: HTTPException):
    """Global HTTP exception handler"""
    logger.error(
        "HTTP exception occurred",
        status_code=exc.status_code,
        detail=exc.detail,
        url=str(request.url)
    )
    
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error": True,
            "message": exc.detail,
            "status_code": exc.status_code
        }
    )


@app.exception_handler(Exception)
async def general_exception_handler(request, exc: Exception):
    """Global exception handler for unhandled exceptions"""
    logger.error(
        "Unhandled exception occurred",
        error=str(exc),
        error_type=type(exc).__name__,
        url=str(request.url)
    )
    
    return JSONResponse(
        status_code=500,
        content={
            "error": True,
            "message": "An internal server error occurred",
            "status_code": 500
        }
    )


if __name__ == "__main__":
    import uvicorn
    
    # Load settings
    settings = Settings()
    
    # Run the application
    uvicorn.run(
        "main:app",
        host=settings.HOST,
        port=settings.PORT,
        reload=settings.DEBUG,
        log_config=None  # Use structlog instead
    )