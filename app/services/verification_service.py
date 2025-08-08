"""
KYC Verification service implementing multi-stage verification workflow
"""

import asyncio
from typing import Dict, List, Any, Tuple, Optional
from datetime import datetime
import structlog

from app.models.case_models import (
    Case, VerificationStage, VerificationResult, 
    DocumentType, RiskAssessment, RiskLevel
)
from app.services.firestore_service import FirestoreService
from app.utils.config import Settings

logger = structlog.get_logger(__name__)


class VerificationService:
    """Service for handling KYC verification workflows"""
    
    def __init__(self, settings: Settings):
        self.settings = settings
        self.verification_stages = [
            VerificationStage.IDENTITY_VERIFICATION,
            VerificationStage.FINANCIAL_DUE_DILIGENCE,
            VerificationStage.ENHANCED_DUE_DILIGENCE,
            VerificationStage.RISK_ASSESSMENT
        ]
    
    async def run_complete_verification(
        self, 
        case: Case, 
        firestore: FirestoreService
    ) -> Dict[str, VerificationResult]:
        """Run complete verification workflow for a case"""
        try:
            logger.info("Starting complete verification", case_id=case.id)
            
            verification_results = {}
            
            for stage in self.verification_stages:
                try:
                    logger.info("Running verification stage", 
                               case_id=case.id, 
                               stage=stage.value)
                    
                    result = await self.run_verification_stage(case, stage, firestore)
                    verification_results[stage.value] = result
                    
                    # Update case with intermediate results
                    case.update_verification_result(stage, result)
                    await firestore.update_case(case.id, {
                        f"verification_results.{stage.value}": result.dict()
                    })
                    
                    logger.info("Verification stage completed", 
                               case_id=case.id, 
                               stage=stage.value,
                               status=result.status)
                
                except Exception as stage_error:
                    logger.error("Verification stage failed", 
                               case_id=case.id,
                               stage=stage.value, 
                               error=str(stage_error))
                    
                    # Create failed result
                    failed_result = VerificationResult(
                        stage=stage,
                        status="failed",
                        score=0.0,
                        confidence=0.0,
                        details={"error": str(stage_error)},
                        issues_found=[f"Stage failed: {str(stage_error)}"]
                    )
                    
                    verification_results[stage.value] = failed_result
                    case.update_verification_result(stage, failed_result)
            
            # Calculate overall verification status
            overall_status = self._calculate_overall_status(verification_results)
            
            # Update case status
            await firestore.update_case(case.id, {
                "overall_verification_status": overall_status,
                "verification_results": {k: v.dict() for k, v in verification_results.items()},
                "updated_at": datetime.utcnow()
            })
            
            logger.info("Complete verification finished", 
                       case_id=case.id,
                       overall_status=overall_status)
            
            return verification_results
        
        except Exception as e:
            logger.error("Complete verification failed", case_id=case.id, error=str(e))
            raise
    
    async def run_verification_stage(
        self, 
        case: Case, 
        stage: VerificationStage,
        firestore: FirestoreService
    ) -> VerificationResult:
        """Run a specific verification stage"""
        try:
            if stage == VerificationStage.IDENTITY_VERIFICATION:
                return await self._run_identity_verification(case, firestore)
            elif stage == VerificationStage.FINANCIAL_DUE_DILIGENCE:
                return await self._run_financial_due_diligence(case, firestore)
            elif stage == VerificationStage.ENHANCED_DUE_DILIGENCE:
                return await self._run_enhanced_due_diligence(case, firestore)
            elif stage == VerificationStage.RISK_ASSESSMENT:
                return await self._run_risk_assessment(case, firestore)
            else:
                raise ValueError(f"Unknown verification stage: {stage}")
        
        except Exception as e:
            logger.error("Verification stage failed", 
                        case_id=case.id, 
                        stage=stage.value, 
                        error=str(e))
            raise
    
    async def _run_identity_verification(
        self, 
        case: Case, 
        firestore: FirestoreService
    ) -> VerificationResult:
        """Run identity verification checks"""
        checks_performed = []
        issues_found = []
        details = {}
        total_score = 0.0
        max_score = 0.0
        
        # Get case documents
        documents = await firestore.get_case_documents(case.id)
        
        # Check for required identity documents
        identity_docs = [
            doc for doc in documents 
            if doc.document_type in [
                DocumentType.PASSPORT, 
                DocumentType.DRIVER_LICENSE, 
                DocumentType.NATIONAL_ID
            ]
        ]
        
        if not identity_docs:
            issues_found.append("No identity documents found")
            return VerificationResult(
                stage=VerificationStage.IDENTITY_VERIFICATION,
                status="failed",
                score=0.0,
                confidence=0.0,
                details={"error": "No identity documents provided"},
                checks_performed=["document_presence"],
                issues_found=issues_found
            )
        
        # Document authenticity check
        checks_performed.append("document_authenticity")
        authenticity_score = await self._check_document_authenticity(identity_docs)
        total_score += authenticity_score * 40  # 40% weight
        max_score += 40
        details["authenticity_score"] = authenticity_score
        
        if authenticity_score < 0.7:
            issues_found.append("Low document authenticity confidence")
        
        # Address verification check
        address_docs = [
            doc for doc in documents 
            if doc.document_type == DocumentType.UTILITY_BILL
        ]
        
        checks_performed.append("address_verification")
        if address_docs:
            address_score = await self._check_address_verification(address_docs, case.customer)
            total_score += address_score * 30  # 30% weight
            max_score += 30
            details["address_score"] = address_score
            
            if address_score < 0.8:
                issues_found.append("Address verification concerns")
        else:
            issues_found.append("No address verification document provided")
            details["address_score"] = 0.0
            max_score += 30
        
        # Identity consistency check
        checks_performed.append("identity_consistency")
        consistency_score = await self._check_identity_consistency(identity_docs, case.customer)
        total_score += consistency_score * 30  # 30% weight
        max_score += 30
        details["consistency_score"] = consistency_score
        
        if consistency_score < 0.8:
            issues_found.append("Identity information inconsistencies found")
        
        # Calculate final score
        final_score = total_score / max_score if max_score > 0 else 0.0
        confidence = min(0.9, final_score + 0.1)  # Cap confidence at 0.9
        
        # Determine status
        if final_score >= 0.8 and not issues_found:
            status = "passed"
        elif final_score >= 0.6:
            status = "review_required"
        else:
            status = "failed"
        
        # Generate recommendations
        recommendations = []
        if final_score < 0.8:
            recommendations.append("Manual review recommended for identity verification")
        if not address_docs:
            recommendations.append("Request additional address verification documents")
        
        return VerificationResult(
            stage=VerificationStage.IDENTITY_VERIFICATION,
            status=status,
            score=final_score,
            confidence=confidence,
            details=details,
            checks_performed=checks_performed,
            issues_found=issues_found,
            recommendations=recommendations
        )
    
    async def _run_financial_due_diligence(
        self, 
        case: Case, 
        firestore: FirestoreService
    ) -> VerificationResult:
        """Run financial due diligence checks"""
        checks_performed = []
        issues_found = []
        details = {}
        total_score = 0.0
        max_score = 0.0
        
        # Get case documents
        documents = await firestore.get_case_documents(case.id)
        
        # Get financial documents
        financial_docs = [
            doc for doc in documents 
            if doc.document_type in [
                DocumentType.BANK_STATEMENT, 
                DocumentType.TAX_RETURN,
                DocumentType.FINANCIAL_STATEMENT
            ]
        ]
        
        # Income verification
        checks_performed.append("income_verification")
        income_docs = [
            doc for doc in documents 
            if doc.document_type in [DocumentType.TAX_RETURN, DocumentType.BANK_STATEMENT]
        ]
        
        if income_docs:
            income_score = await self._verify_income_documents(income_docs)
            total_score += income_score * 40  # 40% weight
            max_score += 40
            details["income_verification_score"] = income_score
            
            if income_score < 0.7:
                issues_found.append("Income verification concerns")
        else:
            issues_found.append("No income verification documents provided")
            details["income_verification_score"] = 0.0
            max_score += 40
        
        # Asset validation
        checks_performed.append("asset_validation")
        asset_score = await self._validate_assets(financial_docs)
        total_score += asset_score * 35  # 35% weight
        max_score += 35
        details["asset_validation_score"] = asset_score
        
        if asset_score < 0.6:
            issues_found.append("Asset validation concerns")
        
        # Transaction analysis
        checks_performed.append("transaction_analysis")
        bank_statements = [
            doc for doc in documents 
            if doc.document_type == DocumentType.BANK_STATEMENT
        ]
        
        if bank_statements:
            transaction_score = await self._analyze_transactions(bank_statements)
            total_score += transaction_score * 25  # 25% weight
            max_score += 25
            details["transaction_analysis_score"] = transaction_score
            
            if transaction_score < 0.5:
                issues_found.append("Suspicious transaction patterns detected")
        else:
            issues_found.append("No bank statements for transaction analysis")
            details["transaction_analysis_score"] = 0.0
            max_score += 25
        
        # Calculate final score
        final_score = total_score / max_score if max_score > 0 else 0.0
        confidence = min(0.85, final_score + 0.1)
        
        # Determine status
        if final_score >= 0.75 and len(issues_found) <= 1:
            status = "passed"
        elif final_score >= 0.5:
            status = "review_required"
        else:
            status = "failed"
        
        # Generate recommendations
        recommendations = []
        if final_score < 0.75:
            recommendations.append("Manual financial review recommended")
        if not income_docs:
            recommendations.append("Request income verification documents")
        if not bank_statements:
            recommendations.append("Request recent bank statements")
        
        return VerificationResult(
            stage=VerificationStage.FINANCIAL_DUE_DILIGENCE,
            status=status,
            score=final_score,
            confidence=confidence,
            details=details,
            checks_performed=checks_performed,
            issues_found=issues_found,
            recommendations=recommendations
        )
    
    async def _run_enhanced_due_diligence(
        self, 
        case: Case, 
        firestore: FirestoreService
    ) -> VerificationResult:
        """Run enhanced due diligence checks"""
        checks_performed = []
        issues_found = []
        details = {}
        total_score = 100.0  # Start with full score and deduct for issues
        
        # PEP screening
        checks_performed.append("pep_screening")
        pep_result = await self._screen_pep(case.customer)
        details["pep_screening"] = pep_result
        
        if pep_result["is_pep"]:
            issues_found.append(f"Customer identified as PEP: {pep_result['reason']}")
            total_score -= 30
        
        # Sanctions screening
        checks_performed.append("sanctions_check")
        sanctions_result = await self._screen_sanctions(case.customer)
        details["sanctions_screening"] = sanctions_result
        
        if sanctions_result["is_sanctioned"]:
            issues_found.append(f"Customer found on sanctions list: {sanctions_result['list_name']}")
            total_score -= 50  # Major deduction for sanctions
        
        # Adverse media screening
        checks_performed.append("adverse_media_screening")
        media_result = await self._screen_adverse_media(case.customer)
        details["adverse_media_screening"] = media_result
        
        if media_result["adverse_found"]:
            issues_found.append(f"Adverse media found: {media_result['summary']}")
            total_score -= 20
        
        # Geographic risk assessment
        checks_performed.append("geographic_risk")
        geo_risk = await self._assess_geographic_risk(case.customer)
        details["geographic_risk"] = geo_risk
        
        if geo_risk["risk_level"] == "high":
            issues_found.append(f"High geographic risk: {geo_risk['reason']}")
            total_score -= 15
        elif geo_risk["risk_level"] == "medium":
            total_score -= 5
        
        # Normalize score
        final_score = max(0.0, min(1.0, total_score / 100.0))
        confidence = 0.9 if final_score > 0.8 else 0.7
        
        # Determine status
        if final_score >= 0.8 and not any("sanctioned" in issue.lower() for issue in issues_found):
            status = "passed"
        elif final_score >= 0.5 and not any("sanctioned" in issue.lower() for issue in issues_found):
            status = "review_required"
        else:
            status = "failed"
        
        # Generate recommendations
        recommendations = []
        if any("pep" in issue.lower() for issue in issues_found):
            recommendations.append("Enhanced monitoring required for PEP customer")
        if any("sanctioned" in issue.lower() for issue in issues_found):
            recommendations.append("IMMEDIATE ESCALATION: Customer on sanctions list")
        if any("adverse media" in issue.lower() for issue in issues_found):
            recommendations.append("Review adverse media findings")
        if geo_risk["risk_level"] in ["high", "medium"]:
            recommendations.append("Consider additional due diligence for geographic risk")
        
        return VerificationResult(
            stage=VerificationStage.ENHANCED_DUE_DILIGENCE,
            status=status,
            score=final_score,
            confidence=confidence,
            details=details,
            checks_performed=checks_performed,
            issues_found=issues_found,
            recommendations=recommendations
        )
    
    async def _run_risk_assessment(
        self, 
        case: Case, 
        firestore: FirestoreService
    ) -> VerificationResult:
        """Run comprehensive risk assessment"""
        checks_performed = ["risk_scoring", "profile_analysis"]
        issues_found = []
        details = {}
        
        # Get previous verification results
        previous_results = case.verification_results
        
        # Calculate weighted risk score
        risk_factors = {}
        total_weighted_score = 0.0
        
        # Identity verification weight
        identity_result = previous_results.get(VerificationStage.IDENTITY_VERIFICATION.value)
        if identity_result:
            identity_weight = self.settings.RISK_SCORE_WEIGHTS["identity_verification"]
            identity_factor = (1.0 - identity_result.score) * 100  # Invert score (higher score = lower risk)
            risk_factors["identity_risk"] = identity_factor
            total_weighted_score += identity_factor * identity_weight
        
        # Financial due diligence weight
        financial_result = previous_results.get(VerificationStage.FINANCIAL_DUE_DILIGENCE.value)
        if financial_result:
            financial_weight = self.settings.RISK_SCORE_WEIGHTS["financial_due_diligence"]
            financial_factor = (1.0 - financial_result.score) * 100
            risk_factors["financial_risk"] = financial_factor
            total_weighted_score += financial_factor * financial_weight
        
        # Enhanced due diligence weight
        edd_result = previous_results.get(VerificationStage.ENHANCED_DUE_DILIGENCE.value)
        if edd_result:
            edd_weight = self.settings.RISK_SCORE_WEIGHTS["enhanced_due_diligence"]
            edd_factor = (1.0 - edd_result.score) * 100
            risk_factors["edd_risk"] = edd_factor
            total_weighted_score += edd_factor * edd_weight
        
        # Additional risk factors
        customer_type_risk = self._assess_customer_type_risk(case.customer_type)
        risk_factors["customer_type_risk"] = customer_type_risk
        total_weighted_score += customer_type_risk * 0.1
        
        # Calculate final risk score (0-100, where 100 is highest risk)
        risk_score = min(100.0, total_weighted_score)
        
        # Determine risk level
        if risk_score <= 30:
            risk_level = RiskLevel.LOW
        elif risk_score <= 60:
            risk_level = RiskLevel.MEDIUM
        elif risk_score <= 80:
            risk_level = RiskLevel.HIGH
        else:
            risk_level = RiskLevel.CRITICAL
        
        # Create risk assessment
        risk_assessment = RiskAssessment(
            overall_score=risk_score,
            risk_level=risk_level,
            factors=risk_factors,
            customer_type_risk=customer_type_risk
        )
        
        # Update case with risk assessment
        await firestore.update_case(case.id, {
            "risk_assessment": risk_assessment.dict(),
            "risk_level": risk_level.value
        })
        
        # Identify issues based on risk level
        if risk_level == RiskLevel.CRITICAL:
            issues_found.append("CRITICAL risk level - immediate escalation required")
        elif risk_level == RiskLevel.HIGH:
            issues_found.append("HIGH risk level - enhanced monitoring required")
        
        # Generate recommendations
        recommendations = []
        if risk_level in [RiskLevel.HIGH, RiskLevel.CRITICAL]:
            recommendations.append("Enhanced monitoring and regular reviews required")
        if risk_score > 70:
            recommendations.append("Consider declining customer or requesting additional documentation")
        
        # Determine status based on risk level
        if risk_level == RiskLevel.CRITICAL:
            status = "failed"
        elif risk_level == RiskLevel.HIGH:
            status = "review_required"
        else:
            status = "passed"
        
        details.update({
            "risk_assessment": risk_assessment.dict(),
            "risk_factors": risk_factors,
            "risk_score": risk_score,
            "risk_level": risk_level.value
        })
        
        return VerificationResult(
            stage=VerificationStage.RISK_ASSESSMENT,
            status=status,
            score=1.0 - (risk_score / 100.0),  # Invert risk score to verification score
            confidence=0.85,
            details=details,
            checks_performed=checks_performed,
            issues_found=issues_found,
            recommendations=recommendations
        )
    
    # Helper methods for verification checks
    
    async def _check_document_authenticity(self, documents: List) -> float:
        """Check document authenticity based on Document AI confidence"""
        if not documents:
            return 0.0
        
        confidence_scores = [
            doc.confidence_score for doc in documents 
            if doc.confidence_score is not None
        ]
        
        return sum(confidence_scores) / len(confidence_scores) if confidence_scores else 0.5
    
    async def _check_address_verification(self, address_docs: List, customer) -> float:
        """Verify address consistency"""
        if not address_docs:
            return 0.0
        
        # Simple check based on document processing confidence
        # In production, you would cross-reference with address databases
        doc = address_docs[0]
        
        if doc.extracted_data:
            # Check if address information is present in extracted data
            entities = doc.extracted_data.get("entities", [])
            address_entities = [
                e for e in entities 
                if "address" in e.get("type", "").lower()
            ]
            
            if address_entities:
                # Return average confidence of address entities
                confidences = [e.get("confidence", 0.5) for e in address_entities]
                return sum(confidences) / len(confidences)
        
        return 0.6  # Default moderate score
    
    async def _check_identity_consistency(self, identity_docs: List, customer) -> float:
        """Check consistency of identity information across documents"""
        if not identity_docs:
            return 0.0
        
        # Check for name consistency
        extracted_names = []
        for doc in identity_docs:
            if doc.extracted_data:
                entities = doc.extracted_data.get("entities", [])
                name_entities = [
                    e for e in entities 
                    if "name" in e.get("type", "").lower()
                ]
                extracted_names.extend([e.get("mention_text", "") for e in name_entities])
        
        if extracted_names:
            # Simple name similarity check
            customer_name_parts = set(customer.name.lower().split())
            match_scores = []
            
            for name in extracted_names:
                name_parts = set(name.lower().split())
                intersection = customer_name_parts.intersection(name_parts)
                union = customer_name_parts.union(name_parts)
                
                if union:
                    similarity = len(intersection) / len(union)
                    match_scores.append(similarity)
            
            return max(match_scores) if match_scores else 0.5
        
        return 0.7  # Default moderate score if no names extracted
    
    async def _verify_income_documents(self, income_docs: List) -> float:
        """Verify income documentation"""
        if not income_docs:
            return 0.0
        
        # Check document completeness and data extraction quality
        scores = []
        for doc in income_docs:
            score = doc.confidence_score or 0.5
            
            # Bonus for having extracted financial data
            if doc.extracted_data:
                entities = doc.extracted_data.get("entities", [])
                financial_entities = [
                    e for e in entities 
                    if any(term in e.get("type", "").lower() 
                          for term in ["amount", "income", "salary", "money"])
                ]
                
                if financial_entities:
                    score += 0.2  # Bonus for financial data
            
            scores.append(min(1.0, score))
        
        return sum(scores) / len(scores)
    
    async def _validate_assets(self, financial_docs: List) -> float:
        """Validate asset information"""
        if not financial_docs:
            return 0.0
        
        # Simple validation based on document quality and data extraction
        total_score = 0.0
        for doc in financial_docs:
            doc_score = doc.confidence_score or 0.5
            
            # Check for asset-related information
            if doc.extracted_data:
                tables = doc.extracted_data.get("tables", [])
                entities = doc.extracted_data.get("entities", [])
                
                # Bonus for having structured financial data
                if tables:
                    doc_score += 0.15
                if entities:
                    doc_score += 0.1
            
            total_score += min(1.0, doc_score)
        
        return total_score / len(financial_docs)
    
    async def _analyze_transactions(self, bank_statements: List) -> float:
        """Analyze transaction patterns for suspicious activity"""
        if not bank_statements:
            return 0.0
        
        # Simple analysis based on data extraction quality
        # In production, implement actual transaction pattern analysis
        scores = []
        
        for doc in bank_statements:
            score = doc.confidence_score or 0.5
            
            if doc.extracted_data:
                # Look for transaction-related entities
                entities = doc.extracted_data.get("entities", [])
                transaction_entities = [
                    e for e in entities 
                    if any(term in e.get("type", "").lower() 
                          for term in ["amount", "date", "transaction", "balance"])
                ]
                
                if transaction_entities:
                    score += 0.2
                
                # Check for tables (transaction listings)
                tables = doc.extracted_data.get("tables", [])
                if tables:
                    score += 0.15
            
            scores.append(min(1.0, score))
        
        return sum(scores) / len(scores)
    
    async def _screen_pep(self, customer) -> Dict[str, Any]:
        """Screen customer against PEP databases"""
        # Placeholder implementation
        # In production, integrate with actual PEP screening services
        return {
            "is_pep": False,
            "confidence": 0.95,
            "reason": "No PEP matches found",
            "sources_checked": ["internal_pep_list"]
        }
    
    async def _screen_sanctions(self, customer) -> Dict[str, Any]:
        """Screen customer against sanctions lists"""
        # Placeholder implementation
        # In production, integrate with OFAC, UN, EU sanctions lists
        return {
            "is_sanctioned": False,
            "confidence": 0.98,
            "list_name": None,
            "sources_checked": ["OFAC", "UN_Sanctions", "EU_Sanctions"]
        }
    
    async def _screen_adverse_media(self, customer) -> Dict[str, Any]:
        """Screen for adverse media coverage"""
        # Placeholder implementation
        # In production, integrate with news/media screening services
        return {
            "adverse_found": False,
            "confidence": 0.8,
            "summary": "No adverse media found",
            "sources_checked": ["news_apis", "media_databases"]
        }
    
    async def _assess_geographic_risk(self, customer) -> Dict[str, Any]:
        """Assess geographic risk based on customer location"""
        # Placeholder implementation
        # In production, use actual geographic risk databases
        return {
            "risk_level": "low",
            "confidence": 0.9,
            "reason": "Low-risk jurisdiction",
            "country_risk_score": 25
        }
    
    def _assess_customer_type_risk(self, customer_type) -> float:
        """Assess risk based on customer type"""
        risk_scores = {
            "individual": 10.0,
            "uhnw": 25.0,  # Higher risk due to complexity
            "private_bank": 30.0,
            "corporate": 35.0,
            "trust": 40.0,
            "foundation": 45.0
        }
        
        return risk_scores.get(customer_type.value.lower(), 20.0)
    
    def _calculate_overall_status(
        self, 
        verification_results: Dict[str, VerificationResult]
    ) -> str:
        """Calculate overall verification status"""
        if not verification_results:
            return "pending"
        
        statuses = [result.status for result in verification_results.values()]
        
        if "failed" in statuses:
            return "failed"
        elif "review_required" in statuses:
            return "review_required"
        elif all(status == "passed" for status in statuses):
            return "passed"
        else:
            return "in_progress"