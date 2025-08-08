"""
Onboarding API endpoints for front-office applications
This component allows external applications to submit KYC cases
"""

from typing import List, Optional, Dict, Any
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, EmailStr, validator
import logging
from datetime import datetime
import uuid
import json

logger = logging.getLogger(__name__)
router = APIRouter()

# Maximum file size (15MB as requested)
MAX_FILE_SIZE = 15 * 1024 * 1024  # 15MB in bytes
ALLOWED_FILE_TYPES = ['pdf', 'jpg', 'jpeg', 'png', 'tiff', 'doc', 'docx']


class CustomerDetails(BaseModel):
    """Customer details for KYC onboarding"""
    first_name: str
    last_name: str
    email: EmailStr
    phone: Optional[str] = None
    date_of_birth: Optional[str] = None  # Format: YYYY-MM-DD
    nationality: Optional[str] = None
    address: Optional[Dict[str, str]] = None
    customer_type: str = "individual"  # individual, corporate, uhnw
    source_system: Optional[str] = None  # Which system is submitting this
    reference_id: Optional[str] = None  # External reference ID
    
    @validator('customer_type')
    def validate_customer_type(cls, v):
        allowed_types = ['individual', 'corporate', 'uhnw', 'private_bank', 'trust', 'foundation']
        if v not in allowed_types:
            raise ValueError(f'Customer type must be one of: {allowed_types}')
        return v
    
    @validator('email')
    def validate_email(cls, v):
        if not v or '@' not in v:
            raise ValueError('Valid email address is required')
        return v.lower()


class DocumentMetadata(BaseModel):
    """Metadata for uploaded documents"""
    document_type: str
    description: Optional[str] = None
    document_number: Optional[str] = None  # For ID documents
    issue_date: Optional[str] = None
    expiry_date: Optional[str] = None
    issuing_authority: Optional[str] = None
    
    @validator('document_type')
    def validate_document_type(cls, v):
        allowed_types = [
            'passport', 'driver_license', 'national_id', 'utility_bill',
            'bank_statement', 'tax_return', 'financial_statement', 
            'source_of_wealth', 'incorporation_docs', 'other'
        ]
        if v not in allowed_types:
            raise ValueError(f'Document type must be one of: {allowed_types}')
        return v


class OnboardingRequest(BaseModel):
    """Complete onboarding request"""
    customer: CustomerDetails
    priority: str = "normal"  # low, normal, high, urgent
    auto_process: bool = True  # Whether to start processing immediately
    webhook_url: Optional[str] = None  # Callback URL for status updates
    metadata: Optional[Dict[str, Any]] = None  # Additional metadata


class OnboardingResponse(BaseModel):
    """Response from onboarding submission"""
    success: bool
    case_id: str
    kyc_case_id: str  # Human-readable case ID
    message: str
    status: str
    documents_received: int
    estimated_completion: Optional[str] = None
    tracking_url: Optional[str] = None


def validate_file(file: UploadFile) -> Dict[str, Any]:
    """Validate uploaded file"""
    errors = []
    
    # Check file size
    if hasattr(file, 'size') and file.size > MAX_FILE_SIZE:
        errors.append(f"File size ({file.size / (1024*1024):.1f}MB) exceeds 15MB limit")
    
    # Check file extension
    if file.filename:
        file_ext = file.filename.split('.')[-1].lower()
        if file_ext not in ALLOWED_FILE_TYPES:
            errors.append(f"File type '{file_ext}' not allowed. Allowed types: {ALLOWED_FILE_TYPES}")
    else:
        errors.append("Filename is required")
    
    # Check content type
    allowed_content_types = [
        'application/pdf', 'image/jpeg', 'image/jpg', 'image/png', 
        'image/tiff', 'application/msword',
        'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
    ]
    
    if file.content_type and file.content_type not in allowed_content_types:
        errors.append(f"Content type '{file.content_type}' not allowed")
    
    return {
        'valid': len(errors) == 0,
        'errors': errors,
        'size_mb': file.size / (1024*1024) if hasattr(file, 'size') else 0
    }


