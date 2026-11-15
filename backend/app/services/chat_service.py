"""
Chat Service - Handles AI conversations with Gemini
Migrated from agent_logic.py
"""

from google import genai
from google.genai import types
from typing import List, Dict, Optional
import os
import logging

from .personas import PERSONAS
from .tools import search_knowledge_base, search_brandfolder_catalog, browse_live_page, get_youtube_transcript
from .church_service import church_profile_service
from ..core.config import settings

logger = logging.getLogger(__name__)

# Tools the chat agent can call autonomously (agentic loop via google-genai AFC).
AGENT_TOOLS = [search_knowledge_base, search_brandfolder_catalog, browse_live_page, get_youtube_transcript]

DEEP_ANALYSIS_DIRECTIVE = """

## MODO CLARIDAD Y ANÁLISIS PROFUNDO ACTIVADO (PARA PASTORES, DIRECTORES Y LÍDERES DE ÁREA):
El usuario (que puede ser pastor, director, líder de grupo, maestro de niños, anfitrión o voluntario) necesita claridad profunda y entrenamiento práctico para resolver una situación o liderar mejor su área.
Antes de redactar tu respuesta, analiza las tensiones humanas, relacionales y ministeriales de fondo.
Estructura tu respuesta con claridad, empatía y enfoque 100% práctico:
1. **Claridad de Fondo y "El Win" (La Victoria):** Qué está ocurriendo realmente en esta situación y cuál es el verdadero objetivo ("la victoria") en esta área.
2. **Principio Rector (ADN Irresistible Agent):** Qué principio estratégico y pastoral aplica aquí y por qué.
3. **Plan de Acción Paso a Paso:** Qué hacer hoy mismo, cómo manejar la dinámica con las personas involucradas y qué errores comunes evitar.
4. **Guion Práctico / Qué Decir Exactamente:** Frases textuales, cálidas y claras listas para usar en la conversación, grupo o equipo.
"""

import re
from io import BytesIO

# Optional docx import with compatibility
try:
    from docx import Document
    from docx.shared import Pt, RGBColor
    try:
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        WD_ALIGN_CENTER = WD_ALIGN_PARAGRAPH.CENTER
    except ImportError:
        from docx.enum.text import WD_PARAGRAPH_ALIGNMENT
        WD_ALIGN_CENTER = WD_PARAGRAPH_ALIGNMENT.CENTER
    HAS_DOCX = True
except ImportError:
    HAS_DOCX = False
    logger.warning("python-docx not installed. Export will fail or fallback.")

