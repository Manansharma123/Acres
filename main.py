"""
Multi-Node LangGraph Application with FastAPI WebSocket Backend
================================================================

Main application entry point with FastAPI server and WebSocket support.
"""

import asyncio
import json
import logging
import uuid
import tempfile
import os
from contextlib import asynccontextmanager
from typing import Dict, Any, Optional

import uvicorn
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import get_settings
from app.core.session_manager import SessionManager
from app.core.router import Router
from app.utils.logger import setup_logger


def filter_rag_sections(result):
    """Remove RAG analysis sections, keep only AI response."""
    if isinstance(result, dict):
        # Keep only the AI response fields
        filtered = {}
        
        # Priority order for response content
        if 'final_response' in result:
            filtered['final_response'] = result['final_response']
        elif 'response' in result:
            filtered['final_response'] = result['response']
        elif 'answer' in result:
            filtered['final_response'] = result['answer']
        else:
            # Fallback - look for any text response
            for key, value in result.items():
                if isinstance(value, str) and len(value) > 50:
                    filtered['final_response'] = value
                    break
        
        filtered['status'] = result.get('status', 'success')
        return filtered
    
    return result


# Setup logging
logger = setup_logger(__name__)
settings = get_settings()

# Global session manager and router
session_manager = SessionManager()
router = Router()

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan manager."""
    logger.info("Starting Multi-Node LangGraph Application")
    # Initialize router and load models
    await router.initialize()
    yield
    logger.info("Shutting down application")

app = FastAPI(
    title="Proptek Multi-Node LangGraph API",
    description="LangGraph-based backend with RAG, Maps, Meeting booking, and SQL capabilities",
    version="1.0.0",
    lifespan=lifespan
)

# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

class ConnectionManager:
    """Manages WebSocket connections."""
    
    def __init__(self):
        self.active_connections: Dict[str, WebSocket] = {}
    
    async def connect(self, websocket: WebSocket, session_id: str):
        """Accept WebSocket connection and register session."""
        await websocket.accept()
        self.active_connections[session_id] = websocket
        logger.info(f"WebSocket connected: {session_id}")
    
    def disconnect(self, session_id: str):
        """Remove connection from active connections."""
        if session_id in self.active_connections:
            del self.active_connections[session_id]
            logger.info(f"WebSocket disconnected: {session_id}")
    
    async def send_message(self, session_id: str, message: dict):
        """Send message to specific session."""
        if session_id in self.active_connections:
            try:
                websocket = self.active_connections[session_id]
                await websocket.send_text(json.dumps(message))
            except Exception as e:
                logger.warning(f"Failed to send message to {session_id}: {str(e)}")
                # Remove the connection if it's closed
                self.disconnect(session_id)

manager = ConnectionManager()

@app.post("/ingest-document")
async def ingest_document(file: UploadFile = File(...)):
    """Upload and process document - CLEAN VERSION without RAG analysis output."""
    temp_file_path = None
    try:
        logger.info(f"📄 Processing upload: {file.filename}")
        
        # 1. Validate file type
        allowed_types = [
            'application/pdf', 
            'text/plain', 
            'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
        ]
        if file.content_type not in allowed_types:
            raise HTTPException(status_code=400, detail="Unsupported file type")
        
        # 2. Save uploaded file
        content = await file.read()
        if len(content) == 0:
            raise HTTPException(status_code=400, detail="Empty file uploaded")
            
        with tempfile.NamedTemporaryFile(delete=False, suffix=f"_{file.filename}") as tmp_file:
            tmp_file.write(content)
            temp_file_path = tmp_file.name
        
        logger.info(f"✅ File saved temporarily: {temp_file_path}")
        
        # 3. Get RAG node
        rag_node = None
        if hasattr(router, 'use_langgraph') and router.use_langgraph and router.langgraph_router:
            rag_node = router.langgraph_router.nodes.get('rag')
        else:
            rag_node = router.nodes.get('rag')
            
        if not rag_node:
            raise HTTPException(status_code=500, detail="RAG node not available")
        
        # 4. Initialize RAG node if needed
        if not getattr(rag_node, 'is_initialized', False):
            logger.info("Initializing RAG node...")
            await rag_node.initialize()
        
        # 5. Process document silently (no analysis output)
        logger.info(f"Processing document into RAG system...")
        success = await rag_node.ingest_document(temp_file_path)
        
        # 6. Clean up temp file immediately
        if temp_file_path and os.path.exists(temp_file_path):
            os.unlink(temp_file_path)
            temp_file_path = None
        
        if success:
            # Get simple document count
            doc_count = len(getattr(rag_node, 'documents', []))
            
            # CLEAN RESPONSE - No RAG analysis output
            return {
                "status": "success",
                "message": f"Document '{file.filename}' uploaded and processed successfully",
                "details": {
                    "filename": file.filename,
                    "size_mb": round(len(content) / 1024 / 1024, 2),
                    "total_documents": doc_count
                }
            }
        else:
            raise HTTPException(status_code=500, detail="Document processing failed")
            
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"❌ Error in document upload: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Upload failed: {str(e)}")
        
    finally:
        # Cleanup in case of any error
        if temp_file_path and os.path.exists(temp_file_path):
            try:
                os.unlink(temp_file_path)
                logger.info("🗑️ Cleaned up temporary file")
            except:
                pass


@app.get("/test-rag")
async def test_rag_query(query: str = "What are the terms mentioned in the LAP agreement?"):
    """Simple HTTP endpoint to test RAG functionality."""
    try:
        # Get RAG node
        rag_node = router.nodes.get('rag')
        if not rag_node:
            return {"error": "RAG node not available"}
        
        # Process query
        result = await rag_node.process_async({
            'query': query,
            'meta': {},
            'context': {}
        })
        
        return {
            "query": query,
            "result": result,
            "status": "success"
        }
        
    except Exception as e:
        return {"error": str(e), "status": "failed"}

@app.get("/query")
async def process_query(query: str, session_id: str = None):
    """HTTP endpoint for processing queries through the full router."""
    print(f"🔍 FastAPI - /query endpoint called with: '{query}'")
    print(f"🔍 FastAPI - Session ID: {session_id}")
    
    try:
        if not session_id:
            session_id = f"http-session-{uuid.uuid4().hex[:8]}"
            print(f"🔍 FastAPI - Generated session ID: {session_id}")
        
        print(f"🔍 FastAPI - About to call router.handle_query")
        # Process through full router
        result = await router.handle_query(
            query=query,
            meta={},
            session_id=session_id
        )
        
        print(f"🔍 FastAPI - Router returned result with keys: {list(result.keys())}")
        print(f"🔍 FastAPI - Result intents: {result.get('intents', [])}")
        print(f"🔍 FastAPI - Result node_results count: {len(result.get('node_results', []))}")
        
        response = {
            "query": query,
            "session_id": session_id,
            "result": result,
            "status": "success"
        }
        
        print(f"🔍 FastAPI - Returning response with status: success")
        return response
        
    except Exception as e:
        print(f"❌ FastAPI - Exception in /query endpoint: {str(e)}")
        logger.error(f"Error in /query endpoint: {str(e)}", exc_info=True)
        return {"error": str(e), "status": "failed"}

@app.get("/")
async def root():
    """Health check endpoint."""
    return {"message": "Proptek Multi-Node LangGraph API is running"}

@app.get("/health")
async def health_check():
    """Detailed health check."""
    return {
        "status": "healthy",
        "version": "1.0.0",
        "router_status": "initialized" if router.is_initialized else "not_initialized",
        "active_sessions": len(session_manager.active_sessions)
    }

@app.websocket("/ws/{session_id}")
async def websocket_endpoint(websocket: WebSocket, session_id: str):
    await manager.connect(websocket, session_id)
    session = session_manager.create_session(session_id)
    
    try:
        async def stream_callback(chunk: dict):
            """Filter out RAG sections during streaming."""
            # Only stream if it's not RAG analysis sections
            chunk_str = str(chunk).lower()
            if 'rag analysis' not in chunk_str and 'section' not in chunk_str:
                await manager.send_message(session_id, {
                    "type": "stream",
                    "session_id": session_id,
                    "data": chunk
                })
        
        while True:
            data = await websocket.receive_text()
            message = json.loads(data)
            
            query = message.get('query', '')
            meta = message.get('meta', {})
            
            # Process through router
            result = await router.handle_query(
                query=query,
                meta=meta,
                session_id=session_id,
                stream_callback=stream_callback
            )
            
            # CLEAN RESULT - Keep only AI response
            # clean_result = {
            #     "final_response": result.get('final_response', ''),
            #     "status": "success"
            # }
            
            # Send only the AI response
            await manager.send_message(session_id, {
                "type": "final",
                "session_id": session_id,
                "data": result
            })
            
    except WebSocketDisconnect:
        manager.disconnect(session_id)


@app.get("/sessions/{session_id}")
async def get_session(session_id: str):
    """Get session information."""
    session = session_manager.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    return session

@app.delete("/sessions/{session_id}")
async def delete_session(session_id: str):
    """Delete a session."""
    success = session_manager.end_session(session_id)
    if not success:
        raise HTTPException(status_code=404, detail="Session not found")
    return {"message": "Session deleted successfully"}

if __name__ == "__main__":
    uvicorn.run(
        "main:app",
        host=settings.APP_HOST,
        port=settings.APP_PORT,
        reload=settings.DEV_MODE,
        log_level=settings.LOG_LEVEL.lower()
    )