@router.post("/submit", response_model=OnboardingResponse)
async def submit_kyc_onboarding(
    customer_details: str = Form(..., description="JSON string of customer details"),
    documents_metadata: str = Form(..., description="JSON string array of document metadata"),
    files: List[UploadFile] = File(..., description="Document files (max 15MB each)"),
    priority: str = Form("normal", description="Processing priority"),
    auto_process: bool = Form(True, description="Start processing immediately"),
    webhook_url: Optional[str] = Form(None, description="Callback URL for status updates"),
    source_system: Optional[str] = Form(None, description="Source system identifier"),
    reference_id: Optional[str] = Form(None, description="External reference ID")
):
    """
    Submit customer details and documents for KYC processing
    
    This endpoint allows front-office applications to submit complete KYC cases
    including customer information and supporting documents.
    """
    try:
        # Parse JSON strings
        try:
            customer_data = json.loads(customer_details)
            docs_metadata = json.loads(documents_metadata)
        except json.JSONDecodeError as e:
            raise HTTPException(
                status_code=400, 
                detail=f"Invalid JSON format: {str(e)}"
            )
        
        # Validate customer details
        try:
            customer = CustomerDetails(**customer_data)
            if source_system:
                customer.source_system = source_system
            if reference_id:
                customer.reference_id = reference_id
        except ValueError as e:
            raise HTTPException(status_code=400, detail=f"Invalid customer details: {str(e)}")
        
        # Validate document metadata
        if len(docs_metadata) != len(files):
            raise HTTPException(
                status_code=400,
                detail="Number of document metadata entries must match number of files"
            )
        
        document_metadata = []
        for meta in docs_metadata:
            try:
                doc_meta = DocumentMetadata(**meta)
                document_metadata.append(doc_meta)
            except ValueError as e:
                raise HTTPException(status_code=400, detail=f"Invalid document metadata: {str(e)}")
        
        # Validate files
        file_validations = []
        total_size = 0
        
        for i, file in enumerate(files):
            # Read file to check size
            file_content = await file.read()
            file.size = len(file_content)  # Set size for validation
            await file.seek(0)  # Reset file pointer
            
            validation = validate_file(file)
            file_validations.append(validation)
            total_size += validation['size_mb']
            
            if not validation['valid']:
                raise HTTPException(
                    status_code=400,
                    detail=f"File {i+1} ({file.filename}): {', '.join(validation['errors'])}"
                )
        
        # Check total upload size (100MB total limit)
        if total_size > 100:
            raise HTTPException(
                status_code=400,
                detail=f"Total upload size ({total_size:.1f}MB) exceeds 100MB limit"
            )
        
        # Generate case IDs
        internal_case_id = str(uuid.uuid4())
        kyc_case_id = f"KYC-{datetime.now().strftime('%Y%m%d')}-{str(uuid.uuid4())[:8].upper()}"
        
        # Create KYC case
        kyc_case = {
            "id": internal_case_id,
            "case_id": kyc_case_id,
            "customer": {
                "name": f"{customer.first_name} {customer.last_name}",
                "email": customer.email,
                "phone": customer.phone,
                "date_of_birth": customer.date_of_birth,
                "nationality": customer.nationality,
                "address": customer.address,
                "customer_type": customer.customer_type
            },
            "customer_type": customer.customer_type,
            "status": "pending",
            "priority": priority,
            "source": "onboarding_api",
            "source_system": customer.source_system,
            "reference_id": customer.reference_id,
            "webhook_url": webhook_url,
            "created_at": datetime.utcnow().isoformat() + "Z",
            "updated_at": datetime.utcnow().isoformat() + "Z",
            "documents": []
        }
        
        # Process documents
        processed_documents = []
        for i, (file, metadata) in enumerate(zip(files, document_metadata)):
            try:
                # Read file content
                file_content = await file.read()
                
                # Create document record
                document = {
                    "id": str(uuid.uuid4()),
                    "case_id": internal_case_id,
                    "filename": file.filename,
                    "document_type": metadata.document_type,
                    "content_type": file.content_type,
                    "file_size": len(file_content),
                    "description": metadata.description,
                    "document_number": metadata.document_number,
                    "issue_date": metadata.issue_date,
                    "expiry_date": metadata.expiry_date,
                    "issuing_authority": metadata.issuing_authority,
                    "processed": False,
                    "created_at": datetime.utcnow().isoformat() + "Z"
                }
                
                # TODO: Upload to Google Cloud Storage
                # For now, we'll simulate the upload
                document["gcs_path"] = f"onboarding/{internal_case_id}/{file.filename}"
                
                processed_documents.append(document)
                
            except Exception as doc_error:
                logger.error(f"Failed to process document {file.filename}: {str(doc_error)}")
                raise HTTPException(
                    status_code=500,
                    detail=f"Failed to process document {file.filename}: {str(doc_error)}"
                )
        
        kyc_case["documents"] = processed_documents
        
        # TODO: Save to database (for now, we'll just log)
        logger.info(f"KYC case created via onboarding API: {kyc_case_id} for {customer.email} with {len(processed_documents)} documents")
        
        # Start processing if requested
        if auto_process:
            # TODO: Trigger processing workflow
            logger.info(f"Auto-processing started for case {kyc_case_id}")
            kyc_case["status"] = "processing"
        
        # Estimate completion time (business logic can be customized)
        estimated_completion = None
        if customer.customer_type == "individual":
            estimated_completion = "2-3 business days"
        elif customer.customer_type in ["corporate", "trust"]:
            estimated_completion = "5-7 business days"
        else:
            estimated_completion = "3-5 business days"
        
        # Generate tracking URL
        tracking_url = f"https://kyc-portal.example.com/track/{internal_case_id}"
        
        # Prepare response
        response = OnboardingResponse(
            success=True,
            case_id=internal_case_id,
            kyc_case_id=kyc_case_id,
            message="KYC case submitted successfully",
            status=kyc_case["status"],
            documents_received=len(processed_documents),
            estimated_completion=estimated_completion,
            tracking_url=tracking_url
        )
        
        # Send webhook notification if URL provided
        if webhook_url:
            # TODO: Send webhook notification
            logger.info(f"Webhook notification scheduled for {kyc_case_id} to {webhook_url}")
        
        return response
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to process onboarding request: {str(e)}")
        raise HTTPException(
            status_code=500,
            detail="Internal server error during KYC submission"
        )


