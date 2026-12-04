import hashlib
import os
from pathlib import Path

import pandas as pd
from dotenv import load_dotenv
from pypdf import PdfReader
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_chroma import Chroma

PROJECT_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(PROJECT_ROOT / ".env")
VECTOR_DB_DIR = Path(
    os.getenv("VECTOR_DB_DIR", str(PROJECT_ROOT / "database" / "chroma"))
)
if not VECTOR_DB_DIR.is_absolute():
    VECTOR_DB_DIR = PROJECT_ROOT / VECTOR_DB_DIR

def process_unstructured_docs(file_path: str):
    """Extracts text from a TXT or PDF document and splits it into chunks."""
    if not os.path.exists(file_path):
        return []

    extension = os.path.splitext(file_path)[1].lower()
    if extension == ".txt":
        with open(file_path, "r", encoding="utf-8") as file:
            text = file.read()
    elif extension == ".pdf":
        reader = PdfReader(file_path)
        text = "\n".join(page.extract_text() or "" for page in reader.pages)
    else:
        return []

    if not text.strip():
        return []

    text_splitter = RecursiveCharacterTextSplitter(
        chunk_size=900,
        chunk_overlap=150,
        length_function=len
    )

    source_name = os.path.basename(file_path)
    return text_splitter.create_documents(
        texts=[text],
        metadatas=[{"source": source_name}],
    )


def load_documents_from_directory(directory: str):
    """Loads PDF and TXT knowledge files from the shared data directory."""
    documents = []
    for filename in sorted(os.listdir(directory)):
        if os.path.splitext(filename)[1].lower() in {".pdf", ".txt"}:
            documents.extend(process_unstructured_docs(os.path.join(directory, filename)))
    return documents


def build_vector_store(docs, embedding_model):
    """Adds documents to the persistent collection, replacing stale source chunks."""
    if not docs:
        return None

    vector_store = load_vector_store(embedding_model)
    documents_by_source = {}
    for document in docs:
        documents_by_source.setdefault(document.metadata["source"], []).append(document)

    for source, source_docs in documents_by_source.items():
        fingerprint = hashlib.sha256(
            "\n".join(document.page_content for document in source_docs).encode("utf-8")
        ).hexdigest()
        existing = vector_store._collection.get(
            where={"source": source},
            include=["metadatas"],
        )
        existing_metadata = existing["metadatas"]
        if existing_metadata and all(
            metadata.get("content_hash") == fingerprint for metadata in existing_metadata
        ):
            continue

        if existing["ids"]:
            vector_store._collection.delete(where={"source": source})
        for document in source_docs:
            document.metadata["content_hash"] = fingerprint
        vector_store.add_documents(source_docs)

    return vector_store


def load_vector_store(embedding_model):
    """Opens the persistent collection for Gemini embeddings."""
    return Chroma(
        collection_name="factory_manuals_gemini",
        embedding_function=embedding_model,
        persist_directory=VECTOR_DB_DIR,
    )

def load_local_dataframes(directory: str):
    """Loads supported structured files and classifies them by their columns."""
    log_frames = []
    inventory_frames = []
    log_sources = []
    inventory_sources = []
    for filename in sorted(os.listdir(directory)):
        file_path = os.path.join(directory, filename)
        extension = os.path.splitext(filename)[1].lower()
        if extension == ".csv":
            sheets = {filename: pd.read_csv(file_path)}
        elif extension in {".xls", ".xlsx", ".xlsm"}:
            sheets = pd.read_excel(file_path, sheet_name=None)
        else:
            continue

        for sheet_name, frame in sheets.items():
            source_name = (
                filename
                if sheet_name == filename
                else f"{filename} ({sheet_name})"
            )
            if "Error_Code" in frame.columns:
                log_frames.append(frame)
                log_sources.append(source_name)
            if "SKU" in frame.columns:
                inventory_frames.append(frame)
                inventory_sources.append(source_name)

    dataframes = {}
    if log_frames:
        dataframes["logs"] = pd.concat(log_frames, ignore_index=True)
        dataframes["logs"].attrs["sources"] = log_sources
    if inventory_frames:
        dataframes["inventory"] = pd.concat(inventory_frames, ignore_index=True)
        dataframes["inventory"].attrs["sources"] = inventory_sources
    return dataframes
