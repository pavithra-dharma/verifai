"""
KYC Case models and data structures
"""

from datetime import datetime
from enum import Enum
from typing import Dict, List, Optional, Any
from pydantic import BaseModel, Field, validator


class CaseStatus(str, Enum):
    """Case status enumeration"""
    PENDING = "pending"
    PROCESSING = "processing"
    REVIEW_REQUIRED = "review_required"
    APPROVED = "approved"
    REJECTED = "rejected"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class CustomerType(str, Enum):
    """Customer type enumeration"""
    UHNW = "uhnw"  # Ultra High Net Worth
    PRIVATE_BANK = "private_bank"
    CORPORATE = "corporate"
    INDIVIDUAL = "individual"
    TRUST = "trust"
    FOUNDATION = "foundation"


class RiskLevel(str, Enum):
    """Risk level enumeration"""
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class VerificationStage(str, Enum):
    """Verification stage enumeration"""
    IDENTITY_VERIFICATION = "identity_verification"
    FINANCIAL_DUE_DILIGENCE = "financial_due_diligence"
    ENHANCED_DUE_DILIGENCE = "enhanced_due_diligence"
    RISK_ASSESSMENT = "risk_assessment"


class DocumentType(str, Enum):
    """Document type enumeration"""
    PASSPORT = "passport"
    DRIVER_LICENSE = "driver_license"
    NATIONAL_ID = "national_id"
    UTILITY_BILL = "utility_bill"
    BANK_STATEMENT = "bank_statement"
    TAX_RETURN = "tax_return"
    FINANCIAL_STATEMENT = "financial_statement"
    SOURCE_OF_WEALTH = "source_of_wealth"
    INCORPORATION_DOCS = "incorporation_docs"
    OTHER = "other"


class Customer(BaseModel):
    """Customer information model"""
    id: Optional[str] = None
    name: str
    email: str
    phone: Optional[str] = None
    date_of_birth: Optional[datetime] = None
    nationality: Optional[str] = None
    address: Optional[Dict[str, str]] = None
    customer_type: CustomerType
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)


class Document(BaseModel):
    """Document model"""
    id: Optional[str] = None
    case_id: str
    filename: str
    document_type: DocumentType
    content_type: str
    file_size: int
    gcs_path: str
    extracted_data: Optional[Dict[str, Any]] = None
    confidence_score: Optional[float] = None
    processed: bool = False
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)


class VerificationResult(BaseModel):
    """Verification result model"""
    stage: VerificationStage
    status: str  # passed, failed, pending
    score: Optional[float] = None
    confidence: Optional[float] = None
    details: Dict[str, Any] = Field(default_factory=dict)
    checks_performed: List[str] = Field(default_factory=list)
    issues_found: List[str] = Field(default_factory=list)
    recommendations: List[str] = Field(default_factory=list)
    processed_at: datetime = Field(default_factory=datetime.utcnow)


class RiskAssessment(BaseModel):
    """Risk assessment model"""
    overall_score: float = Field(ge=0, le=100)
    risk_level: RiskLevel
    factors: Dict[str, float] = Field(default_factory=dict)
    geographic_risk: Optional[float] = None
    customer_type_risk: Optional[float] = None
    transaction_risk: Optional[float] = None
    pep_sanctions_risk: Optional[float] = None
    adverse_media_risk: Optional[float] = None
    calculated_at: datetime = Field(default_factory=datetime.utcnow)
    
    @validator("overall_score")
    def validate_score(cls, v):
        if not 0 <= v <= 100:
            raise ValueError("Risk score must be between 0 and 100")
        return v


class CaseNote(BaseModel):
    """Case note model"""
    id: Optional[str] = None
    case_id: str
    author: str
    content: str
    note_type: str = "general"  # general, system, review, decision
    created_at: datetime = Field(default_factory=datetime.utcnow)


class AuditEntry(BaseModel):
    """Audit trail entry model"""
    id: Optional[str] = None
    case_id: str
    action: str
    user_id: str
    user_name: str
    details: Dict[str, Any] = Field(default_factory=dict)
    ip_address: Optional[str] = None
    user_agent: Optional[str] = None
    timestamp: datetime = Field(default_factory=datetime.utcnow)