@router.get("/status/{case_id}")
async def get_case_status(case_id: str):
    """
    Get the current status of a KYC case
    
    This endpoint allows front-office applications to check the status
    of previously submitted KYC cases.
    """
    try:
        # TODO: Fetch from database
        # For now, return mock data
        mock_status = {
            "case_id": case_id,
            "status": "processing",
            "progress_percentage": 65,
            "current_stage": "financial_due_diligence",
            "estimated_completion": "2024-12-03T15:00:00Z",
            "last_updated": datetime.utcnow().isoformat() + "Z",
            "documents_processed": 3,
            "documents_total": 4,
            "risk_level": "medium",
            "next_steps": [
                "Completing financial document analysis",
                "Enhanced due diligence screening",
                "Final risk assessment"
            ]
        }
        
        return mock_status
        
    except Exception as e:
        logger.error(f"Failed to get case status for {case_id}: {str(e)}")
        raise HTTPException(status_code=500, detail="Failed to retrieve case status")


@router.get("/document-types")
async def get_supported_document_types():
    """Get list of supported document types with descriptions"""
    return {
        "document_types": [
            {
                "type": "passport",
                "name": "Passport",
                "description": "International travel document",
                "required_fields": ["document_number", "issue_date", "expiry_date", "issuing_authority"]
            },
            {
                "type": "driver_license", 
                "name": "Driver's License",
                "description": "Government-issued driving license",
                "required_fields": ["document_number", "expiry_date", "issuing_authority"]
            },
            {
                "type": "national_id",
                "name": "National ID",
                "description": "Government-issued national identification",
                "required_fields": ["document_number", "issuing_authority"]
            },
            {
                "type": "utility_bill",
                "name": "Utility Bill",
                "description": "Proof of address document",
                "required_fields": ["issue_date"]
            },
            {
                "type": "bank_statement",
                "name": "Bank Statement",
                "description": "Official bank account statement",
                "required_fields": ["issue_date"]
            },
            {
                "type": "tax_return",
                "name": "Tax Return",
                "description": "Annual tax filing document",
                "required_fields": ["issue_date"]
            },
            {
                "type": "financial_statement",
                "name": "Financial Statement",
                "description": "Audited financial statements",
                "required_fields": ["issue_date"]
            },
            {
                "type": "source_of_wealth",
                "name": "Source of Wealth Documentation",
                "description": "Documentation explaining source of funds",
                "required_fields": []
            },
            {
                "type": "incorporation_docs",
                "name": "Incorporation Documents",
                "description": "Corporate registration and legal documents",
                "required_fields": ["issue_date", "issuing_authority"]
            },
            {
                "type": "other",
                "name": "Other Document",
                "description": "Other supporting documentation",
                "required_fields": []
            }
        ],
        "file_requirements": {
            "max_file_size_mb": 15,
            "max_total_size_mb": 100,
            "allowed_formats": ALLOWED_FILE_TYPES,
            "min_files": 1,
            "max_files": 20
        }
    }


