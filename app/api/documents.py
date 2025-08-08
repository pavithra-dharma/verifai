"""
Documents API endpoints
"""

from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Request, UploadFile, File, Form
import structlog
from datetime import datetime

from app.models.case_models import Document, DocumentType
from app.services.firestore_service import FirestoreService
from app.services.document_processing_service import DocumentProcessingService

logger = structlog.get_logger(__name__)
router = APIRouter()


def get_firestore_service(request: Request) -> FirestoreService:
    """Dependency to get Firestore service from app state"""
    return request.app.state.firestore


def get_document_processing_service(request: Request) -> DocumentProcessingService:
    """Dependency to get Document Processing service"""
    settings = request.app.state.settings
    return DocumentProcessingService(settings)


@router.post("/upload/{case_id}")
async def upload_document(
    case_id: str,
    file: UploadFile = File(...),
    document_type: Optional[str] = Form(None),
    firestore: FirestoreService = Depends(get_firestore_service),
    doc_processor: DocumentProcessingService = Depends(get_document_processing_service)
):
    """Upload and process a document for a case"""
    try:
        # Verify case exists
        case = await firestore.get_case_by_id(case_id)
        if not case:
            raise HTTPException(status_code=404, detail="Case not found")
        
        # Read file content
        file_content = await file.read()
        
        # Validate document
        is_valid, error_message = doc_processor.validate_document(file_content, file.filename)
        if not is_valid:
            raise HTTPException(status_code=400, detail=error_message)
        
        # Determine document type
        if document_type:
            try:
                doc_type = DocumentType(document_type.lower())
            except ValueError:
                doc_type = DocumentType.OTHER
        else:
            doc_type = DocumentType.OTHER
        
        # Create document record
        document = Document(
            case_id=case_id,
            filename=file.filename,
            document_type=doc_type,
            content_type=file.content_type,
            file_size=len(file_content),
            gcs_path="",  # Will be set after upload
            processed=False
        )
        
        # Generate GCS path
        timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
        gcs_path = f"cases/{case_id}/documents/{timestamp}_{file.filename}"
        
        # Upload to Google Cloud Storage
        full_gcs_path = await doc_processor.upload_to_gcs(file_content, gcs_path)
        document.gcs_path = full_gcs_path
        
        # Process document with Document AI
        extracted_data, confidence_score = await doc_processor.process_document(document, file_content)
        
        # Update document with processing results
        document.extracted_data = extracted_data
        document.confidence_score = confidence_score
        document.processed = True
        
        # Save document to Firestore
        document_id = await firestore.add_document_to_case(case_id, document)
        
        logger.info("Document uploaded and processed successfully",
                   case_id=case_id,
                   document_id=document_id,
                   filename=file.filename,
                   confidence=confidence_score)
        
        return {
            "success": True,
            "document_id": document_id,
            "filename": file.filename,
            "document_type": document.document_type.value,
            "confidence_score": confidence_score,
            "extracted_entities": len(extracted_data.get("entities", [])),
            "message": "Document uploaded and processed successfully"
        }
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Failed to upload document", 
                    case_id=case_id, 
                    filename=file.filename if file else "unknown",
                    error=str(e))
        raise HTTPException(status_code=500, detail=f"Failed to upload document: {str(e)}")


@router.get("/{case_id}")
async def get_case_documents(
    case_id: str,
    firestore: FirestoreService = Depends(get_firestore_service)
):
    """Get all documents for a case"""
    try:
        # Verify case exists
        case = await firestore.get_case_by_id(case_id)
        if not case:
            raise HTTPException(status_code=404, detail="Case not found")
        
        # Get documents
        documents = await firestore.get_case_documents(case_id)
        
        # Format response
        document_list = []
        for doc in documents:
            document_list.append({
                "id": doc.id,
                "filename": doc.filename,
                "document_type": doc.document_type.value,
                "content_type": doc.content_type,
                "file_size": doc.file_size,
                "confidence_score": doc.confidence_score,
                "processed": doc.processed,
                "created_at": doc.created_at.isoformat() if doc.created_at else None,
                "extracted_entities": len(doc.extracted_data.get("entities", [])) if doc.extracted_data else 0
            })
        
        return {
            "case_id": case_id,
            "documents": document_list,
            "total_documents": len(document_list)
        }
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Failed to get case documents", case_id=case_id, error=str(e))
        raise HTTPException(status_code=500, detail="Failed to retrieve case documents")


