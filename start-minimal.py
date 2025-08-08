"""
Minimal startup script for KYC Agent backend
This version works without Google Cloud dependencies
"""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi import APIRouter
import uvicorn

# Import minimal cases API
from app.api.cases_minimal import router as cases_router
from app.api.onboarding import router as onboarding_router

# Create FastAPI application
app = FastAPI(
    title="KYC Agent API (Minimal)",
    description="AI-Powered KYC Enhancement Agent Backend API - Minimal Version",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc"
)

# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:8000", "http://127.0.0.1:8000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Create API router and include routes
api_router = APIRouter()
api_router.include_router(cases_router, prefix="/cases", tags=["cases"])
api_router.include_router(onboarding_router, prefix="/onboarding", tags=["onboarding"])

# Include API routes
app.include_router(api_router, prefix="/api")


@app.get("/health")
async def health_check():
    """Health check endpoint"""
    return {
        "status": "healthy",
        "service": "KYC Agent Backend (Minimal)",
        "version": "1.0.0"
    }


@app.get("/")
async def root():
    """Root endpoint"""
    return {
        "message": "KYC Agent Backend API (Minimal Mode)",
        "docs": "/docs",
        "health": "/health",
        "api": "/api"
    }


if __name__ == "__main__":
    print("🚀 Starting KYC Agent Backend (Minimal Mode)")
    print("📄 API Documentation: http://localhost:8080/docs")
    print("🏥 Health Check: http://localhost:8080/health")
    print("🎯 Frontend should connect to: http://localhost:8080/api")
    
    uvicorn.run(
        "start-minimal:app",
        host="127.0.0.1",
        port=8080,
        reload=True,
        log_level="info"
    )