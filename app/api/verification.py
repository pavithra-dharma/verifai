"""
Verification API endpoints
"""

from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Request
import structlog

from app.models.case_models import VerificationStage
from app.services.firestore_service import FirestoreService
from app.services.verification_service import VerificationService

logger = structlog.get_logger(__name__)
router = APIRouter()


def get_firestore_service(request: Request) -> FirestoreService:
    """Dependency to get Firestore service from app state"""
    return request.app.state.firestore


def get_verification_service(request: Request) -> VerificationService:
    """Dependency to get Verification service"""
    settings = request.app.state.settings
    return VerificationService(settings)


@router.post("/case/{case_id}/run-complete")
async def run_complete_verification(
    case_id: str,
    firestore: FirestoreService = Depends(get_firestore_service),
    verification_service: VerificationService = Depends(get_verification_service)
):
    """Run complete verification workflow for a case"""
    try:
        # Get case
        case = await firestore.get_case_by_id(case_id)
        if not case:
            raise HTTPException(status_code=404, detail="Case not found")
        
        logger.info("Starting complete verification workflow", case_id=case_id)
        
        # Run complete verification
        verification_results = await verification_service.run_complete_verification(case, firestore)
        
        # Format response
        results_summary = {}
        for stage, result in verification_results.items():
            results_summary[stage] = {
                "status": result.status,
                "score": result.score,
                "confidence": result.confidence,
                "checks_performed": result.checks_performed,
                "issues_found": result.issues_found,
                "recommendations": result.recommendations
            }
        
        logger.info("Complete verification workflow completed", 
                   case_id=case_id,
                   overall_status=case.overall_verification_status)
        
        return {
            "success": True,
            "case_id": case_id,
            "verification_results": results_summary,
            "overall_status": case.overall_verification_status,
            "message": "Complete verification workflow completed"
        }
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Failed to run complete verification", case_id=case_id, error=str(e))
        raise HTTPException(status_code=500, detail=f"Verification workflow failed: {str(e)}")


@router.post("/case/{case_id}/stage/{stage}")
async def run_verification_stage(
    case_id: str,
    stage: str,
    firestore: FirestoreService = Depends(get_firestore_service),
    verification_service: VerificationService = Depends(get_verification_service)
):
    """Run a specific verification stage for a case"""
    try:
        # Get case
        case = await firestore.get_case_by_id(case_id)
        if not case:
            raise HTTPException(status_code=404, detail="Case not found")
        
        # Validate stage
        try:
            verification_stage = VerificationStage(stage)
        except ValueError:
            raise HTTPException(
                status_code=400, 
                detail=f"Invalid verification stage: {stage}"
            )
        
        logger.info("Starting verification stage", case_id=case_id, stage=stage)
        
        # Run verification stage
        result = await verification_service.run_verification_stage(
            case, verification_stage, firestore
        )
        
        logger.info("Verification stage completed", 
                   case_id=case_id, 
                   stage=stage,
                   status=result.status)
        
        return {
            "success": True,
            "case_id": case_id,
            "stage": stage,
            "result": {
                "status": result.status,
                "score": result.score,
                "confidence": result.confidence,
                "details": result.details,
                "checks_performed": result.checks_performed,
                "issues_found": result.issues_found,
                "recommendations": result.recommendations,
                "processed_at": result.processed_at.isoformat()
            },
            "message": f"Verification stage '{stage}' completed"
        }
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Failed to run verification stage", 
                    case_id=case_id, 
                    stage=stage, 
                    error=str(e))
        raise HTTPException(status_code=500, detail=f"Verification stage failed: {str(e)}")


