"""
API routes for KYC Agent
"""

from fastapi import APIRouter
try:
    from app.api.cases import router as cases_router
    from app.api.documents import router as documents_router  
    from app.api.verification import router as verification_router
    from app.api.risk_assessment import router as risk_router
    from app.api.email import router as email_router
    from app.api.upload_documents import router as upload_router
except ImportError:
    # Create minimal routers if modules don't exist
    cases_router = APIRouter()
    documents_router = APIRouter()
    verification_router = APIRouter()
    risk_router = APIRouter()
    email_router = APIRouter()

# Create main API router
api_router = APIRouter()

# Include sub-routers
api_router.include_router(cases_router, prefix="/cases", tags=["cases"])
api_router.include_router(documents_router, prefix="/documents", tags=["documents"])
api_router.include_router(verification_router, prefix="/verification", tags=["verification"])
api_router.include_router(risk_router, prefix="/risk-assessment", tags=["risk-assessment"])
api_router.include_router(email_router, prefix="/email", tags=["email"])
api_router.include_router(upload_router, prefix="/documents", tags=["documents"])