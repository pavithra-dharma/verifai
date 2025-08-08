"""
Email integration API endpoints
"""

import asyncio
from typing import List, Dict, Any
from fastapi import APIRouter, Depends, HTTPException, Request
import structlog

from app.services.email_service import EmailService
from app.services.firestore_service import FirestoreService

logger = structlog.get_logger(__name__)
router = APIRouter()


def get_firestore_service(request: Request) -> FirestoreService:
    """Dependency to get Firestore service from app state"""
    return request.app.state.firestore


def get_email_service(request: Request) -> EmailService:
    """Dependency to get Email service"""
    settings = request.app.state.settings
    return EmailService(settings)


@router.post("/fetch")
async def fetch_email_documents(
    email_service: EmailService = Depends(get_email_service),
    firestore: FirestoreService = Depends(get_firestore_service)
):
    """Fetch documents from configured email mailbox"""
    try:
        logger.info("Starting email document fetch")
        
        # Connect to email server and fetch messages
        messages = await email_service.fetch_messages()
        
        processed_count = 0
        new_cases_created = 0
        documents_extracted = 0
        
        for message in messages:
            try:
                # Process each email message
                result = await email_service.process_email_message(message, firestore)
                
                if result.get("case_created"):
                    new_cases_created += 1
                
                documents_extracted += result.get("documents_count", 0)
                processed_count += 1
                
            except Exception as msg_error:
                logger.error("Failed to process email message", 
                           message_id=message.get("id"), error=str(msg_error))
        
        logger.info("Email fetch completed", 
                   processed=processed_count, 
                   new_cases=new_cases_created,
                   documents=documents_extracted)
        
        return {
            "success": True,
            "message": "Email fetch completed",
            "processed_messages": processed_count,
            "new_cases_created": new_cases_created,
            "documents_extracted": documents_extracted,
            "count": documents_extracted  # For frontend compatibility
        }
    
    except Exception as e:
        logger.error("Email fetch failed", error=str(e))
        raise HTTPException(status_code=500, detail=f"Email fetch failed: {str(e)}")


@router.get("/config")
async def get_email_config(
    email_service: EmailService = Depends(get_email_service)
):
    """Get email configuration status"""
    try:
        config_status = await email_service.check_configuration()
        
        return {
            "configured": config_status["configured"],
            "server": config_status.get("server"),
            "username": config_status.get("username"),
            "connection_test": config_status.get("connection_test", False)
        }
    
    except Exception as e:
        logger.error("Failed to get email config", error=str(e))
        raise HTTPException(status_code=500, detail="Failed to retrieve email configuration")


@router.post("/test-connection")
async def test_email_connection(
    email_service: EmailService = Depends(get_email_service)
):
    """Test email server connection"""
    try:
        connection_result = await email_service.test_connection()
        
        if connection_result["success"]:
            return {
                "success": True,
                "message": "Email server connection successful",
                "server_info": connection_result.get("server_info", {})
            }
        else:
            return {
                "success": False,
                "message": "Email server connection failed",
                "error": connection_result.get("error")
            }
    
    except Exception as e:
        logger.error("Email connection test failed", error=str(e))
        raise HTTPException(status_code=500, detail=f"Connection test failed: {str(e)}")


@router.get("/folders")
async def get_email_folders(
    email_service: EmailService = Depends(get_email_service)
):
    """Get available email folders"""
    try:
        folders = await email_service.get_folders()
        
        return {
            "folders": folders
        }
    
    except Exception as e:
        logger.error("Failed to get email folders", error=str(e))
        raise HTTPException(status_code=500, detail="Failed to retrieve email folders")


@router.post("/process-folder")
async def process_specific_folder(
    folder_name: str,
    limit: int = 50,
    email_service: EmailService = Depends(get_email_service),
    firestore: FirestoreService = Depends(get_firestore_service)
):
    """Process messages from a specific email folder"""
    try:
        logger.info("Processing specific email folder", folder=folder_name, limit=limit)
        
        # Fetch messages from specific folder
        messages = await email_service.fetch_messages(folder_name=folder_name, limit=limit)
        
        processed_count = 0
        new_cases_created = 0
        documents_extracted = 0
        
        for message in messages:
            try:
                result = await email_service.process_email_message(message, firestore)
                
                if result.get("case_created"):
                    new_cases_created += 1
                
                documents_extracted += result.get("documents_count", 0)
                processed_count += 1
                
            except Exception as msg_error:
                logger.error("Failed to process message from folder", 
                           folder=folder_name, message_id=message.get("id"), 
                           error=str(msg_error))
        
        return {
            "success": True,
            "message": f"Processed {processed_count} messages from {folder_name}",
            "folder": folder_name,
            "processed_messages": processed_count,
            "new_cases_created": new_cases_created,
            "documents_extracted": documents_extracted
        }
    
    except Exception as e:
        logger.error("Failed to process email folder", folder=folder_name, error=str(e))
        raise HTTPException(status_code=500, detail=f"Failed to process folder {folder_name}: {str(e)}")


@router.get("/recent-messages")
async def get_recent_messages(
    limit: int = 10,
    email_service: EmailService = Depends(get_email_service)
):
    """Get recent email messages for preview"""
    try:
        messages = await email_service.fetch_messages(limit=limit, preview_only=True)
        
        # Return simplified message data for preview
        preview_messages = []
        for message in messages:
            preview_messages.append({
                "id": message.get("id"),
                "subject": message.get("subject", ""),
                "sender": message.get("from", ""),
                "date": message.get("date", ""),
                "has_attachments": len(message.get("attachments", [])) > 0,
                "attachment_count": len(message.get("attachments", []))
            })
        
        return {
            "messages": preview_messages,
            "count": len(preview_messages)
        }
    
    except Exception as e:
        logger.error("Failed to get recent messages", error=str(e))
        raise HTTPException(status_code=500, detail="Failed to retrieve recent messages")