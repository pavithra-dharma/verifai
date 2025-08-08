from fastapi import APIRouter, UploadFile, File, Form, HTTPException
from typing import List
from google.cloud import storage
import os
import logging

router = APIRouter()
logger = logging.getLogger(__name__)

GCS_BUCKET_NAME = "digital_kyc_documents"
GCP_PROJECT_ID = "aiartisans-7-ebdb"

@router.post("/upload-documents/")
async def upload_documents_to_case(
    case_id: str = Form(...),
    files: List[UploadFile] = File(...)
):
    """
    Upload multiple files to GCS under cases/<case_id>/ folder
    """
    try:
        # Initialize GCS client
        storage_client = storage.Client(project=GCP_PROJECT_ID)
        bucket = storage_client.bucket(GCS_BUCKET_NAME)
        folder_prefix = f"cases/{case_id}/"

        for file in files:
            filename = file.filename
            blob_name = folder_prefix + filename
            blob = bucket.blob(blob_name)

            content = await file.read()
            blob.upload_from_string(content, content_type=file.content_type)

            logger.info(f"Uploaded file to gs://{GCS_BUCKET_NAME}/{blob_name}")

        return {
            "message": f"{len(files)} file(s) uploaded to case {case_id}.",
            "uploaded_files": [file.filename for file in files]
        }

    except Exception as e:
        logger.error(f"Upload failed: {str(e)}")
        raise HTTPException(status_code=500, detail="File upload failed.")