class Case(BaseModel):
    """Main KYC Case model"""
    id: Optional[str] = None
    case_id: str  # Human-readable case identifier
    customer: Customer
    status: CaseStatus = CaseStatus.PENDING
    customer_type: CustomerType
    risk_level: Optional[RiskLevel] = None
    priority: str = "normal"  # low, normal, high, urgent
    
    # Documents and processing
    documents: List[Document] = Field(default_factory=list)
    required_documents: List[DocumentType] = Field(default_factory=list)
    missing_documents: List[DocumentType] = Field(default_factory=list)
    
    # Verification results
    verification_results: Dict[str, VerificationResult] = Field(default_factory=dict)
    overall_verification_status: str = "pending"
    
    # Risk assessment
    risk_assessment: Optional[RiskAssessment] = None
    
    # Case management
    assigned_to: Optional[str] = None
    assigned_at: Optional[datetime] = None
    reviewer: Optional[str] = None
    reviewed_at: Optional[datetime] = None
    decision: Optional[str] = None  # approved, rejected
    decision_reason: Optional[str] = None
    decision_by: Optional[str] = None
    decision_at: Optional[datetime] = None
    
    # Timestamps
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)
    completed_at: Optional[datetime] = None
    
    # Metadata
    source: str = "manual"  # manual, email, api
    tags: List[str] = Field(default_factory=list)
    
    @validator("case_id")
    def validate_case_id(cls, v):
        if not v or len(v) < 3:
            raise ValueError("Case ID must be at least 3 characters long")
        return v.upper()
    
    def add_document(self, document: Document) -> None:
        """Add a document to the case"""
        document.case_id = self.id or self.case_id
        self.documents.append(document)
        self.updated_at = datetime.utcnow()
    
    def update_verification_result(self, stage: VerificationStage, result: VerificationResult) -> None:
        """Update verification result for a specific stage"""
        self.verification_results[stage.value] = result
        self.updated_at = datetime.utcnow()
        
        # Update overall verification status
        self._update_overall_verification_status()
    
    def _update_overall_verification_status(self) -> None:
        """Update overall verification status based on individual stage results"""
        if not self.verification_results:
            self.overall_verification_status = "pending"
            return
        
        statuses = [result.status for result in self.verification_results.values()]
        
        if "failed" in statuses:
            self.overall_verification_status = "failed"
        elif all(status == "passed" for status in statuses):
            self.overall_verification_status = "passed"
        elif "pending" in statuses:
            self.overall_verification_status = "pending"
        else:
            self.overall_verification_status = "in_progress"
    
    def calculate_completion_percentage(self) -> int:
        """Calculate case completion percentage"""
        total_stages = len(VerificationStage)
        completed_stages = len([
            result for result in self.verification_results.values()
            if result.status in ["passed", "failed"]
        ])
        
        return int((completed_stages / total_stages) * 100)
    
    def is_ready_for_review(self) -> bool:
        """Check if case is ready for manual review"""
        return (
            self.overall_verification_status in ["passed", "failed"] and
            self.risk_assessment is not None and
            self.status == CaseStatus.PROCESSING
        )


# Request/Response models for API
class CaseCreateRequest(BaseModel):
    """Request model for creating a new case"""
    customer: Customer
    customer_type: CustomerType
    priority: str = "normal"
    tags: List[str] = Field(default_factory=list)
    required_documents: List[DocumentType] = Field(default_factory=list)


class CaseUpdateRequest(BaseModel):
    """Request model for updating a case"""
    status: Optional[CaseStatus] = None
    priority: Optional[str] = None
    assigned_to: Optional[str] = None
    tags: Optional[List[str]] = None
    notes: Optional[str] = None


class CaseResponse(BaseModel):
    """Response model for case data"""
    case: Case
    completion_percentage: int
    is_ready_for_review: bool
    
    @classmethod
    def from_case(cls, case: Case):
        return cls(
            case=case,
            completion_percentage=case.calculate_completion_percentage(),
            is_ready_for_review=case.is_ready_for_review()
        )


class DashboardStats(BaseModel):
    """Dashboard statistics model"""
    active_cases: int = 0
    pending_review: int = 0
    completed: int = 0
    high_risk: int = 0
    recent_cases: List[Case] = Field(default_factory=list)
    risk_distribution: Dict[str, int] = Field(default_factory=dict)
    processing_trends: Dict[str, Any] = Field(default_factory=dict)