"""RAG Node for legal document retrieval and processing.

Hybrid retrieval:
 - TF-IDF to shortlist candidates (fast lexical match)
 - Semantic embeddings (sentence-transformers) to re-rank via cosine similarity
Removed FAISS entirely.
"""

import asyncio
import os
import pickle
from pathlib import Path
from typing import Dict, List, Any, Optional
import hashlib
import math
import re

import numpy as np
from transformers import AutoTokenizer, AutoModel
import torch
import PyPDF2

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from sklearn.decomposition import TruncatedSVD

from app.core.config import get_settings
from app.utils.logger import setup_logger

logger = setup_logger(__name__)
settings = get_settings()


class Document:
    """Represents a document chunk with metadata."""

    def __init__(self, content: str, metadata: Dict[str, Any]):
        self.content = content
        self.metadata = metadata
        self.chunk_id = self._generate_chunk_id()

    def _generate_chunk_id(self) -> str:
        """Generate unique chunk ID based on content hash."""
        content_hash = hashlib.md5(self.content.encode()).hexdigest()
        return f"{self.metadata.get('doc_id', 'unknown')}_{content_hash[:8]}"


class RAGNode:
    """Retrieval-Augmented Generation node for legal documents.

    Advanced hybrid retrieval:
     - TF-IDF with BM25 weighting for lexical matching
     - Semantic embeddings with sentence-transformers for semantic understanding
     - Metadata-aware chunking for better context
     - Advanced reranking with reciprocal rank fusion
     - Query expansion for better recall
    """

    def __init__(self):
        self.tokenizer = None
        self.model = None
        self.documents: List[Document] = []
        self.is_initialized = False
        self.vector_store_path = Path(settings.VECTOR_DB_PATH)
        self.vector_store_path.mkdir(exist_ok=True, parents=True)
        self.model_name = "sentence-transformers/all-MiniLM-L6-v2"

        # Advanced objects for hybrid retrieval
        self.tfidf_vectorizer: Optional[TfidfVectorizer] = None
        self.tfidf_matrix: Optional[np.ndarray] = None  # shape: (n_docs, n_vocab)
        self.doc_embeddings: Optional[np.ndarray] = None  # shape: (n_docs, embedding_dim)
        self.svd_model: Optional[TruncatedSVD] = None  # For dimensionality reduction
        self.tfidf_reduced: Optional[np.ndarray] = None  # Reduced TF-IDF matrix

        # file names for persistence
        self._docs_path = self.vector_store_path / "documents.pkl"
        self._tfidf_path = self.vector_store_path / "tfidf.pkl"
        self._embeddings_path = self.vector_store_path / "embeddings.npy"
        self._svd_path = self.vector_store_path / "svd.pkl"
        self._tfidf_reduced_path = self.vector_store_path / "tfidf_reduced.npy"

    async def initialize(self):
        """Initialize the RAG node with embedding model and vector store."""
        try:
            logger.info("Initializing RAG node...")

            # Load model and tokenizer
            self.tokenizer = AutoTokenizer.from_pretrained(self.model_name)
            self.model = AutoModel.from_pretrained(self.model_name)
            logger.info(f"Loaded embedding model: {self.model_name}")

            # Try to load existing vector store
            if await self._load_vector_store():
                logger.info("Loaded existing vector store")
            else:
                logger.info("No full vector store found, creating new one")
                await self._create_vector_store()

            self.is_initialized = True
            logger.info("RAG node initialization completed")

        except Exception as e:
            logger.error(f"Failed to initialize RAG node: {str(e)}", exc_info=True)
            raise

    async def _load_vector_store(self) -> bool:
        """Load TF-IDF vectorizer/matrix, embeddings and documents from disk."""
        try:
            if not (self._docs_path.exists() and self._tfidf_path.exists() and self._embeddings_path.exists()):
                return False

            # Load documents
            with open(self._docs_path, "rb") as f:
                self.documents = pickle.load(f)

            # Load TF-IDF vectorizer and matrix
            with open(self._tfidf_path, "rb") as f:
                tfidf_data = pickle.load(f)
                self.tfidf_vectorizer = tfidf_data.get("vectorizer")
                self.tfidf_matrix = tfidf_data.get("matrix")

            # Load embeddings (numpy)
            self.doc_embeddings = np.load(str(self._embeddings_path))

            # Load SVD model and reduced TF-IDF matrix if they exist
            if self._svd_path.exists() and self._tfidf_reduced_path.exists():
                with open(self._svd_path, "rb") as f:
                    self.svd_model = pickle.load(f)
                self.tfidf_reduced = np.load(str(self._tfidf_reduced_path))

            logger.info(f"Loaded vector store with {len(self.documents)} documents")
            return True

        except Exception as e:
            logger.error(f"Error loading vector store: {str(e)}", exc_info=True)
            return False

    async def _save_vector_store(self):
        """Save documents, TF-IDF vectorizer/matrix and embeddings to disk."""
        try:
            # Save documents
            with open(self._docs_path, "wb") as f:
                pickle.dump(self.documents, f)

            # Save TF-IDF stuff
            tfidf_data = {
                "vectorizer": self.tfidf_vectorizer,
                "matrix": self.tfidf_matrix
            }
            with open(self._tfidf_path, "wb") as f:
                pickle.dump(tfidf_data, f)

            # Save embeddings
            if self.doc_embeddings is not None:
                np.save(str(self._embeddings_path), self.doc_embeddings)

            # Save SVD model and reduced TF-IDF matrix
            if self.svd_model is not None:
                with open(self._svd_path, "wb") as f:
                    pickle.dump(self.svd_model, f)
                if self.tfidf_reduced is not None:
                    np.save(str(self._tfidf_reduced_path), self.tfidf_reduced)

            logger.info("Vector store (tfidf + embeddings + docs) saved successfully")

        except Exception as e:
            logger.error(f"Error saving vector store: {str(e)}", exc_info=True)

    async def _create_vector_store(self):
        """Create vector store from legal documents (TF-IDF + embeddings)."""
        try:
            legal_docs_path = Path("data/legal_docs")
            if not legal_docs_path.exists():
                logger.warning("Legal documents directory not found, initializing empty store")
                self.documents = []
                self.tfidf_vectorizer = TfidfVectorizer()
                self.tfidf_matrix = np.zeros((0, 0))
                self.doc_embeddings = np.zeros((0, self._embedding_dim_guess()))
                await self._save_vector_store()
                return

            pdf_files = list(legal_docs_path.glob("*.pdf"))
            if not pdf_files:
                logger.warning("No PDF files found in legal documents directory, creating empty store")
                self.documents = []
                self.tfidf_vectorizer = TfidfVectorizer()
                self.tfidf_matrix = np.zeros((0, 0))
                self.doc_embeddings = np.zeros((0, self._embedding_dim_guess()))
                await self._save_vector_store()
                return

            all_documents = []
            for pdf_file in pdf_files:
                docs = await self._process_pdf(pdf_file)
                all_documents.extend(docs)

            if not all_documents:
                logger.warning("No documents extracted from PDFs, creating empty store")
                self.documents = []
                self.tfidf_vectorizer = TfidfVectorizer()
                self.tfidf_matrix = np.zeros((0, 0))
                self.doc_embeddings = np.zeros((0, self._embedding_dim_guess()))
                await self._save_vector_store()
                return

            # Build TF-IDF matrix with advanced settings
            logger.info(f"Building TF-IDF for {len(all_documents)} chunks")
            texts = [d.content for d in all_documents]
            self.tfidf_vectorizer = TfidfVectorizer(
                max_features=getattr(settings, "TFIDF_MAX_FEATURES", 50000),
                ngram_range=(1, 2),  # Include bigrams for better matching
                min_df=1,  # Include terms that appear in at least 1 document
                max_df=0.95,  # Ignore terms that appear in more than 95% of documents
                sublinear_tf=True  # Apply sublinear tf scaling
            )
            self.tfidf_matrix = self.tfidf_vectorizer.fit_transform(texts)  # sparse matrix

            # Apply dimensionality reduction to TF-IDF matrix
            logger.info("Applying dimensionality reduction to TF-IDF matrix")
            n_components = min(100, self.tfidf_matrix.shape[1], self.tfidf_matrix.shape[0])
            self.svd_model = TruncatedSVD(n_components=n_components, random_state=42)
            self.tfidf_reduced = self.svd_model.fit_transform(self.tfidf_matrix)

            # Compute semantic embeddings
            logger.info("Computing semantic embeddings for document chunks")
            embeddings = await self._encode_texts(texts)
            self.doc_embeddings = embeddings.astype(np.float32)

            # Save docs and indexes
            self.documents = all_documents
            await self._save_vector_store()
            logger.info(f"Created advanced hybrid vector store with {len(all_documents)} documents")

        except Exception as e:
            logger.error(f"Error creating vector store: {str(e)}", exc_info=True)
            raise

    async def _process_pdf(self, pdf_path: Path) -> List[Document]:
        """Process a single PDF file into document chunks with metadata."""
        try:
            logger.info(f"Processing PDF: {pdf_path.name}")

            with open(pdf_path, "rb") as file:
                pdf_reader = PyPDF2.PdfReader(file)
                text = ""
                page_texts = []

                for page_num, page in enumerate(pdf_reader.pages):
                    page_text = page.extract_text() or ""
                    text += f"\n--- Page {page_num + 1} ---\n{page_text}"
                    page_texts.append({
                        "page_num": page_num + 1,
                        "content": page_text
                    })

            if not text.strip():
                logger.warning(f"No text extracted from {pdf_path.name}")
                return []

            # Split into chunks with metadata
            chunks = self._split_text_with_metadata(text, page_texts, settings.CHUNK_SIZE, settings.CHUNK_OVERLAP)

            documents = []
            for i, (chunk, metadata) in enumerate(chunks):
                if len(chunk.strip()) < 50:
                    continue
                doc = Document(
                    content=chunk,
                    metadata={
                        "doc_id": pdf_path.stem,
                        "filename": pdf_path.name,
                        "chunk_index": i,
                        "source_type": "pdf",
                        "page_num": metadata.get("page_num", 0),
                        "section_title": metadata.get("section_title", ""),
                        "paragraph_num": metadata.get("paragraph_num", 0)
                    }
                )
                documents.append(doc)

            logger.info(f"Created {len(documents)} chunks from {pdf_path.name}")
            return documents

        except Exception as e:
            logger.error(f"Error processing PDF {pdf_path}: {str(e)}", exc_info=True)
            return []

    def _split_text_with_metadata(self, text: str, page_texts: List[Dict], chunk_size: int, overlap: int) -> List[tuple]:
        """Split text into overlapping chunks with metadata."""
        # Extract sections and paragraphs for better chunking
        sections = self._extract_sections(text)
        paragraphs = self._extract_paragraphs(text)
        
        chunks = []
        words = text.split()
        
        start = 0
        chunk_index = 0
        while start < len(words):
            end = start + chunk_size
            chunk_words = words[start:end]
            chunk = " ".join(chunk_words)
            
            # Determine metadata for this chunk
            metadata = {
                "page_num": self._get_page_for_position(text, start, page_texts),
                "section_title": self._get_section_for_position(text, start, sections),
                "paragraph_num": self._get_paragraph_for_position(text, start, paragraphs)
            }
            
            chunks.append((chunk, metadata))
            chunk_index += 1

            if end >= len(words):
                break

            start = end - overlap

        return chunks

    def _extract_sections(self, text: str) -> List[Dict]:
        """Extract section headers from text."""
        sections = []
        # Look for common section patterns
        section_patterns = [
            r'\n\d+\.\s+[A-Z][^.]*',  # 1. Section Title
            r'\n[A-Z][^.]{2,50}\n',   # SECTION TITLE (in caps)
            r'\n\d+\.\d+\s+[A-Z][^.]*' # 1.1 Subsection Title
        ]
        
        for pattern in section_patterns:
            matches = re.finditer(pattern, text)
            for match in matches:
                sections.append({
                    "title": match.group().strip(),
                    "position": match.start()
                })
        
        return sorted(sections, key=lambda x: x["position"])

    def _extract_paragraphs(self, text: str) -> List[Dict]:
        """Extract paragraphs from text."""
        paragraphs = []
        # Split by double newlines to identify paragraphs
        para_texts = re.split(r'\n\s*\n', text)
        position = 0
        
        for i, para in enumerate(para_texts):
            para_start = text.find(para, position)
            if para_start != -1:
                paragraphs.append({
                    "index": i,
                    "position": para_start,
                    "length": len(para)
                })
                position = para_start + len(para)
        
        return paragraphs

    def _get_page_for_position(self, text: str, position: int, page_texts: List[Dict]) -> int:
        """Get the page number for a given position in the text."""
        char_count = 0
        for page_info in page_texts:
            char_count += len(page_info["content"])
            if position < char_count:
                return page_info["page_num"]
        return len(page_texts)  # Return last page if position is beyond

    def _get_section_for_position(self, text: str, position: int, sections: List[Dict]) -> str:
        """Get the section title for a given position in the text."""
        # Find the last section that starts before this position
        for section in reversed(sections):
            if section["position"] <= position:
                return section["title"]
        return ""

    def _get_paragraph_for_position(self, text: str, position: int, paragraphs: List[Dict]) -> int:
        """Get the paragraph number for a given position in the text."""
        for para in paragraphs:
            if para["position"] <= position < para["position"] + para["length"]:
                return para["index"]
        return 0

    def _split_text(self, text: str, chunk_size: int, overlap: int) -> List[str]:
        """Split text into overlapping chunks."""
        words = text.split()
        chunks = []

        start = 0
        while start < len(words):
            end = start + chunk_size
            chunk = " ".join(words[start:end])
            chunks.append(chunk)

            if end >= len(words):
                break

            start = end - overlap

        return chunks

    def _mean_pooling(self, model_output, attention_mask):
        """Mean pooling for sentence embeddings."""
        token_embeddings = model_output[0]  # First element contains all token embeddings
        input_mask_expanded = attention_mask.unsqueeze(-1).expand(token_embeddings.size()).float()
        return torch.sum(token_embeddings * input_mask_expanded, 1) / torch.clamp(input_mask_expanded.sum(1), min=1e-9)

    def _embedding_dim_guess(self) -> int:
        """A safe guess for embedding dimension if model not loaded yet."""
        # all-MiniLM-L6-v2 uses 384
        return getattr(settings, "EMBEDDING_DIM", 384)

    async def _encode_texts(self, texts: List[str]) -> np.ndarray:
        """Encode texts using the sentence-transformer model."""
        def encode_batch(text_batch):
            encoded_input = self.tokenizer(text_batch, padding=True, truncation=True, return_tensors="pt", max_length=512)
            with torch.no_grad():
                model_output = self.model(**encoded_input)
            sentence_embeddings = self._mean_pooling(model_output, encoded_input["attention_mask"])
            sentence_embeddings = torch.nn.functional.normalize(sentence_embeddings, p=2, dim=1)
            return sentence_embeddings.cpu().numpy()

        batch_size = getattr(settings, "EMBEDDING_BATCH_SIZE", 32)
        all_embeddings = []
        for i in range(0, len(texts), batch_size):
            batch = texts[i:i + batch_size]
            embeddings = await asyncio.to_thread(encode_batch, batch)
            all_embeddings.append(embeddings)
        if not all_embeddings:
            return np.zeros((0, self._embedding_dim_guess()), dtype=np.float32)
        return np.vstack(all_embeddings)

    def _expand_query(self, query: str) -> List[str]:
        """Expand query with synonyms and related terms for better recall."""
        # Simple query expansion - in a real implementation, you might use WordNet or other thesauri
        expanded_queries = [query]
        
        # Add common legal terms if not already present
        legal_terms = ["contract", "agreement", "clause", "provision", "section", "article", "party", "obligation"]
        query_lower = query.lower()
        
        # Special handling for definition queries
        if any(term in query_lower for term in ['what is', 'define', 'meaning of']):
            # Add terms that are commonly used in definitions
            definition_terms = ["means", "shall mean", "refers to", "is defined as", "definition"]
            for term in definition_terms:
                if term not in query_lower:
                    expanded_queries.append(f"{query} {term}")
        
        # Special handling for article queries
        if 'article' in query_lower:
            expanded_queries.append(f"{query} definitions")
            expanded_queries.append(f"{query} terms")
        
        for term in legal_terms:
            if term not in query_lower:
                expanded_queries.append(f"{query} {term}")
        
        return expanded_queries

    async def retrieve(self, query: str, top_k: Optional[int] = None) -> List[Dict[str, Any]]:
        """Retrieve relevant documents for a query using advanced hybrid TF-IDF + semantic rerank."""
        if not self.is_initialized:
            raise RuntimeError("RAG node not initialized")

        if top_k is None:
            top_k = settings.TOP_K_DOCUMENTS

        if not self.documents:
            return []

        try:
            # Expand query for better recall
            expanded_queries = self._expand_query(query)
            
            # Get results for each expanded query
            all_results = []
            for expanded_query in expanded_queries:
                results = await self._retrieve_single_query(expanded_query, top_k * 2)  # Get more results for reranking
                all_results.extend(results)
            
            # Deduplicate and rerank results
            unique_results = {}
            for result in all_results:
                chunk_id = result["chunk_id"]
                if chunk_id not in unique_results or result["similarity_score"] > unique_results[chunk_id]["similarity_score"]:
                    unique_results[chunk_id] = result
            
            # Convert to list and sort by similarity score
            final_results = list(unique_results.values())
            final_results.sort(key=lambda x: x["similarity_score"], reverse=True)
            
            # Return top_k results
            return final_results[:top_k]

        except Exception as e:
            logger.error(f"Error during retrieval: {str(e)}", exc_info=True)
            return []

    async def _retrieve_single_query(self, query: str, top_k: int) -> List[Dict[str, Any]]:
        """Retrieve documents for a single query using hybrid approach."""
        # 1) TF-IDF shortlist
        query_tfidf = self.tfidf_vectorizer.transform([query])  # shape (1, n_vocab)
        
        # Apply same dimensionality reduction to query
        if self.svd_model is not None:
            query_tfidf_reduced = self.svd_model.transform(query_tfidf)
            # Compute cosine similarities with reduced TF-IDF
            tfidf_scores = cosine_similarity(query_tfidf_reduced, self.tfidf_reduced).flatten()
        else:
            # Compute cosine similarities between query tfidf and all docs tfidf
            tfidf_scores = cosine_similarity(query_tfidf, self.tfidf_matrix).flatten()  # shape (n_docs,)

        # Get top N candidates from TF-IDF
        shortlist_n = getattr(settings, "SHORTLIST_K", max(50, top_k * 5))
        shortlist_n = min(shortlist_n, len(self.documents))
        if shortlist_n == 0:
            return []

        # argsort descending
        candidate_indices = np.argpartition(-tfidf_scores, shortlist_n - 1)[:shortlist_n]
        # sort candidates by tfidf score descending
        candidate_indices = candidate_indices[np.argsort(-tfidf_scores[candidate_indices])]

        # 2) Semantic re-rank on candidates
        query_embedding = await self._encode_texts([query])  # shape (1, dim)
        candidate_embeddings = self.doc_embeddings[candidate_indices]  # shape (shortlist_n, dim)

        # cosine similarity between query and candidates
        sim_scores = (candidate_embeddings @ query_embedding.T).flatten()  # since embeddings normalized

        # Advanced hybrid scoring with reciprocal rank fusion
        tfidf_cand_scores = tfidf_scores[candidate_indices]
        
        # Normalize scores to [0,1] for fusion
        def normalize_scores(scores):
            if len(scores) == 0:
                return scores
            min_score, max_score = np.min(scores), np.max(scores)
            if max_score > min_score:
                return (scores - min_score) / (max_score - min_score)
            return np.full_like(scores, 0.5)
        
        norm_tfidf = normalize_scores(tfidf_cand_scores)
        norm_sem = normalize_scores(sim_scores)
        
        # Reciprocal Rank Fusion (RRF)
        tfidf_ranks = np.argsort(-tfidf_cand_scores)  # Rank positions (0 = highest)
        sem_ranks = np.argsort(-sim_scores)  # Rank positions (0 = highest)
        
        # RRF formula: 1 / (rank + k) where k is a constant (typically 60)
        k = 60
        tfidf_rrf = 1.0 / (tfidf_ranks + 1 + k)  # +1 to convert 0-based to 1-based ranking
        sem_rrf = 1.0 / (sem_ranks + 1 + k)
        
        # Combine RRF scores
        hybrid_scores = tfidf_rrf + sem_rrf

        # select top_k from candidates by hybrid_scores
        top_k = min(top_k, len(candidate_indices))
        top_candidate_order = np.argpartition(-hybrid_scores, top_k - 1)[:top_k]
        selected_indices = candidate_indices[top_candidate_order]
        # Sort final results by hybrid_scores descending
        final_order = np.argsort(-hybrid_scores[top_candidate_order])
        selected_indices = selected_indices[final_order]

        results = []
        for idx in selected_indices:
            doc = self.documents[int(idx)]
            # similarity score we return is the hybrid score
            pos = np.where(candidate_indices == idx)[0]
            hybrid_score = float(hybrid_scores[pos[0]]) if pos.size > 0 else 0.0
            results.append({
                "content": doc.content,
                "metadata": doc.metadata,
                "chunk_id": doc.chunk_id,
                "similarity_score": float(hybrid_score),
                "tfidf_score": float(tfidf_cand_scores[pos[0]]) if pos.size > 0 else 0.0,
                "semantic_score": float(sim_scores[pos[0]]) if pos.size > 0 else 0.0
            })

        return results

    async def ingest_document(self, file_path: str) -> bool:
        """Ingest a new document into the RAG system.

        Simple approach: re-process all documents (recompute TF-IDF and embeddings).
        This is easier and safe for small/medium corpora. For very large corpora, we can implement incremental updates later.
        """
        try:
            logger.info(f"Ingesting new document: {file_path}")

            if not self.is_initialized:
                await self.initialize()

            new_docs = await self._process_pdf(Path(file_path))
            if not new_docs:
                logger.warning(f"No content extracted from {file_path}")
                return False

            # Append new docs to existing list
            self.documents.extend(new_docs)

            # Recompute TF-IDF for all documents (texts list)
            texts = [d.content for d in self.documents]
            if self.tfidf_vectorizer is None:
                self.tfidf_vectorizer = TfidfVectorizer(
                    max_features=getattr(settings, "TFIDF_MAX_FEATURES", 50000),
                    ngram_range=(1, 2),
                    min_df=1,
                    max_df=0.95,
                    sublinear_tf=True
                )
                self.tfidf_matrix = self.tfidf_vectorizer.fit_transform(texts)
            else:
                # fit a new vectorizer on full corpus for simplicity (keeps vocabulary consistent)
                self.tfidf_vectorizer = TfidfVectorizer(
                    max_features=getattr(settings, "TFIDF_MAX_FEATURES", 50000),
                    ngram_range=(1, 2),
                    min_df=1,
                    max_df=0.95,
                    sublinear_tf=True
                )
                self.tfidf_matrix = self.tfidf_vectorizer.fit_transform(texts)

            # Apply dimensionality reduction
            n_components = min(100, self.tfidf_matrix.shape[1], self.tfidf_matrix.shape[0])
            self.svd_model = TruncatedSVD(n_components=n_components, random_state=42)
            self.tfidf_reduced = self.svd_model.fit_transform(self.tfidf_matrix)

            # Recompute embeddings for all documents
            logger.info("Recomputing semantic embeddings for all documents (this may take a while)")
            embeddings = await self._encode_texts(texts)
            self.doc_embeddings = embeddings.astype(np.float32)

            # Save updated store
            await self._save_vector_store()

            logger.info(f"Successfully ingested {len(new_docs)} chunks from {Path(file_path).name}")
            return True

        except Exception as e:
            logger.error(f"Error ingesting document {file_path}: {str(e)}", exc_info=True)
            return False

    async def process_async(self, input_data: Dict[str, Any]) -> Dict[str, Any]:
        """Process RAG query asynchronously."""
        try:
            query = input_data.get("query", "")
            meta = input_data.get("meta", {})

            if not query:
                return {"retrieved_docs": [], "error": "No query provided"}

            retrieved_docs = await self.retrieve(query)

            context = {
                "retrieved_docs": retrieved_docs,
                "query": query,
                "total_docs_found": len(retrieved_docs)
            }

            sources = []
            for doc in retrieved_docs:
                source = {
                    "filename": doc["metadata"].get("filename", "Unknown"),
                    "chunk_id": doc["chunk_id"],
                    "doc_id": doc["metadata"].get("doc_id", "Unknown"),
                    "page_num": doc["metadata"].get("page_num", 0),
                    "similarity_score": doc["similarity_score"]
                }
                if source not in sources:
                    sources.append(source)

            context["sources"] = sources
            return context

        except Exception as e:
            logger.error(f"Error in RAG process_async: {str(e)}", exc_info=True)
            return {"retrieved_docs": [], "error": str(e)}

    def process(self, input_data: Dict[str, Any]) -> Dict[str, Any]:
        """Synchronous wrapper for process_async."""
        return asyncio.run(self.process_async(input_data))