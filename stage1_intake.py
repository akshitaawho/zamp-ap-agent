import io
import json
import hashlib
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
from pypdf import PdfReader


@dataclass
class IngestionPacket:
    run_id: str
    timestamp: str
    filename: str
    file_size_kb: float
    page_count: int
    doc_mode: str  # "NATIVE_TEXT" or "SCANNED_IMAGE"
    extracted_char_count: int
    sha256_hash: str
    warnings: list[str]
    is_exact_duplicate: bool
    duplicate_run_id: Optional[str]
    raw_bytes: bytes


def _generate_run_id() -> str:
    now = datetime.now(timezone.utc)
    return f"RUN-{now.strftime('%Y%m%d-%H%M%S')}"


def _check_binary_duplicate(sha256_hash: str, history_path: str = "data/run_history.json") -> Optional[str]:
    path = Path(history_path)
    if not path.exists():
        return None
    try:
        with open(path, "r") as f:
            history = json.load(f)
        for record in history:
            if record.get("sha256_hash") == sha256_hash:
                return record.get("run_id")
    except Exception:
        return None
    return None


def run_stage1_intake(filename: str, file_bytes: bytes) -> tuple[Optional[IngestionPacket], Optional[str]]:
    """
    Validates raw PDF bytes, detects Native Text vs Scanned Image mode,
    computes SHA-256 fingerprint, and checks for exact binary duplicates.
    Returns (IngestionPacket, error_message).
    """
    # 1.1 Size Gate (0 KB < size <= 10 MB)
    size_bytes = len(file_bytes)
    if size_bytes == 0:
        return None, "Uploaded file is empty (0 KB)."
    if size_bytes > 10 * 1024 * 1024:
        return None, f"File exceeds 10 MB limit ({size_bytes / (1024 * 1024):.2f} MB)."

    # 1.2 Magic-Byte Guard & PDF Structure Inspection
    if not file_bytes.startswith(b"%PDF-"):
        return None, "Invalid file format: missing %PDF- header. Please upload a valid PDF."

    try:
        reader = PdfReader(io.BytesIO(file_bytes))
        page_count = len(reader.pages)
        if page_count == 0:
            return None, "PDF contains 0 pages."
    except Exception as e:
        return None, f"Corrupt or encrypted PDF could not be read: {e}"

    warnings = []
    if page_count > 5:
        warnings.append(f"MULTI_PAGE_REVIEW ({page_count} pages detected)")

    # Check embedded text length to classify Native Text vs Scanned Image
    total_chars = 0
    for page in reader.pages:
        text = page.extract_text() or ""
        total_chars += len(text.strip())

    doc_mode = "NATIVE_TEXT" if total_chars >= 50 else "SCANNED_IMAGE"
    if doc_mode == "SCANNED_IMAGE":
        warnings.append("Low embedded text detected — routing to Gemini Multimodal Vision")

    # 1.3 Cryptographic Fingerprinting & Exact-File Deduplication
    sha256_hash = hashlib.sha256(file_bytes).hexdigest()
    dup_run_id = _check_binary_duplicate(sha256_hash)

    packet = IngestionPacket(
        run_id=_generate_run_id(),
        timestamp=datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
        filename=filename,
        file_size_kb=round(size_bytes / 1024, 2),
        page_count=page_count,
        doc_mode=doc_mode,
        extracted_char_count=total_chars,
        sha256_hash=sha256_hash,
        warnings=warnings,
        is_exact_duplicate=dup_run_id is not None,
        duplicate_run_id=dup_run_id,
        raw_bytes=file_bytes,
    )
    return packet, None