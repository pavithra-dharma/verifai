"""
Cases API endpoints
"""

from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Request, Query
import structlog

from app.models.case_models import (
    Case, CaseCreateRequest, CaseUpdateRequest, CaseResponse,
    CaseStatus, RiskLevel, DashboardStats
)
from app.services.firestore_service import FirestoreService

logger = structlog.get_logger(__name__)
router = APIRouter()


def get_firestore_service(request: Request) -> FirestoreService:
    """Dependency to get Firestore service from app state"""
    return request.app.state.firestore


@router.get("/dashboard-stats", response_model=DashboardStats)
async def get_dashboard_stats(
    firestore: FirestoreService = Depends(get_firestore_service)
):
    """Get dashboard statistics"""
    try:
        stats = await firestore.get_dashboard_stats()
        return stats
    except Exception as e:
        logger.error("Failed to get dashboard stats", error=str(e))
        raise HTTPException(status_code=500, detail="Failed to retrieve dashboard statistics")


@router.get("/", response_model=List[CaseResponse])
async def get_cases(
    status: Optional[CaseStatus] = Query(None, description="Filter by case status"),
    assigned_to: Optional[str] = Query(None, description="Filter by assigned user"),
    risk_level: Optional[RiskLevel] = Query(None, description="Filter by risk level"),
    limit: int = Query(50, ge=1, le=100, description="Maximum number of cases to return"),
    offset: int = Query(0, ge=0, description="Number of cases to skip"),
    firestore: FirestoreService = Depends(get_firestore_service)
):
    """Get list of cases with optional filtering"""
    try:
        cases = await firestore.get_cases(
            status=status,
            assigned_to=assigned_to,
            risk_level=risk_level,
            limit=limit,
            offset=offset
        )
        
        return [CaseResponse.from_case(case) for case in cases]
    
    except Exception as e:
        logger.error("Failed to get cases", error=str(e))
        raise HTTPException(status_code=500, detail="Failed to retrieve cases")


@router.get("/search", response_model=List[CaseResponse])
async def search_cases(
    q: str = Query(..., min_length=2, description="Search query"),
    firestore: FirestoreService = Depends(get_firestore_service)
):
    """Search cases by customer name, email, or case ID"""
    try:
        cases = await firestore.search_cases(q)
        return [CaseResponse.from_case(case) for case in cases]
    
    except Exception as e:
        logger.error("Failed to search cases", query=q, error=str(e))
        raise HTTPException(status_code=500, detail="Failed to search cases")


@router.get("/{case_id}", response_model=CaseResponse)
async def get_case(
    case_id: str,
    firestore: FirestoreService = Depends(get_firestore_service)
):
    """Get case by ID"""
    try:
        case = await firestore.get_case_by_id(case_id)
        
        if not case:
            raise HTTPException(status_code=404, detail="Case not found")
        
        return CaseResponse.from_case(case)
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Failed to get case", case_id=case_id, error=str(e))
        raise HTTPException(status_code=500, detail="Failed to retrieve case")


@router.post("/", response_model=CaseResponse)
async def create_case(
    case_request: CaseCreateRequest,
    firestore: FirestoreService = Depends(get_firestore_service)
):
    """Create a new KYC case"""
    try:
        # Generate case ID (you might want to implement a more sophisticated ID generation)
        import uuid
        case_id = f"KYC-{str(uuid.uuid4())[:8].upper()}"
        
        # Create case object
        case = Case(
            case_id=case_id,
            customer=case_request.customer,
            customer_type=case_request.customer_type,
            priority=case_request.priority,
            tags=case_request.tags,
            required_documents=case_request.required_documents,
            status=CaseStatus.PENDING
        )
        
        # Save to Firestore
        case_db_id = await firestore.create_case(case)
        case.id = case_db_id
        
        logger.info("Case created successfully", case_id=case_id, customer=case_request.customer.name)
        
        return CaseResponse.from_case(case)
    
    except Exception as e:
        logger.error("Failed to create case", error=str(e))
        raise HTTPException(status_code=500, detail="Failed to create case")


@router.post("/refined", response_model=CaseResponse)
async def create_case(
        case_request: CaseCreateRequest,
        firestore: FirestoreService = Depends(get_firestore_service)
):
    """Create a new KYC case"""
    try:
        # Generate case ID (you might want to implement a more sophisticated ID generation)
        import uuid
        case_id = f"KYC-{str(uuid.uuid4())[:8].upper()}"
        # Create case object
        case = Case(
            case_id=case_id,
            customer=case_request.customer,
            customer_type=case_request.customer_type,
            priority=case_request.priority,
            tags=case_request.tags,
            required_documents=case_request.required_documents,
            status=CaseStatus.PENDING
        )

        # Save to Firestore
        case_db_id = await firestore.create_case(case)
        case.id = case_db_id

        logger.info("Case created successfully", case_id=case_id, customer=case_request.customer.name)
        CaseResponse.from_case(case)

        return

    except Exception as e:
        logger.error("Failed to create case", error=str(e))
        raise HTTPException(status_code=500, detail="Failed to create case")



