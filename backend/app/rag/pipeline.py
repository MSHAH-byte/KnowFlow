import hashlib
from typing import List, Dict, Any
from uuid import uuid4

from langchain_community.document_loaders import PyPDFLoader
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_core.documents import Document as LCDocument

from app.config import Settings
from app.lifespan import get_model_state


def get_embeddings(settings: Settings):
    """Get embeddings model - uses cached from lifespan if available."""
    model_state = get_model_state()
    if model_state.embeddings is not None:
        return model_state.embeddings

    # Fallback for non-lifespan contexts (tests, scripts)
    from langchain_huggingface import HuggingFaceEmbeddings
    return HuggingFaceEmbeddings(
        model_name=settings.embedding_model_name,
        cache_folder=settings.hf_home,
    )


def get_chroma_client(settings: Settings):
    """Get Chroma vector store - uses cached from lifespan if available."""
    model_state = get_model_state()
    if model_state.chroma_client is not None:
        return model_state.chroma_client

    # Fallback for non-lifespan contexts (tests, scripts)
    from langchain_chroma import Chroma
    embeddings = get_embeddings(settings)
    return Chroma(
        collection_name="knowflow_docs",
        embedding_function=embeddings,
        persist_directory=settings.chroma_persist_dir,
    )


def process_document_pipeline(
    pdf_bytes: bytes,
    document_id: str,
    user_id: str,
    settings: Settings,
    content_sha256: str = None,
) -> Dict[str, Any]:
    """Process PDF through the full RAG pipeline."""

    # Save PDF to temp file for PyPDFLoader
    import tempfile
    import os

    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
        tmp.write(pdf_bytes)
        tmp_path = tmp.name

    try:
        # Load PDF with PyPDFLoader
        loader = PyPDFLoader(tmp_path)
        docs = loader.load()

        # Extract page count
        page_count = len(docs)
        if not any(doc.page_content.strip() for doc in docs):
            raise ValueError("PDF contains no extractable text")

        # Split documents with RecursiveCharacterTextSplitter
        splitter = RecursiveCharacterTextSplitter(
            chunk_size=1000,
            chunk_overlap=200,
            length_function=len,
        )

        split_docs = splitter.split_documents(docs)

        # Enrich metadata with user_id, document_id, page numbers
        enriched_chunks = []
        for doc in split_docs:
            # PyPDFLoader uses 0-based page numbers, convert to 1-based
            page = doc.metadata.get("page", 0) + 1
            # Generate deterministic chunk ID
            chunk_id = f"{document_id}-p{page}-c{len([c for c in enriched_chunks if c['page'] == page])}"

            enriched_chunks.append({
                "id": chunk_id,
                "user_id": user_id,
                "document_id": document_id,
                "page": page,
                "chunk_index_on_page": len([c for c in enriched_chunks if c["page"] == page]),
                "chunk_index_global": len(enriched_chunks),
                "text": doc.page_content,
            })

        if not enriched_chunks:
            raise ValueError("PDF contains no extractable text")

        # Get embeddings (cached from lifespan)
        embeddings = get_embeddings(settings)

        # Index in Chroma with user_id and document_id metadata (cached client)
        chroma = get_chroma_client(settings)

        # Prepare documents for Chroma
        chroma_docs = []
        for chunk in enriched_chunks:
            lc_doc = LCDocument(
                page_content=chunk["text"],
                metadata={
                    "user_id": chunk["user_id"],
                    "document_id": chunk["document_id"],
                    "chunk_id": chunk["id"],
                    "page": chunk["page"],
                    "chunk_index": chunk["chunk_index_global"],
                }
            )
            chroma_docs.append(lc_doc)

        # Add to Chroma with IDs
        chroma_ids = [chunk["id"] for chunk in enriched_chunks]
        chroma.add_documents(chroma_docs, ids=chroma_ids)

        # Generate summary from first page (first ~500 chars)
        summary = ""
        if docs:
            first_page = docs[0].page_content[:500]
            summary = first_page + "..." if len(docs[0].page_content) > 500 else first_page

        return {
            "page_count": page_count,
            "chunk_count": len(enriched_chunks),
            "chunks": enriched_chunks,
            "summary": summary,
            "sha256": content_sha256,
        }

    finally:
        # Clean up temp file
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)


def delete_document_chunks(user_id: str, document_id: str, settings: Settings) -> int:
    """Delete all chunks for a document from Chroma."""
    chroma = get_chroma_client(settings)
    # Query for chunk IDs to delete
    results = chroma.get(
        where={
            "$and": [
                {"user_id": user_id},
                {"document_id": document_id}
            ]
        }
    )
    if results and results.get("ids"):
        chroma.delete(ids=results["ids"])
        return len(results["ids"])
    return 0


def rebuild_chroma_from_chunks(chunks: List[Dict], settings: Settings) -> int:
    """Rebuild Chroma index from chunk data (for recovery)."""
    chroma = get_chroma_client(settings)

    chroma_docs = []
    chroma_ids = []
    for chunk in chunks:
        lc_doc = LCDocument(
            page_content=chunk["text"],
            metadata={
                "user_id": chunk["user_id"],
                "document_id": chunk["document_id"],
                "chunk_id": chunk["id"],
                "page": chunk["page"],
                "chunk_index": chunk["chunk_index_global"],
            }
        )
        chroma_docs.append(lc_doc)
        chroma_ids.append(chunk["id"])

    if chroma_docs:
        chroma.add_documents(chroma_docs, ids=chroma_ids)

    return len(chroma_docs)
