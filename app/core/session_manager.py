"""Session management for WebSocket connections."""

import time
import uuid
from typing import Dict, List, Optional, Any
from dataclasses import dataclass, field
from datetime import datetime

from app.core.config import get_settings

settings = get_settings()


@dataclass
class Message:
    """Represents a message in a conversation."""
    role: str  # 'user' or 'assistant'
    content: str
    metadata: Dict[str, Any] = field(default_factory=dict)
    timestamp: datetime = field(default_factory=datetime.now)


@dataclass 
class Session:
    """Represents a user session."""
    session_id: str
    created_at: datetime = field(default_factory=datetime.now)
    last_activity: datetime = field(default_factory=datetime.now)
    messages: List[Message] = field(default_factory=list)
    context: Dict[str, Any] = field(default_factory=dict)
    is_active: bool = True


class SessionManager:
    """Manages WebSocket sessions and conversation history."""
    
    def __init__(self):
        self.active_sessions: Dict[str, Session] = {}
        self.session_timeout = settings.SESSION_TIMEOUT
    
    def create_session(self, session_id: Optional[str] = None) -> Session:
        """Create a new session or return existing one."""
        if session_id is None:
            session_id = str(uuid.uuid4())
        
        if session_id in self.active_sessions:
            session = self.active_sessions[session_id]
            session.last_activity = datetime.now()
            return session
        
        session = Session(session_id=session_id)
        self.active_sessions[session_id] = session
        return session
    
    def get_session(self, session_id: str) -> Optional[Session]:
        """Get session by ID."""
        return self.active_sessions.get(session_id)
    
    def add_message(self, session_id: str, role: str, content: str, metadata: Dict[str, Any] = None):
        """Add a message to session history."""
        if metadata is None:
            metadata = {}
            
        session = self.get_session(session_id)
        if session:
            message = Message(role=role, content=content, metadata=metadata)
            session.messages.append(message)
            session.last_activity = datetime.now()
    
    def update_context(self, session_id: str, context_update: Dict[str, Any]):
        """Update session context."""
        session = self.get_session(session_id)
        if session:
            session.context.update(context_update)
            session.last_activity = datetime.now()
    
    def end_session(self, session_id: str) -> bool:
        """End a session and clean up."""
        if session_id in self.active_sessions:
            session = self.active_sessions[session_id]
            session.is_active = False
            del self.active_sessions[session_id]
            return True
        return False
    
    def cleanup_expired_sessions(self):
        """Remove expired sessions."""
        current_time = datetime.now()
        expired_sessions = []
        
        for session_id, session in self.active_sessions.items():
            time_diff = (current_time - session.last_activity).total_seconds()
            if time_diff > self.session_timeout:
                expired_sessions.append(session_id)
        
        for session_id in expired_sessions:
            self.end_session(session_id)
    
    def get_conversation_history(self, session_id: str, limit: Optional[int] = None) -> List[Message]:
        """Get conversation history for a session."""
        session = self.get_session(session_id)
        if not session:
            return []
        
        messages = session.messages
        if limit:
            messages = messages[-limit:]
        
        return messages
    
    def get_session_summary(self, session_id: str) -> Dict[str, Any]:
        """Get session summary with statistics."""
        session = self.get_session(session_id)
        if not session:
            return {}
        
        return {
            "session_id": session.session_id,
            "created_at": session.created_at.isoformat(),
            "last_activity": session.last_activity.isoformat(),
            "message_count": len(session.messages),
            "is_active": session.is_active,
            "context_keys": list(session.context.keys())
        }