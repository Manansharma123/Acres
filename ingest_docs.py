#!/usr/bin/env python3
"""
Document ingestion script for adding legal documents to the RAG system.
"""

import asyncio
import sys
from pathlib import Path

# Add the project root to Python path
project_root = Path(__file__).parent
sys.path.insert(0, str(project_root))

from app.nodes.rag_node import RAGNode
from app.utils.logger import setup_logger

logger = setup_logger(__name__)

async def ingest_documents():
    """Ingest legal documents into the RAG system."""
    logger.info("Starting document ingestion...")
    
    try:
        # Initialize RAG node
        rag_node = RAGNode()
        await rag_node.initialize()
        
        # Find legal documents
        legal_docs_path = Path("data/legal_docs")
        if not legal_docs_path.exists():
            logger.error("Legal documents directory not found")
            return
        
        pdf_files = list(legal_docs_path.glob("*.pdf"))
        if not pdf_files:
            logger.warning("No PDF files found in legal documents directory")
            return
        
        # Ingest each document
        successful_ingests = 0
        for pdf_file in pdf_files:
            logger.info(f"Ingesting: {pdf_file.name}")
            success = await rag_node.ingest_document(str(pdf_file))
            
            if success:
                successful_ingests += 1
                logger.info(f"✅ Successfully ingested: {pdf_file.name}")
            else:
                logger.error(f"❌ Failed to ingest: {pdf_file.name}")
        
        logger.info(f"Document ingestion completed: {successful_ingests}/{len(pdf_files)} successful")
        
    except Exception as e:
        logger.error(f"Error during document ingestion: {str(e)}", exc_info=True)

if __name__ == "__main__":
    asyncio.run(ingest_documents())