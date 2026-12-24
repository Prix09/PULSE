from pathlib import Path
from typing import Any

from app.config import get_settings, logger


class VectorSearchService:
    def __init__(self) -> None:
        self._client = None
        self._collection = None
        self._embedder = None

    def _ensure_initialized(self) -> bool:
        if self._collection is not None and self._embedder is not None:
            return True

        try:
            import chromadb
            from sentence_transformers import SentenceTransformer

            settings = get_settings()
            persistence_directory = Path(settings.chroma_persist_dir)
            persistence_directory.mkdir(
                parents=True,
                exist_ok=True,
            )

            self._client = chromadb.PersistentClient(
                path=str(persistence_directory)
            )

            self._collection = self._client.get_or_create_collection(
                name="pulse_athlete_notes",
                metadata={"hnsw:space": "cosine"},
            )

            self._embedder = SentenceTransformer(settings.embedding_model)

            logger.info(
                "Initialized ChromaDB + SentenceTransformer (%s)",
                settings.embedding_model,
            )

            return True

        except Exception as exc:
            logger.warning(
                "VectorSearchService unavailable: %s",
                exc,
            )
            return False

    def index_document(
        self,
        doc_id: str,
        text: str,
        metadata: dict[str, Any],
    ) -> bool:
        if not text.strip() or not self._ensure_initialized():
            return False

        try:
            embedding = self._embedder.encode([text])[0].tolist()

            cleaned_metadata = {
                key: str(value)
                for key, value in metadata.items()
            }

            self._collection.upsert(
                ids=[doc_id],
                embeddings=[embedding],
                documents=[text],
                metadatas=[cleaned_metadata],
            )

            return True

        except Exception as exc:
            logger.warning(
                "Failed to index document %s: %s",
                doc_id,
                exc,
            )
            return False

    def search(
        self,
        query: str,
        athlete_id: int | None = None,
        n_results: int = 4,
    ) -> list[dict[str, Any]]:
        if not query.strip() or not self._ensure_initialized():
            return []

        try:
            collection_size = self._collection.count()

            if collection_size == 0:
                return []

            query_embedding = self._embedder.encode([query])[0].tolist()

            athlete_filter = (
                {"athlete_id": str(athlete_id)}
                if athlete_id is not None
                else None
            )

            search_results = self._collection.query(
                query_embeddings=[query_embedding],
                n_results=min(n_results, collection_size),
                where=athlete_filter,
            )

            documents = search_results.get("documents", [[]])[0]
            metadata = search_results.get("metadatas", [[]])[0]
            distances = search_results.get("distances", [[]])[0]

            return [
                {
                    "text": document,
                    "metadata": document_metadata,
                    "distance": distance,
                }
                for document, document_metadata, distance in zip(
                    documents,
                    metadata,
                    distances,
                )
            ]

        except Exception as exc:
            logger.warning("Vector search failed: %s", exc)
            return []


vector_service = VectorSearchService()