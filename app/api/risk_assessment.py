"""
Risk Assessment API endpoints
"""

from fastapi import APIRouter, Depends, HTTPException, Request
import structlog

from app.services.firestore_service import FirestoreService

logger = structlog.get_logger(__name__)
router = APIRouter()


def get_firestore_service(request: Request) -> FirestoreService:
    """Dependency to get Firestore service from app state"""
    return request.app.state.firestore


@router.get("/case/{case_id}")
async def get_case_risk_assessment(
    case_id: str,
    firestore: FirestoreService = Depends(get_firestore_service)
):
    """Get risk assessment for a specific case"""
    try:
        # Get case
        case = await firestore.get_case_by_id(case_id)
        if not case:
            raise HTTPException(status_code=404, detail="Case not found")
        
        if not case.risk_assessment:
            raise HTTPException(status_code=404, detail="Risk assessment not yet performed")
        
        risk_assessment = case.risk_assessment
        
        return {
            "case_id": case_id,
            "risk_assessment": {
                "overall_score": risk_assessment.overall_score,
                "risk_level": risk_assessment.risk_level.value,
                "factors": risk_assessment.factors,
                "geographic_risk": risk_assessment.geographic_risk,
                "customer_type_risk": risk_assessment.customer_type_risk,
                "transaction_risk": risk_assessment.transaction_risk,
                "pep_sanctions_risk": risk_assessment.pep_sanctions_risk,
                "adverse_media_risk": risk_assessment.adverse_media_risk,
                "calculated_at": risk_assessment.calculated_at.isoformat()
            },
            "risk_interpretation": {
                "level_description": get_risk_level_description(risk_assessment.risk_level.value),
                "score_interpretation": get_score_interpretation(risk_assessment.overall_score),
                "recommendations": get_risk_recommendations(risk_assessment.risk_level.value)
            }
        }
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Failed to get risk assessment", case_id=case_id, error=str(e))
        raise HTTPException(status_code=500, detail="Failed to retrieve risk assessment")


@router.put("/case/{case_id}")
async def update_risk_assessment(
    case_id: str,
    risk_data: dict,
    firestore: FirestoreService = Depends(get_firestore_service)
):
    """Update risk assessment for a case"""
    try:
        # Get case
        case = await firestore.get_case_by_id(case_id)
        if not case:
            raise HTTPException(status_code=404, detail="Case not found")
        
        # Update risk assessment
        update_data = {"risk_assessment": risk_data}
        await firestore.update_case(case_id, update_data)
        
        logger.info("Risk assessment updated", case_id=case_id)
        
        return {
            "success": True,
            "case_id": case_id,
            "message": "Risk assessment updated successfully"
        }
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Failed to update risk assessment", case_id=case_id, error=str(e))
        raise HTTPException(status_code=500, detail="Failed to update risk assessment")


@router.get("/statistics")
async def get_risk_statistics(
    firestore: FirestoreService = Depends(get_firestore_service)
):
    """Get risk assessment statistics across all cases"""
    try:
        # Get all cases with risk assessments
        cases = await firestore.get_cases(limit=1000)  # Adjust limit as needed
        
        risk_stats = {
            "total_cases": len(cases),
            "risk_distribution": {
                "low": 0,
                "medium": 0,
                "high": 0,
                "critical": 0
            },
            "average_risk_score": 0.0,
            "cases_by_customer_type": {},
            "high_risk_factors": {}
        }
        
        total_score = 0.0
        scored_cases = 0
        
        for case in cases:
            if case.risk_assessment:
                risk_level = case.risk_assessment.risk_level.value
                risk_stats["risk_distribution"][risk_level] += 1
                
                total_score += case.risk_assessment.overall_score
                scored_cases += 1
                
                # Count by customer type
                customer_type = case.customer_type.value
                if customer_type not in risk_stats["cases_by_customer_type"]:
                    risk_stats["cases_by_customer_type"][customer_type] = {
                        "total": 0,
                        "low": 0,
                        "medium": 0,
                        "high": 0,
                        "critical": 0
                    }
                
                risk_stats["cases_by_customer_type"][customer_type]["total"] += 1
                risk_stats["cases_by_customer_type"][customer_type][risk_level] += 1
                
                # Analyze risk factors for high-risk cases
                if risk_level in ["high", "critical"]:
                    for factor, value in case.risk_assessment.factors.items():
                        if factor not in risk_stats["high_risk_factors"]:
                            risk_stats["high_risk_factors"][factor] = {
                                "count": 0,
                                "average_value": 0.0
                            }
                        
                        risk_stats["high_risk_factors"][factor]["count"] += 1
                        current_avg = risk_stats["high_risk_factors"][factor]["average_value"]
                        count = risk_stats["high_risk_factors"][factor]["count"]
                        risk_stats["high_risk_factors"][factor]["average_value"] = (
                            (current_avg * (count - 1) + value) / count
                        )
        
        # Calculate average risk score
        if scored_cases > 0:
            risk_stats["average_risk_score"] = total_score / scored_cases
        
        return risk_stats
    
    except Exception as e:
        logger.error("Failed to get risk statistics", error=str(e))
        raise HTTPException(status_code=500, detail="Failed to retrieve risk statistics")


