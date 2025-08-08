from google.cloud import storage
import os

def upload_files_to_case_folder(bucket_name, case_id, file_paths):
    """
    Upload multiple files to a 'folder' named after the case_id in a GCS bucket.
    :param bucket_name: str - GCS bucket name
    :param case_id: str - Unique case identifier
    :param file_paths: List[str] - Local file paths to upload
    """
    # storage_client = storage.Client()
    storage_client = storage.Client(
        project="aiartisans-7-ebdb"  # required if not inferred from the service account
    )
    bucket = storage_client.bucket(bucket_name)

    folder_prefix = f"cases/{case_id}/"

    for file_path in file_paths:
        filename = os.path.basename(file_path)
        blob_name = folder_prefix + filename
        blob = bucket.blob(blob_name)
        blob.upload_from_filename(file_path)
        print(f"Uploaded {file_path} to gs://{bucket_name}/{blob_name}")

# Example usage
upload_files_to_case_folder(
    bucket_name="digital_kyc_documents",
    case_id="KYC-12345",
    file_paths=[
        "C:/Users/Pavithra D/Documents/vs_workspace/VerifAI/backend/app/utils/Alex_bankStatement_flagged.pdf",
        "C:/Users/Pavithra D/Documents/vs_workspace/VerifAI/backend/app/utils/Alex_SSN_flagged.docx",
    ]
)