@router.post("/validate")
async def validate_onboarding_data(request: OnboardingRequest):
    """
    Validate onboarding data without submitting
    
    This endpoint allows front-office applications to validate
    customer data before actual submission.
    """
    try:
        errors = []
        warnings = []
        
        # Validate customer details
        customer = request.customer
        
        # Check required fields
        if not customer.first_name or not customer.last_name:
            errors.append("First name and last name are required")
        
        if not customer.email:
            errors.append("Email address is required")
        
        # Business rule validations
        if customer.customer_type == "corporate" and not customer.address:
            warnings.append("Corporate customers should provide address information")
        
        if customer.customer_type == "uhnw" and not customer.phone:
            warnings.append("UHNW customers should provide phone number")
        
        # Check for potential duplicates (mock logic)
        # TODO: Implement actual duplicate checking
        if customer.email in ["test@example.com", "duplicate@test.com"]:
            warnings.append("Customer with this email may already exist")
        
        return {
            "valid": len(errors) == 0,
            "errors": errors,
            "warnings": warnings,
            "customer_type": customer.customer_type,
            "recommended_documents": get_recommended_documents(customer.customer_type),
            "estimated_processing_time": get_estimated_processing_time(customer.customer_type)
        }
        
    except Exception as e:
        logger.error(f"Failed to validate onboarding data: {str(e)}")
        raise HTTPException(status_code=500, detail="Validation failed")


def get_recommended_documents(customer_type: str) -> List[str]:
    """Get recommended documents for customer type"""
    recommendations = {
        "individual": ["passport", "utility_bill"],
        "corporate": ["incorporation_docs", "bank_statement", "financial_statement"],
        "uhnw": ["passport", "bank_statement", "source_of_wealth", "tax_return"],
        "private_bank": ["passport", "bank_statement", "financial_statement"],
        "trust": ["incorporation_docs", "bank_statement", "source_of_wealth"],
        "foundation": ["incorporation_docs", "financial_statement", "source_of_wealth"]
    }
    return recommendations.get(customer_type, ["passport", "utility_bill"])


def get_estimated_processing_time(customer_type: str) -> str:
    """Get estimated processing time for customer type"""
    processing_times = {
        "individual": "2-3 business days",
        "corporate": "5-7 business days", 
        "uhnw": "3-5 business days",
        "private_bank": "3-5 business days",
        "trust": "7-10 business days",
        "foundation": "7-10 business days"
    }
    return processing_times.get(customer_type, "3-5 business days")