import logging
from typing import List, Dict, Optional
from .supabase_service import supabase_service

logger = logging.getLogger(__name__)

class ChatHistoryService:
    def __init__(self):
        # Supabase is initialized in its own service
        pass

    def create_session(self, user_id: str, director: str, title: str = "Nueva Conversación") -> Optional[str]:
        """Creates a new chat session and returns its ID."""
        return supabase_service.create_chat_session(user_id, director, title)

    def add_message(self, session_id: str, role: str, content: str):
        """Adds a message to a session."""
        supabase_service.add_message(session_id, role, content)

    def get_user_sessions(self, user_id: str) -> List[Dict]:
        """Returns all sessions for a user, ordered by most recent update."""
        return supabase_service.get_user_sessions(user_id)

    def search_user_sessions(self, user_id: str, query: str) -> List[Dict]:
        """Sessions whose title or any message contains `query` (case-insensitive)."""
        sessions = self.get_user_sessions(user_id)
        q = query.strip().lower()[:100]
        if not q or not supabase_service.client:
            return sessions
        # Escape LIKE wildcards so the text is matched literally.
        pattern = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        ids = [s["id"] for s in sessions]
        hits = set()
        for i in range(0, len(ids), 100):  # batches keep the request URL short
            try:
                res = supabase_service.client.table("chat_messages").select("session_id") \
                    .in_("session_id", ids[i:i + 100]).ilike("content", pattern).execute()
                hits.update(r["session_id"] for r in (res.data or []))
            except Exception as e:
                logger.error(f"Error searching messages: {e}")
        return [s for s in sessions if s["id"] in hits or q in (s.get("title") or "").lower()]

    def get_session_owner(self, session_id: str) -> Optional[str]:
        """user_id that owns the session, or None if it does not exist."""
        if not supabase_service.client:
            return None
        try:
            res = supabase_service.client.table("chat_sessions").select("user_id") \
                .eq("id", session_id).limit(1).execute()
            return res.data[0]["user_id"] if res.data else None
        except Exception as e:
            logger.error(f"Error fetching session owner: {e}")
            return None

    def get_session_messages(self, session_id: str) -> List[Dict]:
        """Returns full message history for a session."""
        return supabase_service.get_session_messages(session_id)

    def update_session_title(self, session_id: str, title: str):
        """Updates the title of a session."""
        if supabase_service.client:
            try:
                supabase_service.client.table("chat_sessions").update({"title": title}).eq("id", session_id).execute()
            except Exception as e:
                logger.error(f"Error updating title: {e}")

    def delete_session(self, session_id: str):
        """Deletes a session and its messages."""
        if supabase_service.client:
            try:
                # Messages cascade delete automatically due to foreign key constraint
                supabase_service.client.table("chat_sessions").delete().eq("id", session_id).execute()
            except Exception as e:
                logger.error(f"Error deleting session: {e}")
