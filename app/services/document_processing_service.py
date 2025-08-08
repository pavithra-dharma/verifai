"""
Document processing service using Google Cloud Document AI
"""

import asyncio
import tempfile
from typing import Dict, List, Optional, Any, Tuple
import structlog
from google.cloud import documentai, storage
from google.api_core import exceptions as gcloud_exceptions

from app.models.case_models import Document, DocumentType
from app.utils.config import Settings

logger = structlog.get_logger(__name__)


class DocumentProcessingService:
    """Service for processing documents using Google Cloud Document AI"""
    
    def __init__(self, settings: Settings):
        self.settings = settings
        self.doc_ai_client = documentai.DocumentProcessorServiceClient()
        self.storage_client = storage.Client()
        
        # Document AI processor resource name
        self.processor_name = (
            f"projects/{settings.DOC_AI_PROJECT_ID}"
            f"/locations/{settings.DOC_AI_LOCATION}"
            f"/processors/{settings.DOC_AI_PROCESSOR_ID}"
        )
    
    async def process_document(
        self, 
        document: Document, 
        file_content: bytes
    ) -> Tuple[Dict[str, Any], float]:
        """
        Process a document using Document AI
        
        Args:
            document: Document model instance
            file_content: Raw file content as bytes
            
        Returns:
            Tuple of (extracted_data, confidence_score)
        """
        try:
            logger.info("Starting document processing", 
                       document_id=document.id, 
                       filename=document.filename)
            
            # Prepare document for processing
            raw_document = documentai.RawDocument(
                content=file_content,
                mime_type=document.content_type
            )
            
            # Create processing request
            request = documentai.ProcessRequest(
                name=self.processor_name,
                raw_document=raw_document
            )
            
            # Process document
            result = await self._process_document_async(request)
            
            # Extract structured data
            extracted_data = self._extract_document_data(result.document)
            
            # Calculate confidence score
            confidence_score = self._calculate_confidence_score(result.document)
            
            # Classify document type if not already classified
            if document.document_type == DocumentType.OTHER:
                document.document_type = self._classify_document_type(extracted_data)
            
            logger.info("Document processing completed", 
                       document_id=document.id,
                       confidence_score=confidence_score,
                       entities_found=len(extracted_data.get("entities", [])))
            
            return extracted_data, confidence_score
        
        except Exception as e:
            logger.error("Document processing failed", 
                        document_id=document.id, 
                        error=str(e))
            raise
    
    async def _process_document_async(
        self, 
        request: documentai.ProcessRequest
    ) -> documentai.ProcessResponse:
        """Process document asynchronously"""
        # Run in thread pool since Document AI client is synchronous
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(
            None, 
            self.doc_ai_client.process_document, 
            request
        )
    
    def _extract_document_data(self, document: documentai.Document) -> Dict[str, Any]:
        """Extract structured data from Document AI response"""
        extracted_data = {
            "text": document.text,
            "entities": [],
            "tables": [],
            "form_fields": {},
            "pages": len(document.pages) if document.pages else 0
        }
        
        # Extract entities
        if document.entities:
            for entity in document.entities:
                entity_data = {
                    "type": entity.type_,
                    "mention_text": entity.mention_text,
                    "confidence": entity.confidence,
                    "normalized_value": entity.normalized_value.text if entity.normalized_value else None
                }
                extracted_data["entities"].append(entity_data)
        
        # Extract tables
        if document.pages:
            for page in document.pages:
                if page.tables:
                    for table in page.tables:
                        table_data = self._extract_table_data(table, document.text)
                        extracted_data["tables"].append(table_data)
                
                # Extract form fields
                if page.form_fields:
                    for field in page.form_fields:
                        field_name = self._get_text_from_layout(field.field_name, document.text)
                        field_value = self._get_text_from_layout(field.field_value, document.text)
                        
                        if field_name and field_value:
                            extracted_data["form_fields"][field_name.strip()] = field_value.strip()
        
        return extracted_data
    
    def _extract_table_data(self, table, document_text: str) -> Dict[str, Any]:
        """Extract table data from Document AI table"""
        table_data = {
            "rows": [],
            "headers": []
        }
        
        # Group table cells by row
        rows = {}
        for cell in table.body_rows:
            for cell_data in cell.cells:
                row_index = cell_data.layout.text_anchor.text_segments[0].start_index
                if row_index not in rows:
                    rows[row_index] = []
                
                cell_text = self._get_text_from_layout(cell_data.layout, document_text)
                rows[row_index].append(cell_text)
        
        # Convert to list format
        for row_index in sorted(rows.keys()):
            table_data["rows"].append(rows[row_index])
        
        # Extract headers if available
        if table.header_rows:
            for header_row in table.header_rows:
                header_cells = []
                for cell_data in header_row.cells:
                    cell_text = self._get_text_from_layout(cell_data.layout, document_text)
                    header_cells.append(cell_text)
                table_data["headers"].append(header_cells)
        
        return table_data
    
    def _get_text_from_layout(self, layout, document_text: str) -> str:
        """Extract text from layout element"""
        if not layout or not layout.text_anchor or not layout.text_anchor.text_segments:
            return ""
        
        segments = []
        for segment in layout.text_anchor.text_segments:
            start = segment.start_index
            end = segment.end_index
            segments.append(document_text[start:end])
        
        return "".join(segments)
    
    def _calculate_confidence_score(self, document: documentai.Document) -> float:
        """Calculate overall confidence score for the document"""
        if not document.entities:
            return 0.0
        
        total_confidence = 0.0
        count = 0
        
        for entity in document.entities:
            if entity.confidence:
                total_confidence += entity.confidence
                count += 1
        
        return total_confidence / count if count > 0 else 0.0
    
    def _classify_document_type(self, extracted_data: Dict[str, Any]) -> DocumentType:
        """Classify document type based on extracted data"""
        entities = extracted_data.get("entities", [])
        text = extracted_data.get("text", "").lower()
        form_fields = extracted_data.get("form_fields", {})
        
        # Check for passport indicators
        if self._contains_passport_indicators(entities, text, form_fields):
            return DocumentType.PASSPORT
        
        # Check for driver's license indicators
        if self._contains_license_indicators(entities, text, form_fields):
            return DocumentType.DRIVER_LICENSE
        
        # Check for national ID indicators
        if self._contains_national_id_indicators(entities, text, form_fields):
            return DocumentType.NATIONAL_ID
        
        # Check for bank statement indicators
        if self._contains_bank_statement_indicators(entities, text, form_fields):
            return DocumentType.BANK_STATEMENT
        
        # Check for utility bill indicators
        if self._contains_utility_bill_indicators(entities, text, form_fields):
            return DocumentType.UTILITY_BILL
        
        # Check for tax return indicators
        if self._contains_tax_return_indicators(entities, text, form_fields):
            return DocumentType.TAX_RETURN
        
        # Check for financial statement indicators
        if self._contains_financial_statement_indicators(entities, text, form_fields):
            return DocumentType.FINANCIAL_STATEMENT
        
        return DocumentType.OTHER
    
    def _contains_passport_indicators(
        self, 
        entities: List[Dict], 
        text: str, 
        form_fields: Dict
    ) -> bool:
        """Check if document contains passport indicators"""
        passport_keywords = [
            "passport", "passport number", "place of birth", 
            "date of issue", "date of expiry", "issuing authority"
        ]
        
        # Check text content
        for keyword in passport_keywords:
            if keyword in text:
                return True
        
        # Check entities
        for entity in entities:
            entity_type = entity.get("type", "").lower()
            if "passport" in entity_type:
                return True
        
        # Check form fields
        for field_name in form_fields.keys():
            field_lower = field_name.lower()
            if any(keyword in field_lower for keyword in passport_keywords):
                return True
        
        return False
    
    def _contains_license_indicators(
        self, 
        entities: List[Dict], 
        text: str, 
        form_fields: Dict
    ) -> bool:
        """Check if document contains driver's license indicators"""
        license_keywords = [
            "driver license", "driver's license", "licence", 
            "class", "restrictions", "endorsements", "license number"
        ]
        
        for keyword in license_keywords:
            if keyword in text:
                return True
        
        for entity in entities:
            entity_type = entity.get("type", "").lower()
            if "license" in entity_type or "licence" in entity_type:
                return True
        
        return False
    
    def _contains_national_id_indicators(
        self, 
        entities: List[Dict], 
        text: str, 
        form_fields: Dict
    ) -> bool:
        """Check if document contains national ID indicators"""
        id_keywords = [
            "national id", "identity card", "citizen id",
            "id number", "identification number"
        ]
        
        for keyword in id_keywords:
            if keyword in text:
                return True
        
        return False
    
    def _contains_bank_statement_indicators(
        self, 
        entities: List[Dict], 
        text: str, 
        form_fields: Dict
    ) -> bool:
        """Check if document contains bank statement indicators"""
        bank_keywords = [
            "bank statement", "account statement", "balance",
            "transaction", "deposit", "withdrawal", "account number"
        ]
        
        for keyword in bank_keywords:
            if keyword in text:
                return True
        
        return False
    
    def _contains_utility_bill_indicators(
        self, 
        entities: List[Dict], 
        text: str, 
        form_fields: Dict
    ) -> bool:
        """Check if document contains utility bill indicators"""
        utility_keywords = [
            "utility bill", "electricity", "gas", "water",
            "phone bill", "internet", "billing period", "due date"
        ]
        
        for keyword in utility_keywords:
            if keyword in text:
                return True
        
        return False
    
    def _contains_tax_return_indicators(
        self, 
        entities: List[Dict], 
        text: str, 
        form_fields: Dict
    ) -> bool:
        """Check if document contains tax return indicators"""
        tax_keywords = [
            "tax return", "form 1040", "w-2", "1099",
            "adjusted gross income", "tax year", "irs"
        ]
        
        for keyword in tax_keywords:
            if keyword in text:
                return True
        
        return False
    
    def _contains_financial_statement_indicators(
        self, 
        entities: List[Dict], 
        text: str, 
        form_fields: Dict
    ) -> bool:
        """Check if document contains financial statement indicators"""
        financial_keywords = [
            "financial statement", "balance sheet", "income statement",
            "cash flow", "assets", "liabilities", "equity", "revenue"
        ]
        
        for keyword in financial_keywords:
            if keyword in text:
                return True
        
        return False
    
    async def upload_to_gcs(
        self, 
        file_content: bytes, 
        destination_path: str
    ) -> str:
        """Upload file to Google Cloud Storage"""
        try:
            bucket = self.storage_client.bucket(self.settings.GCS_BUCKET_NAME)
            blob = bucket.blob(destination_path)
            
            # Upload file
            loop = asyncio.get_event_loop()
            await loop.run_in_executor(
                None,
                blob.upload_from_string,
                file_content
            )
            
            logger.info("File uploaded to GCS", path=destination_path)
            
            return f"gs://{self.settings.GCS_BUCKET_NAME}/{destination_path}"
        
        except Exception as e:
            logger.error("Failed to upload file to GCS", 
                        path=destination_path, 
                        error=str(e))
            raise
    
    async def download_from_gcs(self, gcs_path: str) -> bytes:
        """Download file from Google Cloud Storage"""
        try:
            # Parse GCS path
            if not gcs_path.startswith("gs://"):
                raise ValueError("Invalid GCS path format")
            
            path_parts = gcs_path[5:].split("/", 1)
            bucket_name = path_parts[0]
            blob_name = path_parts[1]
            
            bucket = self.storage_client.bucket(bucket_name)
            blob = bucket.blob(blob_name)
            
            # Download file
            loop = asyncio.get_event_loop()
            content = await loop.run_in_executor(
                None,
                blob.download_as_bytes
            )
            
            return content
        
        except Exception as e:
            logger.error("Failed to download file from GCS", 
                        path=gcs_path, 
                        error=str(e))
            raise
    
    def validate_document(self, file_content: bytes, filename: str) -> Tuple[bool, str]:
        """Validate document before processing"""
        # Check file size
        file_size_mb = len(file_content) / (1024 * 1024)
        if file_size_mb > self.settings.MAX_DOCUMENT_SIZE_MB:
            return False, f"File size ({file_size_mb:.1f}MB) exceeds limit ({self.settings.MAX_DOCUMENT_SIZE_MB}MB)"
        
        # Check file type by extension
        file_extension = filename.split(".")[-1].lower() if "." in filename else ""
        if file_extension not in self.settings.ALLOWED_DOCUMENT_TYPES:
            return False, f"File type '{file_extension}' is not supported"
        
        # Basic content validation
        if len(file_content) == 0:
            return False, "File is empty"
        
        # Basic file signature check (magic numbers)
        if not self._validate_file_signature(file_content, file_extension):
            return False, f"File content doesn't match extension '{file_extension}'"
        
        return True, "Valid"
    
    def _validate_file_signature(self, file_content: bytes, extension: str) -> bool:
        """Basic file signature validation without python-magic"""
        if len(file_content) < 4:
            return False
        
        # Common file signatures
        signatures = {
            'pdf': [b'%PDF'],
            'jpg': [b'\xFF\xD8\xFF'],
            'jpeg': [b'\xFF\xD8\xFF'],
            'png': [b'\x89PNG\r\n\x1a\n'],
            'tiff': [b'II*\x00', b'MM\x00*'],
            'doc': [b'\xD0\xCF\x11\xE0\xA1\xB1\x1A\xE1'],
            'docx': [b'PK\x03\x04']
        }
        
        expected_signatures = signatures.get(extension, [])
        if not expected_signatures:
            return True  # Allow unknown extensions
        
        for signature in expected_signatures:
            if file_content.startswith(signature):
                return True
        
        return False