@router.get("/levels")
async def get_risk_levels():
    """Get information about risk levels"""
    return {
        "risk_levels": {
            "low": {
                "score_range": "0-30",
                "description": "Low risk customer with standard monitoring requirements",
                "color": "#28a745",
                "monitoring_frequency": "Annual"
            },
            "medium": {
                "score_range": "31-60",
                "description": "Medium risk customer requiring enhanced monitoring",
                "color": "#ffc107",
                "monitoring_frequency": "Semi-Annual"
            },
            "high": {
                "score_range": "61-80",
                "description": "High risk customer requiring frequent monitoring and additional controls",
                "color": "#fd7e14",
                "monitoring_frequency": "Quarterly"
            },
            "critical": {
                "score_range": "81-100",
                "description": "Critical risk customer requiring immediate attention and continuous monitoring",
                "color": "#dc3545",
                "monitoring_frequency": "Continuous"
            }
        },
        "risk_factors": {
            "identity_risk": "Risk from identity verification issues",
            "financial_risk": "Risk from financial due diligence findings",
            "edd_risk": "Risk from enhanced due diligence screening",
            "geographic_risk": "Risk based on customer's geographic location",
            "customer_type_risk": "Risk inherent to the customer type",
            "transaction_risk": "Risk from transaction patterns",
            "pep_sanctions_risk": "Risk from PEP or sanctions screening",
            "adverse_media_risk": "Risk from adverse media findings"
        }
    }


def get_risk_level_description(risk_level: str) -> str:
    """Get detailed description for risk level"""
    descriptions = {
        "low": "Customer presents minimal risk and can be managed with standard monitoring procedures. Regular annual reviews are sufficient.",
        "medium": "Customer presents moderate risk requiring enhanced monitoring. Semi-annual reviews and additional documentation may be required.",
        "high": "Customer presents significant risk requiring frequent monitoring, enhanced due diligence, and senior management approval for onboarding.",
        "critical": "Customer presents unacceptable risk levels. Immediate escalation required and continuous monitoring if relationship proceeds."
    }
    
    return descriptions.get(risk_level, "Unknown risk level")


def get_score_interpretation(score: float) -> str:
    """Get interpretation of risk score"""
    if score <= 30:
        return "Low risk - Standard procedures apply"
    elif score <= 60:
        return "Medium risk - Enhanced monitoring required"
    elif score <= 80:
        return "High risk - Additional controls and frequent reviews needed"
    else:
        return "Critical risk - Immediate escalation and continuous monitoring required"


def get_risk_recommendations(risk_level: str) -> list:
    """Get recommendations based on risk level"""
    recommendations = {
        "low": [
            "Maintain standard monitoring procedures",
            "Conduct annual KYC reviews",
            "Monitor for significant changes in customer profile"
        ],
        "medium": [
            "Implement enhanced monitoring procedures",
            "Conduct semi-annual KYC reviews",
            "Require additional documentation for large transactions",
            "Monitor transaction patterns more closely"
        ],
        "high": [
            "Require senior management approval",
            "Conduct quarterly comprehensive reviews",
            "Implement transaction monitoring alerts",
            "Require enhanced documentation",
            "Consider exit strategy if risk cannot be mitigated"
        ],
        "critical": [
            "IMMEDIATE escalation to compliance team",
            "Consider declining the customer relationship",
            "If relationship proceeds, continuous monitoring required",
            "Board-level approval may be required",
            "File suspicious activity reports as appropriate",
            "Implement maximum controls and restrictions"
        ]
    }
    
    return recommendations.get(risk_level, ["Unknown risk level"])