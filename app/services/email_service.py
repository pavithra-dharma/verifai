"""
Email service for fetching documents from mailboxes
"""

import imaplib
import email
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.header import decode_header
import asyncio
import ssl
from typing import List, Dict, Any, Optional
import structlog
from datetime import datetime
import tempfile
import os

from app.utils.config import Settings
from app.services.firestore_service import FirestoreService
from app.models.case_models import Case, Customer, Document, DocumentType, CustomerType, CaseStatus

logger = structlog.get_logger(__name__)


class EmailService:
    """Email service for fetching and processing documents"""
    
    def __init__(self, settings: Settings):
        self.settings = settings
        self.connection = None
    
    def _decode_email_header(self, header_value: str) -> str:
        """Decode email header that might be encoded"""
        if not header_value:
            return ""
        
        decoded_parts = decode_header(header_value)
        decoded_string = ""
        
        for part, encoding in decoded_parts:
            if isinstance(part, bytes):
                try:
                    if encoding:
                        decoded_string += part.decode(encoding)
                    else:
                        decoded_string += part.decode('utf-8', errors='ignore')
                except (UnicodeDecodeError, LookupError):
                    decoded_string += part.decode('utf-8', errors='ignore')
            else:
                decoded_string += str(part)
        
        return decoded_string.strip()
    
    async def test_connection(self) -> Dict[str, Any]:
        """Test email server connection"""
        try:
            # Create SSL context
            context = ssl.create_default_context()
            
            # Connect to IMAP server
            if self.settings.EMAIL_USE_SSL:
                connection = imaplib.IMAP4_SSL(
                    self.settings.EMAIL_IMAP_SERVER, 
                    self.settings.EMAIL_IMAP_PORT, 
                    ssl_context=context
                )
            else:
                connection = imaplib.IMAP4(
                    self.settings.EMAIL_IMAP_SERVER, 
                    self.settings.EMAIL_IMAP_PORT
                )
            
            # Login
            connection.login(self.settings.EMAIL_USERNAME, self.settings.EMAIL_PASSWORD)
            
            # Get server info
            server_info = {
                "server": self.settings.EMAIL_IMAP_SERVER,
                "port": self.settings.EMAIL_IMAP_PORT,
                "ssl": self.settings.EMAIL_USE_SSL
            }
            
            # Close connection
            connection.close()
            connection.logout()
            
            logger.info("Email connection test successful")
            
            return {
                "success": True,
                "server_info": server_info
            }
        
        except Exception as e:
            logger.error("Email connection test failed", error=str(e))
            return {
                "success": False,
                "error": str(e)
            }
    
    async def check_configuration(self) -> Dict[str, Any]:
        """Check email configuration status"""
        try:
            configured = all([
                self.settings.EMAIL_IMAP_SERVER,
                self.settings.EMAIL_USERNAME,
                self.settings.EMAIL_PASSWORD
            ])
            
            config_status = {
                "configured": configured,
                "server": self.settings.EMAIL_IMAP_SERVER if configured else None,
                "username": self.settings.EMAIL_USERNAME if configured else None
            }
            
            if configured:
                # Test connection
                connection_test = await self.test_connection()
                config_status["connection_test"] = connection_test["success"]
            
            return config_status
        
        except Exception as e:
            logger.error("Failed to check email configuration", error=str(e))
            return {"configured": False, "error": str(e)}
    
    async def connect(self) -> imaplib.IMAP4_SSL:
        """Connect to email server"""
        try:
            context = ssl.create_default_context()
            
            if self.settings.EMAIL_USE_SSL:
                connection = imaplib.IMAP4_SSL(
                    self.settings.EMAIL_IMAP_SERVER,
                    self.settings.EMAIL_IMAP_PORT,
                    ssl_context=context
                )
            else:
                connection = imaplib.IMAP4(
                    self.settings.EMAIL_IMAP_SERVER,
                    self.settings.EMAIL_IMAP_PORT
                )
            
            connection.login(self.settings.EMAIL_USERNAME, self.settings.EMAIL_PASSWORD)
            
            return connection
        
        except Exception as e:
            logger.error("Failed to connect to email server", error=str(e))
            raise
    
    async def get_folders(self) -> List[str]:
        """Get available email folders"""
        try:
            connection = await self.connect()
            
            # List folders
            result, folders = connection.list()
            
            folder_names = []
            for folder in folders:
                # Parse folder name
                folder_str = folder.decode('utf-8')
                # Extract folder name (format: '() "delimiter" "folder_name"')
                parts = folder_str.split('"')
                if len(parts) >= 3:
                    folder_name = parts[-2]
                    folder_names.append(folder_name)
            
            connection.close()
            connection.logout()
            
            return folder_names
        
        except Exception as e:
            logger.error("Failed to get email folders", error=str(e))
            raise
    
    async def fetch_messages(
        self, 
        folder_name: str = None,
        limit: int = 50,
        preview_only: bool = False
    ) -> List[Dict[str, Any]]:
        """Fetch messages from email folder"""
        try:
            connection = await self.connect()
            
            # Select folder
            folder = folder_name or self.settings.EMAIL_FOLDER
            connection.select(folder)
            
            # Search for all messages
            result, message_ids = connection.search(None, "ALL")
            
            if result != "OK":
                raise Exception(f"Failed to search messages: {result}")
            
            message_list = message_ids[0].split()
            
            # Limit messages (get most recent)
            if limit:
                message_list = message_list[-limit:]
            
            messages = []
            
            for msg_id in message_list:
                try:
                    # Fetch message
                    result, msg_data = connection.fetch(msg_id, "(RFC822)")
                    
                    if result != "OK":
                        continue
                    
                    # Parse email message
                    raw_email = msg_data[0][1]
                    email_message = email.message_from_bytes(raw_email)
                    
                    # Extract message info
                    message_info = {
                        "id": msg_id.decode('utf-8'),
                        "subject": self._decode_email_header(email_message.get("Subject", "")),
                        "from": self._decode_email_header(email_message.get("From", "")),
                        "to": self._decode_email_header(email_message.get("To", "")),
                        "date": email_message.get("Date", ""),
                        "message_id": email_message.get("Message-ID", "")
                    }
                    
                    if not preview_only:
                        # Extract attachments
                        attachments = self._extract_attachments(email_message)
                        message_info["attachments"] = attachments
                        message_info["body"] = self._extract_body(email_message)
                    else:
                        # Just count attachments for preview
                        attachment_count = 0
                        if email_message.is_multipart():
                            for part in email_message.walk():
                                if part.get_content_disposition() == "attachment":
                                    attachment_count += 1
                        message_info["attachments"] = []
                        message_info["attachment_count"] = attachment_count
                    
                    messages.append(message_info)
                
                except Exception as msg_error:
                    logger.error("Failed to process message", 
                               message_id=msg_id, error=str(msg_error))
                    continue
            
            connection.close()
            connection.logout()
            
            return messages
        
        except Exception as e:
            logger.error("Failed to fetch email messages", error=str(e))
            raise
    
    def _extract_attachments(self, email_message) -> List[Dict[str, Any]]:
        """Extract attachments from email message"""
        attachments = []
        
        if email_message.is_multipart():
            for part in email_message.walk():
                content_disposition = part.get_content_disposition()
                
                if content_disposition == "attachment":
                    filename = part.get_filename()
                    if filename:
                        # Decode filename if it's encoded
                        filename = self._decode_email_header(filename)
                        
                        # Get file content
                        content = part.get_payload(decode=True)
                        content_type = part.get_content_type()
                        
                        if content:  # Only add if content exists
                            attachment = {
                                "filename": filename,
                                "content": content,
                                "content_type": content_type,
                                "size": len(content)
                            }
                            
                            attachments.append(attachment)
        
        return attachments
    
    def _extract_body(self, email_message) -> str:
        """Extract body text from email message"""
        body = ""
        
        if email_message.is_multipart():
            for part in email_message.walk():
                content_type = part.get_content_type()
                content_disposition = part.get_content_disposition()
                
                if content_type == "text/plain" and content_disposition != "attachment":
                    body += part.get_payload(decode=True).decode('utf-8', errors='ignore')
        else:
            body = email_message.get_payload(decode=True).decode('utf-8', errors='ignore')
        
        return body
    
    async def process_email_message(
        self, 
        message: Dict[str, Any], 
        firestore_service: FirestoreService
    ) -> Dict[str, Any]:
        """Process an email message and create KYC case if needed"""
        try:
            result = {
                "case_created": False,
                "documents_count": 0,
                "case_id": None
            }
            
            # Check if message has attachments
            attachments = message.get("attachments", [])
            if not attachments:
                logger.info("No attachments found in email", subject=message.get("subject"))
                return result
            
            # Extract customer info from email
            customer_info = self._extract_customer_info(message)
            
            # Check if case already exists for this customer
            existing_cases = await firestore_service.search_cases(customer_info["email"])
            
            if existing_cases:
                # Add documents to existing case
                case = existing_cases[0]
                case_id = case.id
                logger.info("Adding documents to existing case", 
                          case_id=case_id, email=customer_info["email"])
            else:
                # Create new case
                case = Case(
                    case_id=self._generate_case_id(),
                    customer=Customer(
                        name=customer_info["name"],
                        email=customer_info["email"],
                        customer_type=CustomerType.INDIVIDUAL  # Default, can be updated later
                    ),
                    customer_type=CustomerType.INDIVIDUAL,
                    status=CaseStatus.PENDING,
                    source="email"
                )
                
                case_id = await firestore_service.create_case(case)
                result["case_created"] = True
                result["case_id"] = case_id
                
                logger.info("Created new case from email", 
                          case_id=case_id, email=customer_info["email"])
            
            # Process attachments
            for attachment in attachments:
                try:
                    # Determine document type
                    doc_type = self._determine_document_type(attachment["filename"])
                    
                    # Save attachment to temporary file
                    with tempfile.NamedTemporaryFile(delete=False) as temp_file:
                        temp_file.write(attachment["content"])
                        temp_path = temp_file.name
                    
                    # Create document record
                    document = Document(
                        case_id=case_id,
                        filename=attachment["filename"],
                        document_type=doc_type,
                        content_type=attachment["content_type"],
                        file_size=attachment["size"],
                        gcs_path="",  # Will be set after upload to GCS
                        processed=False
                    )
                    
                    # TODO: Upload to Google Cloud Storage
                    # For now, we'll just create the document record
                    doc_id = await firestore_service.add_document_to_case(case_id, document)
                    
                    result["documents_count"] += 1
                    
                    # Clean up temp file
                    os.unlink(temp_path)
                    
                    logger.info("Processed email attachment", 
                              filename=attachment["filename"], 
                              document_id=doc_id)
                
                except Exception as attachment_error:
                    logger.error("Failed to process attachment", 
                               filename=attachment.get("filename"),
                               error=str(attachment_error))
            
            return result
        
        except Exception as e:
            logger.error("Failed to process email message", error=str(e))
            raise
    
    def _extract_customer_info(self, message: Dict[str, Any]) -> Dict[str, str]:
        """Extract customer information from email"""
        # Parse sender email
        from_header = message.get("from", "")
        
        # Extract email address and name
        if "<" in from_header and ">" in from_header:
            # Format: "Name <email@domain.com>"
            parts = from_header.split("<")
            name = parts[0].strip().strip('"')
            email_addr = parts[1].strip(">").strip()
        else:
            # Format: "email@domain.com"
            name = ""
            email_addr = from_header.strip()
        
        # Clean up name
        if not name:
            name = email_addr.split("@")[0]  # Use part before @ as name
        
        return {
            "name": name,
            "email": email_addr
        }
    
    def _determine_document_type(self, filename: str) -> DocumentType:
        """Determine document type from filename"""
        filename_lower = filename.lower()
        
        if "passport" in filename_lower:
            return DocumentType.PASSPORT
        elif "license" in filename_lower or "licence" in filename_lower:
            return DocumentType.DRIVER_LICENSE
        elif "utility" in filename_lower or "bill" in filename_lower:
            return DocumentType.UTILITY_BILL
        elif "bank" in filename_lower or "statement" in filename_lower:
            return DocumentType.BANK_STATEMENT
        elif "tax" in filename_lower:
            return DocumentType.TAX_RETURN
        elif "financial" in filename_lower:
            return DocumentType.FINANCIAL_STATEMENT
        elif "wealth" in filename_lower or "source" in filename_lower:
            return DocumentType.SOURCE_OF_WEALTH
        elif "id" in filename_lower or "identity" in filename_lower:
            return DocumentType.NATIONAL_ID
        else:
            return DocumentType.OTHER
    
    def _generate_case_id(self) -> str:
        """Generate a unique case ID"""
        import uuid
        timestamp = datetime.utcnow().strftime("%Y%m%d")
        unique_id = str(uuid.uuid4())[:8].upper()
        return f"KYC-{timestamp}-{unique_id}"