class ChatService:
    """Service for handling AI chat conversations with Gemini"""
    
    def __init__(self, api_key: Optional[str] = None):
        """Initialize the chat service with Gemini API"""
        self.api_key = api_key or settings.google_api_key

        if self.api_key:
            self.client = genai.Client(
                api_key=self.api_key,
                http_options={"api_version": "v1beta"},
            )
            self.model_name = settings.gemini_model
        else:
            self.client = None

    
    def get_directors(self) -> List[Dict[str, str]]:
        """Get list of available directors"""
        directors = []
        for key in PERSONAS.keys():
            # Create a simple ID from the name (e.g., "Pastor Principal" -> "pastor_principal")
            simple_id = key.lower().replace(" ", "_").replace("(", "").replace(")", "")
            directors.append({
                "id": simple_id,
                "name": key,
                "key": key
            })
        return directors
    
    def _build_config(
        self,
        system_prompt: str,
        use_tools: bool,
        model: Optional[str] = None,
        deep_thinking: bool = False,
    ) -> types.GenerateContentConfig:
        """Build a GenerateContentConfig with persona, thinking, and (optionally) tools."""
        kwargs = {
            "system_instruction": system_prompt,
            "temperature": settings.gemini_temperature,
        }

        # Extended reasoning ("thinking") — only set when explicitly requested in Deep Analysis mode.
        if deep_thinking:
            try:
                kwargs["thinking_config"] = types.ThinkingConfig(
                    thinking_budget=2048
                )
            except Exception:
                pass

        # Agentic tools via automatic function calling (multi-step loop).
        if use_tools and settings.agent_tools_enabled:
            try:
                kwargs["tools"] = AGENT_TOOLS
                kwargs["automatic_function_calling"] = types.AutomaticFunctionCallingConfig(
                    maximum_remote_calls=settings.agent_max_tool_calls
                )
            except Exception:
                pass

        return types.GenerateContentConfig(**kwargs)

    def generate_response(
        self,
        user_input: str,
        history: List[Dict[str, str]] = [],
        director: str = "Programación de Servicio",
        rag_context: Optional[str] = None,
        use_tools: bool = True,
        model: Optional[str] = None,
        deep_thinking: bool = False,
    ) -> str:
        """
        Generate an AI response.

        When use_tools is True, the agent can autonomously search the knowledge
        base, browse live pages, and read YouTube transcripts in a multi-step
        loop (Gemini automatic function calling).
        """
        if not self.client:
            return "⚠️ **Error:** No Google Gemini API Key configured."

        # Get system prompt for selected director
        system_prompt = PERSONAS.get(director, PERSONAS["Programación de Servicio"])
        if deep_thinking:
            system_prompt += DEEP_ANALYSIS_DIRECTIVE

        # Inject church memory (who this church is) so advice is context-specific
        try:
            system_prompt += church_profile_service.build_context()
        except Exception as ctx_err:
            logger.debug(f"Church context unavailable: {ctx_err}")

        # Add RAG context if available (pre-fetched grounding for the first turn)
        if rag_context:
            system_prompt += f"""

## RELEVANT CONTEXT FROM KNOWLEDGE BASE:
The following is information retrieved from the church's knowledge base that may be relevant to the user's question:

{rag_context}

Use this context to provide more specific and accurate answers. If you need MORE
specific information, use the `search_knowledge_base` tool. If the context doesn't
apply, use your general knowledge.
"""

        # Build conversation history
        contents = []
        for msg in history[-10:]:
            role = "user" if msg["role"] == "user" else "model"
            contents.append(types.Content(
                role=role,
                parts=[types.Part.from_text(text=msg["content"])]
            ))

        contents.append(types.Content(
            role="user",
            parts=[types.Part.from_text(text=user_input)]
        ))

        # Generate response (agentic loop handled by the SDK when tools are enabled)
        target_model = model or self.model_name
        try:
            response = self.client.models.generate_content(
                model=target_model,
                contents=contents,
                config=self._build_config(system_prompt, use_tools=use_tools, model=model, deep_thinking=deep_thinking),
            )
            return response.text or "⚠️ No pude generar una respuesta. Intenta reformular tu pregunta."
        except Exception as e:
            logger.warning(f"Primary generate_content failed ({e}); retrying with base config...")
            try:
                response = self.client.models.generate_content(
                    model=target_model,
                    contents=contents,
                    config=types.GenerateContentConfig(
                        system_instruction=system_prompt,
                        temperature=settings.gemini_temperature,
                    ),
                )
                return response.text or "⚠️ No pude generar una respuesta. Intenta reformular tu pregunta."
            except Exception as e2:
                logger.warning(f"Secondary generate_content failed ({e2}); retrying with inline system prompt...")
                try:
                    inline_prompt = f"{system_prompt}\n\n---\n\nCONSULTA DEL USUARIO:\n{user_input}"
                    response = self.client.models.generate_content(
                        model=target_model,
                        contents=inline_prompt,
                    )
                    return response.text or "⚠️ No pude generar una respuesta. Intenta reformular tu pregunta."
                except Exception as e3:
                    logger.error(f"Error generating response: {e3}")
                    return self._format_friendly_error(e3)
    
    @staticmethod
    def _format_friendly_error(e: Exception) -> str:
        """Convert raw API/SDK exceptions into clean, user-friendly messages."""
        raw = str(e)
        if "402" in raw or "prepayment credits" in raw.lower() or "RESOURCE_EXHAUSTED" in raw:
            return (
                "⚠️ **Servicio de inteligencia temporalmente en mantenimiento de cuota.**\n\n"
                "El saldo de créditos de Google AI Studio requiere actualización en el panel de administración. "
                "Por favor intenta nuevamente en unos minutos."
            )
        if "429" in raw or "rate limit" in raw.lower():
            return "⚠️ **Alta demanda en este momento.** Por favor espera unos segundos e intenta de nuevo."
        return "⚠️ **No pudimos completar la consulta en este momento.** Por favor intenta de nuevo en unos instantes."

    def generate_response_stream(
        self,
        user_input: str,
        history: List[Dict[str, str]] = [],
        director: str = "Programación de Servicio",
        rag_context: Optional[str] = None,
        use_tools: bool = False,
        model: Optional[str] = None,
        deep_thinking: bool = False,
    ):
        """
        Stream an AI response token-by-token (generator yielding text chunks).
        Tools (knowledge base search, browse, YouTube) still work via automatic
        function calling — tool rounds resolve, then the final answer streams.
        """
        if not self.client:
            yield "⚠️ **Error:** No Google Gemini API Key configured."
            return

        system_prompt = PERSONAS.get(director, PERSONAS["Programación de Servicio"])
        if deep_thinking:
            system_prompt += DEEP_ANALYSIS_DIRECTIVE

        # Inject church memory (who this church is) so advice is context-specific
        try:
            system_prompt += church_profile_service.build_context()
        except Exception as ctx_err:
            logger.debug(f"Church context unavailable: {ctx_err}")

        if rag_context:
            system_prompt += f"""

## RELEVANT CONTEXT FROM KNOWLEDGE BASE:
The following is information retrieved from the church's knowledge base that may be relevant to the user's question:

{rag_context}

Use this context to provide more specific and accurate answers. If you need MORE
specific information, use the `search_knowledge_base` tool. If the context doesn't
apply, use your general knowledge.
"""

        contents = []
        for msg in history[-10:]:
            role = "user" if msg["role"] == "user" else "model"
            contents.append(types.Content(
                role=role,
                parts=[types.Part.from_text(text=msg["content"])]
            ))
        contents.append(types.Content(
            role="user",
            parts=[types.Part.from_text(text=user_input)]
        ))

        target_model = model or self.model_name
        try:
            stream = self.client.models.generate_content_stream(
                model=target_model,
                contents=contents,
                config=self._build_config(system_prompt, use_tools=use_tools, model=model, deep_thinking=deep_thinking),
            )
            for chunk in stream:
                text = getattr(chunk, "text", None)
                if text:
                    yield text
        except Exception as e:
            logger.warning(f"Primary stream failed ({e}); retrying with base config...")
            try:
                stream = self.client.models.generate_content_stream(
                    model=target_model,
                    contents=contents,
                    config=types.GenerateContentConfig(
                        system_instruction=system_prompt,
                        temperature=settings.gemini_temperature,
                    ),
                )
                for chunk in stream:
                    text = getattr(chunk, "text", None)
                    if text:
                        yield text
            except Exception as e2:
                logger.warning(f"Secondary stream failed ({e2}); retrying with inline system prompt...")
                try:
                    inline_prompt = f"{system_prompt}\n\n---\n\nCONSULTA DEL USUARIO:\n{user_input}"
                    response = self.client.models.generate_content(
                        model=target_model,
                        contents=inline_prompt,
                    )
                    if response.text:
                        yield response.text
                except Exception as e3:
                    logger.error(f"Error streaming response: {e3}")
                    yield f"\n\n{self._format_friendly_error(e3)}"

    def export_conversation_to_docx(self, history: List[Dict[str, str]], title: str = "Conversación") -> bytes:
        """
        Export conversation to Word document
        
        Args:
            history: Conversation history
            title: Document title
            
        Returns:
            Bytes of the .docx file
        """
        if not HAS_DOCX:
            return b"Error: python-docx library not installed on server."

        doc = Document()
        
        # Title Style
        title_para = doc.add_heading(title, 0)
        title_para.alignment = WD_ALIGN_CENTER
        
        doc.add_paragraph(f"Exportado desde Irresistible Agent")
        doc.add_paragraph("")
        
        for msg in history:
            role = "Usuario" if msg["role"] == "user" else "Asistente"
            
            # Role Header
            p = doc.add_paragraph()
            run = p.add_run(f"{role}:")
            run.bold = True
            run.font.color.rgb = RGBColor(0, 51, 102) if msg["role"] == "user" else RGBColor(0, 102, 51)
            
            # Parse Content Line by Line
            content = msg["content"]
            lines = content.split('\n')
            
            for line in lines:
                line = line.strip()
                if not line:
                    continue
                
                # HEADERS
                if line.startswith('#'):
                    level = min(line.count('#'), 3)
                    clean_text = line.lstrip('#').strip()
                    doc.add_heading(clean_text, level=level)
                
                # BULLET POINTS
                elif line.startswith(('* ', '- ', '• ')):
                    clean_text = re.sub(r'^[\*\-•]\s+', '', line)
                    p = doc.add_paragraph(style='List Bullet')
                    self._add_formatted_run(p, clean_text)
                
                # NUMBERED LISTS (Basic detection)
                elif re.match(r'^\d+\.', line):
                    clean_text = re.sub(r'^\d+\.\s+', '', line)
                    p = doc.add_paragraph(style='List Number')
                    self._add_formatted_run(p, clean_text)
                    
                # STANDARD PARAGRAPH
                else:
                    p = doc.add_paragraph()
                    self._add_formatted_run(p, line)
            
            doc.add_paragraph("") # Spacer between messages
        
        # Save to bytes
        buffer = BytesIO()
        doc.save(buffer)
        buffer.seek(0)
        return buffer.getvalue()

    def _add_formatted_run(self, paragraph, text):
        """Helper to parse bold/italic within a paragraph run"""
        # Split by bold markers (**text**)
        parts = re.split(r'(\*\*.*?\*\*)', text)
        for part in parts:
            if part.startswith('**') and part.endswith('**'):
                run = paragraph.add_run(part[2:-2])
                run.bold = True
            else:
                # Handle italics inside non-bold parts if needed, or just plain text
                # Simple update: just handle bold for now as it's the most common annoyance
                paragraph.add_run(part)

    def optimize_query(self, query: str) -> str:
        """
        Optimizes a search query by translating to English and expanding synonyms.
        """
        if not self.client:
            return query
            
        prompt = f"""
        You are a search expert. The user is searching for assets in a DAM (Digital Asset Management) system.
        The assets are mostly in English.
        Convert the following search term (which may be in Spanish) into an optimized search query string.
        
        RULES:
        1. Translate to English if in Spanish.
        2. Keep the original term.
        3. Add 1-2 key synonyms.
        4. Join with 'OR'.
        5. Return ONLY the query string, nothing else.
        
        Input: "{query}"
        """
        
        try:
            response = self.client.models.generate_content(
                model=self.model_name,
                contents=prompt
            )
            cleaned = response.text.strip().replace('"', '')
            logger.info(f"Optimized Query: '{query}' -> '{cleaned}'")
            return cleaned
        except Exception as e:
            logger.error(f"Error optimizing query: {e}")
            return query