@router.get("/details/{document_id}")
async def get_document_details(
    document_id: str,
    firestore: FirestoreService = Depends(get_firestore_service)
):
    """Get detailed information about a specific document"""
    try:
        # Get document from Firestore
        doc_ref = firestore.db.collection("documents").document(document_id)
        doc_snapshot = await doc_ref.get()
        
        if not doc_snapshot.exists:
            raise HTTPException(status_code=404, detail="Document not found")
        
        doc_data = doc_snapshot.to_dict()
        doc_data["id"] = doc_snapshot.id
        
        return {
            "document": doc_data,
            "processing_details": {
                "entities_extracted": len(doc_data.get("extracted_data", {}).get("entities", [])),
                "tables_found": len(doc_data.get("extracted_data", {}).get("tables", [])),
                "form_fields_found": len(doc_data.get("extracted_data", {}).get("form_fields", {})),
                "confidence_score": doc_data.get("confidence_score", 0),
                "processed": doc_data.get("processed", False)
            }
        }
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Failed to get document details", document_id=document_id, error=str(e))
        raise HTTPException(status_code=500, detail="Failed to retrieve document details")


@router.post("/reprocess/{document_id}")
async def reprocess_document(
    document_id: str,
    firestore: FirestoreService = Depends(get_firestore_service),
    doc_processor: DocumentProcessingService = Depends(get_document_processing_service)
):
    """Reprocess a document using Document AI"""
    try:
        # Get document from Firestore
        doc_ref = firestore.db.collection("documents").document(document_id)
        doc_snapshot = await doc_ref.get()
        
        if not doc_snapshot.exists:
            raise HTTPException(status_code=404, detail="Document not found")
        
        doc_data = doc_snapshot.to_dict()
        document = Document(**doc_data)
        
        # Download file from GCS
        file_content = await doc_processor.download_from_gcs(document.gcs_path)
        
        # Reprocess document
        extracted_data, confidence_score = await doc_processor.process_document(document, file_content)
        
        # Update document in Firestore
        await doc_ref.update({
            "extracted_data": extracted_data,
            "confidence_score": confidence_score,
            "processed": True,
            "updated_at": datetime.utcnow()
        })
        
        logger.info("Document reprocessed successfully", 
                   document_id=document_id,
                   confidence=confidence_score)
        
        return {
            "success": True,
            "document_id": document_id,
            "confidence_score": confidence_score,
            "extracted_entities": len(extracted_data.get("entities", [])),
            "message": "Document reprocessed successfully"
        }
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Failed to reprocess document", document_id=document_id, error=str(e))
        raise HTTPException(status_code=500, detail=f"Failed to reprocess document: {str(e)}")


@router.delete("/{document_id}")
async def delete_document(
    document_id: str,
    firestore: FirestoreService = Depends(get_firestore_service)
):
    """Delete a document"""
    try:
        # Get document from Firestore
        doc_ref = firestore.db.collection("documents").document(document_id)
        doc_snapshot = await doc_ref.get()
        
        if not doc_snapshot.exists:
            raise HTTPException(status_code=404, detail="Document not found")
        
        # Delete document from Firestore
        await doc_ref.delete()
        
        # TODO: Delete file from GCS as well
        
        logger.info("Document deleted successfully", document_id=document_id)
        
        return {
            "success": True,
            "document_id": document_id,
            "message": "Document deleted successfully"
        }
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Failed to delete document", document_id=document_id, error=str(e))
        raise HTTPException(status_code=500, detail="Failed to delete document")


@router.get("/extract-text/{document_id}")
async def extract_document_text(
    document_id: str,
    firestore: FirestoreService = Depends(get_firestore_service)
):
    """Get extracted text from a processed document"""
    try:
        # Get document from Firestore
        doc_ref = firestore.db.collection("documents").document(document_id)
        doc_snapshot = await doc_ref.get()
        
        if not doc_snapshot.exists:
            raise HTTPException(status_code=404, detail="Document not found")
        
        doc_data = doc_snapshot.to_dict()
        
        if not doc_data.get("processed", False):
            raise HTTPException(status_code=400, detail="Document has not been processed yet")
        
        extracted_data = doc_data.get("extracted_data", {})
        
        return {
            "document_id": document_id,
            "text": extracted_data.get("text", ""),
            "entities": extracted_data.get("entities", []),
            "form_fields": extracted_data.get("form_fields", {}),
            "confidence_score": doc_data.get("confidence_score", 0)
        }
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Failed to extract document text", document_id=document_id, error=str(e))
        raise HTTPException(status_code=500, detail="Failed to extract document text")


@router.get("/types")
async def get_supported_document_types():
    """Get list of supported document types"""
    return {
        "supported_types": [doc_type.value for doc_type in DocumentType],
        "descriptions": {
            DocumentType.PASSPORT.value: "Passport document",
            DocumentType.DRIVER_LICENSE.value: "Driver's license",
            DocumentType.NATIONAL_ID.value: "National ID card",
            DocumentType.UTILITY_BILL.value: "Utility bill for address verification",
            DocumentType.BANK_STATEMENT.value: "Bank account statement",
            DocumentType.TAX_RETURN.value: "Tax return document",
            DocumentType.FINANCIAL_STATEMENT.value: "Financial statement",
            DocumentType.SOURCE_OF_WEALTH.value: "Source of wealth documentation",
            DocumentType.INCORPORATION_DOCS.value: "Corporate incorporation documents",
            DocumentType.OTHER.value: "Other document type"
        }
    }