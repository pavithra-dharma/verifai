"""
Firestore database service for KYC Agent
"""
from google.cloud import storage
import os

import asyncio
import pandas as pd

from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any
import structlog
from google.cloud import firestore
from google.cloud.firestore import AsyncClient

from app.models.case_models import (
    Case, Customer, Document, CaseStatus, RiskLevel,
    DashboardStats, VerificationResult, RiskAssessment
)
from app.utils.config import Settings

logger = structlog.get_logger(__name__)


class FirestoreService:
    """Firestore database service"""

    def __init__(self, settings: Settings):
        self.settings = settings
        self.db: Optional[AsyncClient] = None

    async def import_customers_from_table(self, customers: List[Dict[str, Any]]):
        """Import customer KYC data into Firestore"""
        try:
            for customer in customers:
                customer_id = customer.get("Customer ID")
                if not customer_id:
                    continue  # Skip if no ID

                doc_ref = self.db.collection("customers").document(customer_id)
                customer_data = self._prepare_for_firestore(customer)
                await doc_ref.set(customer_data)

            logger.info("All customer records imported successfully.")

        except Exception as e:
            logger.error("Failed to import customer data", error=str(e))
            raise

    async def initialize(self):
        """Initialize Firestore client"""
        try:
            self.db = firestore.AsyncClient(
                project=self.settings.GOOGLE_CLOUD_PROJECT,
                database=self.settings.FIRESTORE_DATABASE
            )
            # Example usage
            await self.upload_files_to_case_folder(
                bucket_name="digital_kyc_documents",
                case_id="KYC-12345",
                file_paths=[
                    "C:/Users/Pavithra D/Documents/vs_workspace/VerifAI/backend/app/utils/Alex_bankStatement_flagged.pdf",
                    "C:/Users/Pavithra D/Documents/vs_workspace/VerifAI/backend/app/utils/Alex_SSN_flagged.docx",
                ]
            )
            # Test connection

            df = pd.read_excel(
                "C:/Users/Pavithra D/Documents/vs_workspace/VerifAI/backend/app/utils/Sythetic Data - Customer details Final.xlsx")  # or pd.read_csv("customers.csv")
            customers = df.to_dict(orient="records")
            await self.import_customers_from_table(customers)

            logger.info("Firestore service initialized successfully")

        except Exception as e:
            logger.error("Failed to initialize Firestore service", error=str(e))
            raise

    # Case management methods
    async def create_case(self, case: Case) -> str:
        """Create a new case in Firestore"""
        try:
            case.id = None  # Let Firestore generate the ID
            case_ref = self.db.collection("cases").document()
            case.id = case_ref.id
            
            # Convert to dictionary and handle datetime serialization
            case_data = case.dict()
            case_data = self._prepare_for_firestore(case_data)
            
            await case_ref.set(case_data)
            
            # Create audit entry
            await self._create_audit_entry(
                case_id=case.id,
                action="case_created",
                user_id="system",
                user_name="System",
                details={"case_id": case.case_id, "customer_name": case.customer.name}
            )
            
            logger.info("Case created successfully", case_id=case.id, case_number=case.case_id)
            return case.id
            
        except Exception as e:
            logger.error("Failed to create case", error=str(e))
            raise
    
    async def get_case_by_id(self, case_id: str) -> Optional[Case]:
        """Get case by ID"""
        try:
            doc_ref = self.db.collection("cases").document(case_id)
            doc = await doc_ref.get()
            
            if doc.exists:
                case_data = doc.to_dict()
                case_data["id"] = doc.id
                case_data = self._prepare_from_firestore(case_data)
                return Case(**case_data)
            
            return None
            
        except Exception as e:
            logger.error("Failed to get case", case_id=case_id, error=str(e))
            raise
    
    async def update_case(self, case_id: str, update_data: Dict[str, Any]) -> bool:
        """Update case in Firestore"""
        try:
            doc_ref = self.db.collection("cases").document(case_id)
            
            # Prepare update data
            update_data["updated_at"] = datetime.utcnow()
            update_data = self._prepare_for_firestore(update_data)
            
            await doc_ref.update(update_data)
            
            logger.info("Case updated successfully", case_id=case_id)
            return True
            
        except Exception as e:
            logger.error("Failed to update case", case_id=case_id, error=str(e))
            raise
    
    async def get_cases(
        self, 
        status: Optional[CaseStatus] = None,
        assigned_to: Optional[str] = None,
        risk_level: Optional[RiskLevel] = None,
        limit: int = 50,
        offset: int = 0
    ) -> List[Case]:
        """Get cases with optional filtering"""
        try:
            query = self.db.collection("cases")
            
            # Apply filters
            if status:
                query = query.where("status", "==", status.value)
            if assigned_to:
                query = query.where("assigned_to", "==", assigned_to)
            if risk_level:
                query = query.where("risk_level", "==", risk_level.value)
            
            # Apply pagination
            query = query.order_by("created_at", direction=firestore.Query.DESCENDING)
            query = query.offset(offset).limit(limit)
            
            docs = await query.get()
            
            cases = []
            for doc in docs:
                case_data = doc.to_dict()
                case_data["id"] = doc.id
                case_data = self._prepare_from_firestore(case_data)
                cases.append(Case(**case_data))
            
            return cases
            
        except Exception as e:
            logger.error("Failed to get cases", error=str(e))
            raise

    async def search_customer(self, search_query: str) -> List[Case]:
        """Search cases by customer name, email, or case ID"""
        try:
            # Search by case ID (exact match)
            cases = []
            case_id_query = self.db.collection("customers").where("customer_id", "==", search_query.upper())
            docs = await case_id_query.get()

            for doc in docs:
                case_data = doc.to_dict()
                case_data["id"] = doc.id
                case_data = self._prepare_from_firestore(case_data)
                cases.append(Case(**case_data))

            # Search by customer name (partial match - limited in Firestore)
            # Note: For full-text search, consider using Algolia or Elasticsearch
            name_query = self.db.collection("cases").where("customer.name", ">=", search_query)
            name_query = name_query.where("customer.name", "<=", search_query + "\uf8ff")
            docs = await name_query.get()

            for doc in docs:
                case_data = doc.to_dict()
                case_data["id"] = doc.id
                case_data = self._prepare_from_firestore(case_data)
                case = Case(**case_data)
                if case not in cases:  # Avoid duplicates
                    cases.append(case)

            return cases

        except Exception as e:
            logger.error("Failed to search cases", query=search_query, error=str(e))
            raise
    async def search_cases(self, search_query: str) -> List[Case]:
        """Search cases by customer name, email, or case ID"""
        try:
            # Search by case ID (exact match)
            cases = []
            case_id_query = self.db.collection("cases").where("case_id", "==", search_query.upper())
            docs = await case_id_query.get()
            
            for doc in docs:
                case_data = doc.to_dict()
                case_data["id"] = doc.id
                case_data = self._prepare_from_firestore(case_data)
                cases.append(Case(**case_data))
            
            # Search by customer name (partial match - limited in Firestore)
            # Note: For full-text search, consider using Algolia or Elasticsearch
            name_query = self.db.collection("cases").where("customer.name", ">=", search_query)
            name_query = name_query.where("customer.name", "<=", search_query + "\uf8ff")
            docs = await name_query.get()
            
            for doc in docs:
                case_data = doc.to_dict()
                case_data["id"] = doc.id
                case_data = self._prepare_from_firestore(case_data)
                case = Case(**case_data)
                if case not in cases:  # Avoid duplicates
                    cases.append(case)
            
            return cases
            
        except Exception as e:
            logger.error("Failed to search cases", query=search_query, error=str(e))
            raise
    
    async def get_dashboard_stats(self) -> DashboardStats:
        """Get dashboard statistics"""
        try:
            stats = DashboardStats()
            
            # Get active cases count
            active_query = self.db.collection("cases").where("status", "in", [
                CaseStatus.PENDING.value, 
                CaseStatus.PROCESSING.value
            ])
            active_docs = await active_query.get()
            stats.active_cases = len(active_docs)
            
            # Get pending review count
            review_query = self.db.collection("cases").where("status", "==", CaseStatus.REVIEW_REQUIRED.value)
            review_docs = await review_query.get()
            stats.pending_review = len(review_docs)
            
            # Get completed cases count
            completed_query = self.db.collection("cases").where("status", "==", CaseStatus.COMPLETED.value)
            completed_docs = await completed_query.get()
            stats.completed = len(completed_docs)
            
            # Get high risk cases count
            high_risk_query = self.db.collection("cases").where("risk_level", "==", RiskLevel.HIGH.value)
            high_risk_docs = await high_risk_query.get()
            stats.high_risk = len(high_risk_docs)
            
            # Get recent cases (last 10)
            recent_query = self.db.collection("cases").order_by("created_at", direction=firestore.Query.DESCENDING).limit(10)
            recent_docs = await recent_query.get()
            
            for doc in recent_docs:
                case_data = doc.to_dict()
                case_data["id"] = doc.id
                case_data = self._prepare_from_firestore(case_data)
                stats.recent_cases.append(Case(**case_data))
            
            # Get risk distribution
            all_cases_query = self.db.collection("cases")
            all_docs = await all_cases_query.get()
            
            risk_distribution = {"low": 0, "medium": 0, "high": 0, "critical": 0}
            for doc in all_docs:
                risk_level = doc.to_dict().get("risk_level")
                if risk_level in risk_distribution:
                    risk_distribution[risk_level] += 1
            
            stats.risk_distribution = risk_distribution
            
            # Get processing trends (last 7 days)
            end_date = datetime.utcnow()
            start_date = end_date - timedelta(days=7)
            
            trends_query = self.db.collection("cases").where("created_at", ">=", start_date)
            trends_docs = await trends_query.get()
            
            # Group by day
            daily_counts = {}
            for doc in trends_docs:
                created_at = doc.to_dict().get("created_at")
                if isinstance(created_at, datetime):
                    day_key = created_at.strftime("%Y-%m-%d")
                    daily_counts[day_key] = daily_counts.get(day_key, 0) + 1
            
            stats.processing_trends = {
                "labels": list(daily_counts.keys()),
                "values": list(daily_counts.values())
            }
            
            return stats
            
        except Exception as e:
            logger.error("Failed to get dashboard stats", error=str(e))
            raise
    
    # Document management methods
    async def add_document_to_case(self, case_id: str, document: Document) -> str:
        """Add document to case"""
        try:
            doc_ref = self.db.collection("documents").document()
            document.id = doc_ref.id
            document.case_id = case_id
            
            document_data = document.dict()
            document_data = self._prepare_for_firestore(document_data)
            
            await doc_ref.set(document_data)
            
            # Update case's documents array
            case_ref = self.db.collection("cases").document(case_id)
            await case_ref.update({
                "updated_at": datetime.utcnow()
            })
            
            logger.info("Document added to case", case_id=case_id, document_id=document.id)
            return document.id
            
        except Exception as e:
            logger.error("Failed to add document to case", case_id=case_id, error=str(e))
            raise
    
    async def get_case_documents(self, case_id: str) -> List[Document]:
        """Get all documents for a case"""
        try:
            query = self.db.collection("documents").where("case_id", "==", case_id)
            docs = await query.get()
            
            documents = []
            for doc in docs:
                doc_data = doc.to_dict()
                doc_data["id"] = doc.id
                doc_data = self._prepare_from_firestore(doc_data)
                documents.append(Document(**doc_data))
            
            return documents
            
        except Exception as e:
            logger.error("Failed to get case documents", case_id=case_id, error=str(e))
            raise
    
    # Audit trail methods
    async def _create_audit_entry(
        self, 
        case_id: str, 
        action: str, 
        user_id: str, 
        user_name: str,
        details: Dict[str, Any],
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None
    ) -> str:
        """Create audit trail entry"""
        try:
            audit_ref = self.db.collection("audit_trail").document()
            
            audit_data = {
                "id": audit_ref.id,
                "case_id": case_id,
                "action": action,
                "user_id": user_id,
                "user_name": user_name,
                "details": details,
                "ip_address": ip_address,
                "user_agent": user_agent,
                "timestamp": datetime.utcnow()
            }
            
            audit_data = self._prepare_for_firestore(audit_data)
            await audit_ref.set(audit_data)
            
            return audit_ref.id
            
        except Exception as e:
            logger.error("Failed to create audit entry", error=str(e))
            raise
    
    async def get_case_audit_trail(self, case_id: str) -> List[Dict[str, Any]]:
        """Get audit trail for a case"""
        try:
            query = self.db.collection("audit_trail").where("case_id", "==", case_id)
            query = query.order_by("timestamp", direction=firestore.Query.DESCENDING)
            
            docs = await query.get()
            
            audit_entries = []
            for doc in docs:
                entry = doc.to_dict()
                entry["id"] = doc.id
                entry = self._prepare_from_firestore(entry)
                audit_entries.append(entry)
            
            return audit_entries
            
        except Exception as e:
            logger.error("Failed to get case audit trail", case_id=case_id, error=str(e))
            raise
    
    # Utility methods
    def _prepare_for_firestore(self, data: Any) -> Any:
        """Prepare data for Firestore storage (handle datetime serialization)"""
        if isinstance(data, dict):
            return {k: self._prepare_for_firestore(v) for k, v in data.items()}
        elif isinstance(data, list):
            return [self._prepare_for_firestore(item) for item in data]
        elif isinstance(data, datetime):
            return data  # Firestore handles datetime objects natively
        else:
            return data
    
    def _prepare_from_firestore(self, data: Any) -> Any:
        """Prepare data from Firestore (handle datetime deserialization)"""
        if isinstance(data, dict):
            return {k: self._prepare_from_firestore(v) for k, v in data.items()}
        elif isinstance(data, list):
            return [self._prepare_from_firestore(item) for item in data]
        else:
            return data

    async def upload_files_to_case_folder(self, bucket_name, case_id, file_paths):
        """
        Upload multiple files to a 'folder' named after the case_id in a GCS bucket.
        :param bucket_name: str - GCS bucket name
        :param case_id: str - Unique case identifier
        :param file_paths: List[str] - Local file paths to upload
        """
        storage_client = storage.Client(
            project="aiartisans-7-ebdb"
        )
        bucket = storage_client.bucket(bucket_name)

        folder_prefix = f"cases/{case_id}/"

        for file_path in file_paths:
            filename = os.path.basename(file_path)
            blob_name = folder_prefix + filename
            blob = bucket.blob(blob_name)
            blob.upload_from_filename(file_path)
            print(f"Uploaded {file_path} to gs://{bucket_name}/{blob_name}")

