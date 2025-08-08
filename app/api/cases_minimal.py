"""
Minimal Cases API endpoints for testing without Google Cloud
"""

from typing import List, Optional
from fastapi import APIRouter, HTTPException
from datetime import datetime
import uuid

router = APIRouter()

# Mock data for testing
MOCK_CASES = [
    {
        "case": {
            "id": "case1",
            "case_id": "KYC-20241201-ABC123",
            "customer": {
                "name": "John Doe",
                "email": "john.doe@example.com",
                "phone": "+1-555-0123",
                "customer_type": "individual"
            },
            "customer_type": "individual",
            "status": "pending",
            "risk_level": "low",
            "created_at": "2024-12-01T10:00:00Z",
            "updated_at": "2024-12-01T10:00:00Z",
            "overall_verification_status": "pending"
        },
        "completion_percentage": 25,
        "is_ready_for_review": False
    },
    {
        "case": {
            "id": "case2", 
            "case_id": "KYC-20241201-DEF456",
            "customer": {
                "name": "Jane Smith",
                "email": "jane.smith@example.com",
                "phone": "+1-555-0456",
                "customer_type": "uhnw"
            },
            "customer_type": "uhnw",
            "status": "processing",
            "risk_level": "medium",
            "created_at": "2024-12-01T09:00:00Z",
            "updated_at": "2024-12-01T11:30:00Z",
            "overall_verification_status": "in_progress"
        },
        "completion_percentage": 75,
        "is_ready_for_review": False
    },
    {
        "case": {
            "id": "case3",
            "case_id": "KYC-20241130-GHI789", 
            "customer": {
                "name": "Bob Johnson",
                "email": "bob.johnson@example.com",
                "phone": "+1-555-0789",
                "customer_type": "corporate"
            },
            "customer_type": "corporate",
            "status": "review_required",
            "risk_level": "high",
            "created_at": "2024-11-30T14:00:00Z",
            "updated_at": "2024-12-01T08:15:00Z",
            "overall_verification_status": "review_required"
        },
        "completion_percentage": 90,
        "is_ready_for_review": True
    }
]

DASHBOARD_STATS = {
    "stats": {
        "active_cases": 15,
        "pending_review": 5,
        "completed": 42,
        "high_risk": 3
    },
    "recent_cases": MOCK_CASES,
    "risk_distribution": {
        "low": 8,
        "medium": 5,
        "high": 2
    },
    "processing_trends": {
        "labels": ["2024-11-25", "2024-11-26", "2024-11-27", "2024-11-28", "2024-11-29", "2024-11-30", "2024-12-01"],
        "values": [5, 8, 6, 9, 12, 7, 10]
    }
}


@router.get("/dashboard-stats")
async def get_dashboard_stats():
    """Get dashboard statistics"""
    return DASHBOARD_STATS


@router.get("/")
async def get_cases(
    status: Optional[str] = None,
    assigned_to: Optional[str] = None, 
    risk_level: Optional[str] = None,
    limit: int = 50,
    offset: int = 0
):
    """Get list of cases with optional filtering"""
    cases = MOCK_CASES.copy()
    
    # Apply filters
    if status:
        cases = [case for case in cases if case["case"]["status"] == status]
    if risk_level:
        cases = [case for case in cases if case["case"]["risk_level"] == risk_level]
    
    # Apply pagination
    cases = cases[offset:offset + limit]
    
    return cases


@router.get("/search")
async def search_cases(q: str):
    """Search cases by customer name, email, or case ID"""
    cases = []
    query_lower = q.lower()
    
    for case in MOCK_CASES:
        if (query_lower in case["case"]["customer"]["name"].lower() or
            query_lower in case["case"]["customer"]["email"].lower() or
            query_lower in case["case"]["case_id"].lower()):
            cases.append(case)
    
    return cases


@router.get("/{case_id}")
async def get_case(case_id: str):
    """Get case by ID"""
    for case in MOCK_CASES:
        if case["case"]["id"] == case_id:
            return case
    
    raise HTTPException(status_code=404, detail="Case not found")


@router.post("/{case_id}/start-processing")
async def start_case_processing(case_id: str):
    """Start processing a case"""
    for case in MOCK_CASES:
        if case["case"]["id"] == case_id:
            case["case"]["status"] = "processing"
            case["case"]["updated_at"] = datetime.utcnow().isoformat() + "Z"
            return {"message": "Case processing started", "case_id": case_id}
    
    raise HTTPException(status_code=404, detail="Case not found")


@router.post("/")
async def create_case(case_data: dict):
    """Create a new KYC case"""
    new_case = {
        "case": {
            "id": str(uuid.uuid4()),
            "case_id": f"KYC-{datetime.now().strftime('%Y%m%d')}-{str(uuid.uuid4())[:6].upper()}",
            "customer": case_data.get("customer", {}),
            "customer_type": case_data.get("customer_type", "individual"),
            "status": "pending",
            "risk_level": None,
            "created_at": datetime.utcnow().isoformat() + "Z",
            "updated_at": datetime.utcnow().isoformat() + "Z",
            "overall_verification_status": "pending"
        },
        "completion_percentage": 0,
        "is_ready_for_review": False
    }
    
    MOCK_CASES.append(new_case)
    return new_case


@router.post("/{case_id}/approve")
async def approve_case(case_id: str, approval_data: dict):
    """Approve a case"""
    for case in MOCK_CASES:
        if case["case"]["id"] == case_id:
            case["case"]["status"] = "approved"
            case["case"]["updated_at"] = datetime.utcnow().isoformat() + "Z"
            return {"message": "Case approved successfully", "case_id": case_id}
    
    raise HTTPException(status_code=404, detail="Case not found")


@router.post("/{case_id}/reject")
async def reject_case(case_id: str, rejection_data: dict):
    """Reject a case"""
    for case in MOCK_CASES:
        if case["case"]["id"] == case_id:
            case["case"]["status"] = "rejected"  
            case["case"]["updated_at"] = datetime.utcnow().isoformat() + "Z"
            return {"message": "Case rejected", "case_id": case_id}
    
    raise HTTPException(status_code=404, detail="Case not found")


@router.get("/{case_id}/audit-trail")
async def get_case_audit_trail(case_id: str):
    """Get audit trail for a case"""
    # Mock audit trail data
    audit_trail = [
        {
            "id": "audit1",
            "action": "Case created",
            "user_name": "System",
            "details": "Case automatically created from email",
            "timestamp": "2024-12-01T10:00:00Z"
        },
        {
            "id": "audit2", 
            "action": "Document uploaded",
            "user_name": "John Analyst",
            "details": "Passport document uploaded",
            "timestamp": "2024-12-01T10:15:00Z"
        }
    ]
    
    return {"case_id": case_id, "audit_trail": audit_trail}


@router.post("/batch-process")
async def batch_process_cases():
    """Process multiple pending cases in batch"""
    pending_count = sum(1 for case in MOCK_CASES if case["case"]["status"] == "pending")
    
    return {
        "message": "Batch processing initiated",
        "casesProcessed": pending_count
    }