@router.put("/{case_id}", response_model=CaseResponse)
async def update_case(
    case_id: str,
    case_update: CaseUpdateRequest,
    firestore: FirestoreService = Depends(get_firestore_service)
):
    """Update case information"""
    try:
        # Get existing case
        case = await firestore.get_case_by_id(case_id)
        if not case:
            raise HTTPException(status_code=404, detail="Case not found")
        
        # Prepare update data
        update_data = {}
        
        if case_update.status is not None:
            update_data["status"] = case_update.status.value
        
        if case_update.priority is not None:
            update_data["priority"] = case_update.priority
        
        if case_update.assigned_to is not None:
            update_data["assigned_to"] = case_update.assigned_to
        
        if case_update.tags is not None:
            update_data["tags"] = case_update.tags
        
        # Update in Firestore
        await firestore.update_case(case_id, update_data)
        
        # Get updated case
        updated_case = await firestore.get_case_by_id(case_id)
        
        logger.info("Case updated successfully", case_id=case_id)
        
        return CaseResponse.from_case(updated_case)
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Failed to update case", case_id=case_id, error=str(e))
        raise HTTPException(status_code=500, detail="Failed to update case")


@router.post("/{case_id}/start-processing")
async def start_case_processing(
    case_id: str,
    firestore: FirestoreService = Depends(get_firestore_service)
):
    """Start processing a case"""
    try:
        case = await firestore.get_case_by_id(case_id)
        if not case:
            raise HTTPException(status_code=404, detail="Case not found")
        
        if case.status != CaseStatus.PENDING:
            raise HTTPException(
                status_code=400, 
                detail=f"Case cannot be processed. Current status: {case.status.value}"
            )
        
        # Update case status
        await firestore.update_case(case_id, {"status": CaseStatus.PROCESSING.value})
        
        # TODO: Trigger document processing and verification workflow
        
        logger.info("Case processing started", case_id=case_id)
        
        return {"message": "Case processing started", "case_id": case_id}
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Failed to start case processing", case_id=case_id, error=str(e))
        raise HTTPException(status_code=500, detail="Failed to start case processing")


@router.post("/{case_id}/approve")
async def approve_case(
    case_id: str,
    approval_data: dict,
    firestore: FirestoreService = Depends(get_firestore_service)
):
    """Approve a case"""
    try:
        case = await firestore.get_case_by_id(case_id)
        if not case:
            raise HTTPException(status_code=404, detail="Case not found")
        
        # Update case with approval
        update_data = {
            "status": CaseStatus.APPROVED.value,
            "decision": "approved",
            "decision_reason": approval_data.get("reason", ""),
            "decision_by": approval_data.get("approved_by", "system"),
            "decision_at": "datetime.utcnow()"  # Firestore will handle the timestamp
        }
        
        await firestore.update_case(case_id, update_data)
        
        logger.info("Case approved", case_id=case_id, approved_by=approval_data.get("approved_by"))
        
        return {"message": "Case approved successfully", "case_id": case_id}
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Failed to approve case", case_id=case_id, error=str(e))
        raise HTTPException(status_code=500, detail="Failed to approve case")


@router.post("/{case_id}/reject")
async def reject_case(
    case_id: str,
    rejection_data: dict,
    firestore: FirestoreService = Depends(get_firestore_service)
):
    """Reject a case"""
    try:
        case = await firestore.get_case_by_id(case_id)
        if not case:
            raise HTTPException(status_code=404, detail="Case not found")
        
        # Update case with rejection
        update_data = {
            "status": CaseStatus.REJECTED.value,
            "decision": "rejected",
            "decision_reason": rejection_data.get("reason", ""),
            "decision_by": rejection_data.get("rejected_by", "system"),
            "decision_at": "datetime.utcnow()"  # Firestore will handle the timestamp
        }
        
        await firestore.update_case(case_id, update_data)
        
        logger.info("Case rejected", case_id=case_id, rejected_by=rejection_data.get("rejected_by"))
        
        return {"message": "Case rejected", "case_id": case_id}
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Failed to reject case", case_id=case_id, error=str(e))
        raise HTTPException(status_code=500, detail="Failed to reject case")


@router.get("/{case_id}/audit-trail")
async def get_case_audit_trail(
    case_id: str,
    firestore: FirestoreService = Depends(get_firestore_service)
):
    """Get audit trail for a case"""
    try:
        case = await firestore.get_case_by_id(case_id)
        if not case:
            raise HTTPException(status_code=404, detail="Case not found")
        
        audit_trail = await firestore.get_case_audit_trail(case_id)
        
        return {
            "case_id": case_id,
            "audit_trail": audit_trail
        }
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Failed to get case audit trail", case_id=case_id, error=str(e))
        raise HTTPException(status_code=500, detail="Failed to retrieve audit trail")


@router.post("/batch-process")
async def batch_process_cases(
    firestore: FirestoreService = Depends(get_firestore_service)
):
    """Process multiple pending cases in batch"""
    try:
        # Get pending cases
        pending_cases = await firestore.get_cases(status=CaseStatus.PENDING, limit=10)
        
        processed_count = 0
        
        for case in pending_cases:
            try:
                # Start processing each case
                await firestore.update_case(case.id, {"status": CaseStatus.PROCESSING.value})
                processed_count += 1
                
                # TODO: Trigger document processing workflow for each case
                
            except Exception as case_error:
                logger.error("Failed to process case in batch", case_id=case.id, error=str(case_error))
        
        logger.info("Batch processing completed", processed_count=processed_count)
        
        return {
            "message": "Batch processing initiated",
            "casesProcessed": processed_count
        }
    
    except Exception as e:
        logger.error("Failed to run batch processing", error=str(e))
        raise HTTPException(status_code=500, detail="Failed to run batch processing")