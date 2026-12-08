from pathlib import Path

import chromadb
import pymupdf4llm
from llama_index.core import Document, Settings, StorageContext, VectorStoreIndex
from llama_index.core.node_parser import SentenceSplitter
from llama_index.core.response_synthesizers import get_response_synthesizer
from llama_index.embeddings.ollama import OllamaEmbedding
from llama_index.llms.ollama import Ollama
from llama_index.vector_stores.chroma import ChromaVectorStore


def configure_models(base_url: str, llm_name: str, embedding_name: str) -> None:
    Settings.llm = Ollama(model=llm_name, base_url=base_url, request_timeout=120.0)
    Settings.embed_model = OllamaEmbedding(model_name=embedding_name, base_url=base_url)
    Settings.node_parser = SentenceSplitter(chunk_size=800, chunk_overlap=120)


def get_vector_store(chroma_dir: Path, collection_name: str) -> tuple[ChromaVectorStore, StorageContext]:
    client = chromadb.PersistentClient(path=str(chroma_dir))
    collection = client.get_or_create_collection(collection_name)
    vector_store = ChromaVectorStore(chroma_collection=collection)
    return vector_store, StorageContext.from_defaults(vector_store=vector_store)


def extract_pdf_markdown(pdf_path: Path) -> str:
    pages = pymupdf4llm.to_markdown(str(pdf_path), page_chunks=True)
    return "\n\n".join(
        f"# Page {chunk.get('metadata', {}).get('page_number', index + 1)}\n\n{chunk['text']}"
        for index, chunk in enumerate(pages)
    )


def index_pdfs(pdf_paths: list[Path], chroma_dir: Path, collection_name: str) -> int:
    documents = []
    for pdf_path in pdf_paths:
        markdown = extract_pdf_markdown(pdf_path)
        if markdown.strip():
            documents.append(Document(text=markdown, metadata={"file_name": pdf_path.name, "source": str(pdf_path)}))

    if not documents:
        return 0

    vector_store, storage_context = get_vector_store(chroma_dir, collection_name)
    index = VectorStoreIndex.from_documents(documents, storage_context=storage_context, show_progress=True)
    return len(index.docstore.docs)


def reset_vector_index(chroma_dir: Path, collection_name: str) -> None:
    client = chromadb.PersistentClient(path=str(chroma_dir))
    if collection_name in [collection.name for collection in client.list_collections()]:
        client.delete_collection(collection_name)
    client.get_or_create_collection(collection_name)


def answer_from_documents(question: str, chroma_dir: Path, collection_name: str) -> tuple[str, list]:
    vector_store, storage_context = get_vector_store(chroma_dir, collection_name)
    index = VectorStoreIndex.from_vector_store(vector_store, storage_context=storage_context)
    retriever = index.as_retriever(similarity_top_k=5)
    nodes = retriever.retrieve(question)
    synthesizer = get_response_synthesizer(response_mode="compact")
    response = synthesizer.synthesize(question, nodes)
    return str(response), nodes