@router.get("/case/{case_id}")
async def get_case_verification_results(
    case_id: str,
    firestore: FirestoreService = Depends(get_firestore_service)
):
    """Get all verification results for a case"""
    try:
        # Get case
        case = await firestore.get_case_by_id(case_id)
        if not case:
            raise HTTPException(status_code=404, detail="Case not found")
        
        # Format verification results
        verification_results = {}
        for stage_name, result in case.verification_results.items():
            verification_results[stage_name] = {
                "status": result.status,
                "score": result.score,
                "confidence": result.confidence,
                "details": result.details,
                "checks_performed": result.checks_performed,
                "issues_found": result.issues_found,
                "recommendations": result.recommendations,
                "processed_at": result.processed_at.isoformat() if result.processed_at else None
            }
        
        return {
            "case_id": case_id,
            "overall_verification_status": case.overall_verification_status,
            "completion_percentage": case.calculate_completion_percentage(),
            "is_ready_for_review": case.is_ready_for_review(),
            "verification_results": verification_results,
            "risk_assessment": case.risk_assessment.dict() if case.risk_assessment else None
        }
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Failed to get verification results", case_id=case_id, error=str(e))
        raise HTTPException(status_code=500, detail="Failed to retrieve verification results")


@router.get("/stages")
async def get_verification_stages():
    """Get list of available verification stages"""
    return {
        "stages": [
            {
                "name": stage.value,
                "display_name": stage.value.replace("_", " ").title(),
                "description": get_stage_description(stage)
            }
            for stage in VerificationStage
        ]
    }


@router.get("/case/{case_id}/summary")
async def get_verification_summary(
    case_id: str,
    firestore: FirestoreService = Depends(get_firestore_service)
):
    """Get a summary of verification results for a case"""
    try:
        # Get case
        case = await firestore.get_case_by_id(case_id)
        if not case:
            raise HTTPException(status_code=404, detail="Case not found")
        
        # Calculate summary metrics
        total_stages = len(VerificationStage)
        completed_stages = len([
            result for result in case.verification_results.values()
            if result.status in ["passed", "failed", "review_required"]
        ])
        
        passed_stages = len([
            result for result in case.verification_results.values()
            if result.status == "passed"
        ])
        
        failed_stages = len([
            result for result in case.verification_results.values()
            if result.status == "failed"
        ])
        
        review_required_stages = len([
            result for result in case.verification_results.values()
            if result.status == "review_required"
        ])
        
        # Get all issues
        all_issues = []
        all_recommendations = []
        
        for result in case.verification_results.values():
            all_issues.extend(result.issues_found)
            all_recommendations.extend(result.recommendations)
        
        # Calculate overall score
        stage_scores = [
            result.score for result in case.verification_results.values()
            if result.score is not None
        ]
        
        overall_score = sum(stage_scores) / len(stage_scores) if stage_scores else 0.0
        
        return {
            "case_id": case_id,
            "overall_status": case.overall_verification_status,
            "overall_score": overall_score,
            "completion_percentage": case.calculate_completion_percentage(),
            "is_ready_for_review": case.is_ready_for_review(),
            "stage_summary": {
                "total_stages": total_stages,
                "completed_stages": completed_stages,
                "passed_stages": passed_stages,
                "failed_stages": failed_stages,
                "review_required_stages": review_required_stages
            },
            "risk_level": case.risk_level.value if case.risk_level else None,
            "risk_score": case.risk_assessment.overall_score if case.risk_assessment else None,
            "total_issues": len(all_issues),
            "critical_issues": [
                issue for issue in all_issues 
                if any(keyword in issue.lower() for keyword in ["critical", "sanctions", "failed"])
            ],
            "recommendations": list(set(all_recommendations)),  # Remove duplicates
            "last_updated": case.updated_at.isoformat() if case.updated_at else None
        }
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Failed to get verification summary", case_id=case_id, error=str(e))
        raise HTTPException(status_code=500, detail="Failed to get verification summary")


def get_stage_description(stage: VerificationStage) -> str:
    """Get description for verification stage"""
    descriptions = {
        VerificationStage.IDENTITY_VERIFICATION: "Verify customer identity through document authentication and consistency checks",
        VerificationStage.FINANCIAL_DUE_DILIGENCE: "Analyze financial documents, income verification, and asset validation",
        VerificationStage.ENHANCED_DUE_DILIGENCE: "Screen against PEP lists, sanctions databases, and adverse media",
        VerificationStage.RISK_ASSESSMENT: "Calculate comprehensive risk score based on all verification results"
    }
    
    return descriptions.get(stage, "Unknown verification stage")