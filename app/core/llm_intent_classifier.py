"""
LLM-powered Intent Classifier for Multi-Agent LangGraph Router
=============================================================

This module uses Google Gemini to intelligently classify user intents
and determine the optimal execution flow for multi-agent workflows.
"""

import asyncio
import json
import re
from typing import List, Dict, Any, Optional
from enum import Enum

import google.generativeai as genai
from app.core.config import get_settings
from app.utils.logger import setup_logger

logger = setup_logger(__name__)
settings = get_settings()


class Intent(Enum):
    """Enumeration of possible user intents."""
    LEGAL_QUERY = "legal_query"
    LOCATION_SEARCH = "location_search" 
    MEETING_BOOKING = "meeting_booking"
    DATABASE_QUERY = "database_query"
    GENERAL_QUESTION = "general_question"
    MULTI_INTENT = "multi_intent"


class LLMIntentClassifier:
    """LLM-powered intent classifier using Google Gemini."""
    
    def __init__(self):
        self.model = None
        self.is_initialized = False
        
        # Intent classification prompt template
        self.intent_prompt = """
You are an expert intent classifier for a Multi-Agent Real Estate system. Analyze the user query and classify the intent(s).

Available Intents:
1. **legal_query**: Questions about documents, contracts, legal terms, uploaded files, document analysis, EBTL agreements, loan terms, financial clauses
2. **database_query**: Searching for properties, property codes (P-123), property details, real estate data, listing properties
3. **meeting_booking**: Scheduling meetings, appointments, booking calls, calendar events
4. **location_search**: Finding nearby places, addresses, directions, maps, locations
5. **general_question**: Simple questions, greetings, general conversation

Legal Query Patterns (All should be classified as legal_query):
- "what does the EBTL agreement say" → legal_query
- "explain the loan terms" → legal_query
- "analyze the mortgage document" → legal_query
- "what are the key clauses" → legal_query
- "define the borrower obligations" → legal_query
- "mentioned in the agreement" → legal_query
- "according to the document" → legal_query

IMPORTANT: Any query asking about document content, legal terms, or uploaded files should be classified as legal_query.

Query to classify: "{query}"

Respond with a JSON object containing:
{{
    "intents": ["intent1", "intent2", ...],
    "confidence": 0.95,
    "reasoning": "Brief explanation of why these intents were detected",
    "execution_strategy": {{
        "primary_intent": "main_intent",
        "sequence": ["node1", "node2"],
        "parallel": ["node3", "node4"],
        "dependencies": {{"node2": ["node1"]}}
    }}
}}

Be precise and only include intents that are clearly present in the query.
"""

    async def initialize(self):
        """Initialize the LLM model."""
        try:
            if not settings.GOOGLE_API_KEY:
                logger.warning("Google API key not found. Using fallback regex classification.")
                return False
            
            # Configure Gemini
            genai.configure(api_key=settings.GOOGLE_API_KEY)
            self.model = genai.GenerativeModel('gemini-1.5-flash')
            
            # Test the model
            test_response = await self._call_llm("Hello")
            if test_response:
                self.is_initialized = True
                logger.info("LLM Intent Classifier initialized successfully")
                return True
            else:
                logger.warning("LLM test failed. Falling back to regex classification.")
                return False
                
        except Exception as e:
            logger.error(f"Failed to initialize LLM Intent Classifier: {str(e)}")
            return False

    async def _call_llm(self, prompt: str) -> Optional[str]:
        """Call the LLM model asynchronously."""
        try:
            # Create generation config
            generation_config = {
                "temperature": 0.1,  # Low temperature for consistent classification
                "top_p": 0.8,
                "top_k": 40,
                "max_output_tokens": 1000,
            }
            
            # Generate response
            def generate():
                response = self.model.generate_content(
                    prompt,
                    generation_config=generation_config
                )
                return response.text
            
            # Run in thread to avoid blocking
            response_text = await asyncio.to_thread(generate)
            return response_text
            
        except Exception as e:
            logger.error(f"LLM call failed: {str(e)}")
            return None

    async def classify_intent(self, query: str, context: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """
        Classify user intent using LLM.
        
        Args:
            query: User query to classify
            context: Additional context (session history, uploaded docs, etc.)
            
        Returns:
            Dict containing intents, confidence, reasoning, and execution strategy
        """
        try:
            if not self.is_initialized:
                logger.warning("LLM not initialized, using fallback classification")
                return self._fallback_classification(query)
            
            # Prepare enhanced prompt with context
            enhanced_query = query
            if context:
                if context.get('has_uploaded_docs'):
                    enhanced_query += " [Context: User has uploaded documents]"
                if context.get('session_history'):
                    recent_queries = context['session_history'][-3:]  # Last 3 queries
                    enhanced_query += f" [Recent context: {', '.join(recent_queries)}]"
            
            # Format the prompt
            formatted_prompt = self.intent_prompt.format(query=enhanced_query)
            
            # Get LLM response
            response_text = await self._call_llm(formatted_prompt)
            
            if not response_text:
                logger.warning("Empty LLM response, using fallback")
                return self._fallback_classification(query)
            
            # Parse JSON response
            try:
                # Extract JSON from response (in case there's extra text)
                json_start = response_text.find('{')
                json_end = response_text.rfind('}') + 1
                if json_start != -1 and json_end != -1:
                    json_text = response_text[json_start:json_end]
                    result = json.loads(json_text)
                else:
                    raise ValueError("No valid JSON found in response")
                
                # Validate and normalize the response
                intents = result.get('intents', [])
                
                # Convert string intents to Intent enum
                validated_intents = []
                for intent_str in intents:
                    try:
                        intent_enum = Intent(intent_str)
                        validated_intents.append(intent_enum)
                    except ValueError:
                        logger.warning(f"Unknown intent: {intent_str}")
                
                # Add multi_intent if multiple intents detected
                if len(validated_intents) > 1 and Intent.MULTI_INTENT not in validated_intents:
                    validated_intents.append(Intent.MULTI_INTENT)
                
                return {
                    'intents': validated_intents,
                    'confidence': result.get('confidence', 0.8),
                    'reasoning': result.get('reasoning', 'LLM-based classification'),
                    'execution_strategy': result.get('execution_strategy', {}),
                    'method': 'llm'
                }
                
            except (json.JSONDecodeError, ValueError) as e:
                logger.warning(f"Failed to parse LLM response: {str(e)}, using fallback")
                return self._fallback_classification(query)
                
        except Exception as e:
            logger.error(f"Intent classification failed: {str(e)}")
            return self._fallback_classification(query)

    def _fallback_classification(self, query: str) -> Dict[str, Any]:
        """Fallback regex-based classification when LLM is unavailable."""
        # Enhanced regex patterns for fallback
        patterns = {
            Intent.LEGAL_QUERY: [
                r'\b(legal|contract|agreement|document|pdf|analyze|uploaded|terms)\b',
                r'\b(EBTL|treasury|bill|rate|interest|financial|banking)\b',
                r'\b(determined|applied|calculated|computed|how is|what is)\b',
                r'\b(loan|mortgage|agreement|policy|clause|provision)\b',
            ],
            Intent.DATABASE_QUERY: [
                r'\b(property|P-\d+|find|search|database|query|active|properties)\b',
                r'\b(list|show|display)\s+(all\s+)?(the\s+)?(properties|property)\b',
                r'\b(all\s+properties|properties\s+in\s+(the\s+)?database)\b',
                r'\b(list\s+all|show\s+all|display\s+all)\b',
                r'\b(list\s+all\s+the\s+properties|show\s+all\s+the\s+properties)\b',
                r'\b(properties\s+in\s+the\s+database|all\s+properties\s+in\s+database)\b',
            ],
            Intent.MEETING_BOOKING: [
                r'\b(book|schedule|meeting|appointment|calendar|tomorrow|today)\b',
            ],
            Intent.LOCATION_SEARCH: [
                r'\b(near|nearby|location|address|directions|maps|hospital|restaurant)\b',
            ]
        }
        
        query_lower = query.lower()
        detected_intents = []
        
        for intent, intent_patterns in patterns.items():
            for pattern in intent_patterns:
                if re.search(pattern, query_lower):
                    if intent not in detected_intents:
                        detected_intents.append(intent)
                    break
        
        if not detected_intents:
            detected_intents.append(Intent.GENERAL_QUESTION)
        
        if len(detected_intents) > 1:
            detected_intents.append(Intent.MULTI_INTENT)
        
        return {
            'intents': detected_intents,
            'confidence': 0.7,  # Lower confidence for regex
            'reasoning': 'Regex-based fallback classification',
            'execution_strategy': {},
            'method': 'regex_fallback'
        }

    async def get_execution_plan(self, intents: List[Intent], query: str) -> Dict[str, Any]:
        """
        Generate optimized execution plan based on detected intents.
        
        Args:
            intents: List of detected intents
            query: Original user query
            
        Returns:
            Execution plan with sequence, parallel groups, and dependencies
        """
        plan = {
            'sequence': [],
            'parallel_groups': [],
            'dependencies': {}
        }
        
        # Determine which nodes to invoke
        nodes_to_invoke = set()
        
        for intent in intents:
            if intent == Intent.LEGAL_QUERY:
                nodes_to_invoke.add('rag')
            elif intent == Intent.LOCATION_SEARCH:
                nodes_to_invoke.add('maps')
            elif intent == Intent.MEETING_BOOKING:
                nodes_to_invoke.add('meeting')
            elif intent == Intent.DATABASE_QUERY:
                nodes_to_invoke.add('sql')
        
        # Always include synthesizer if we have other nodes
        if nodes_to_invoke:
            nodes_to_invoke.add('synthesizer')
        
        # Enhanced execution planning for property-based location queries
        if Intent.MULTI_INTENT in intents:
            # Special handling for meeting booking in multi-intent scenarios
            if 'meeting' in nodes_to_invoke:
                # Meeting should be handled LAST (after context gathering) but before synthesizer
                context_nodes = nodes_to_invoke - {'meeting', 'synthesizer'}
                
                # Special case: Property + Location queries (e.g., "Find hospitals near property P-125")
                if 'sql' in context_nodes and 'maps' in context_nodes:
                    # SQL FIRST to get property details, THEN Maps to use that address
                    plan['sequence'] = ['sql', 'maps', 'meeting']  # Meeting after context
                    plan['dependencies']['maps'] = ['sql']
                    plan['dependencies']['meeting'] = ['sql', 'maps']  # Meeting gets full context
                    
                    # RAG can run in parallel with Maps if present
                    if 'rag' in context_nodes:
                        plan['parallel_groups'].append(['maps', 'rag'])
                        plan['sequence'] = ['sql', 'meeting']  # Maps/RAG in parallel
                        plan['dependencies']['meeting'] = ['sql', 'maps', 'rag']
                    
                    # Synthesizer only runs if meeting doesn't need interaction
                    plan['dependencies']['synthesizer'] = ['meeting']
                    plan['sequence'].append('synthesizer')
                    
                elif 'rag' in context_nodes and 'sql' in context_nodes:
                    # RAG first (document analysis), then SQL (property data), then Meeting
                    plan['sequence'] = ['rag', 'sql', 'meeting']
                    plan['dependencies']['sql'] = ['rag']
                    plan['dependencies']['meeting'] = ['rag', 'sql']  # Meeting gets full context
                    plan['dependencies']['synthesizer'] = ['meeting']
                    plan['sequence'].append('synthesizer')
                    
                elif 'rag' in context_nodes:
                    # RAG first, then meeting with context
                    plan['sequence'] = ['rag', 'meeting']
                    plan['dependencies']['meeting'] = ['rag']
                    plan['dependencies']['synthesizer'] = ['meeting']
                    plan['sequence'].append('synthesizer')
                    
                else:
                    # Context nodes in parallel, then meeting, then synthesizer
                    if context_nodes:
                        plan['parallel_groups'].append(list(context_nodes))
                        plan['sequence'] = ['meeting']
                        plan['dependencies']['meeting'] = list(context_nodes)
                    else:
                        plan['sequence'] = ['meeting']
                    plan['dependencies']['synthesizer'] = ['meeting']
                    plan['sequence'].append('synthesizer')
                    
            else:
                # No meeting booking - original multi-intent logic
                if 'sql' in nodes_to_invoke and 'maps' in nodes_to_invoke:
                    # SQL FIRST to get property details, THEN Maps to use that address
                    plan['sequence'] = ['sql', 'maps']
                    plan['dependencies']['maps'] = ['sql']
                    
                    # Other nodes can run in parallel after SQL
                    remaining_nodes = nodes_to_invoke - {'sql', 'maps', 'synthesizer'}
                    if remaining_nodes:
                        plan['parallel_groups'].append(['maps'] + list(remaining_nodes))
                        plan['sequence'] = ['sql']
                        plan['dependencies']['synthesizer'] = ['sql', 'maps'] + list(remaining_nodes)
                    else:
                        plan['dependencies']['synthesizer'] = ['sql', 'maps']
                    
                    plan['sequence'].append('synthesizer')
                    
                elif 'rag' in nodes_to_invoke and 'sql' in nodes_to_invoke:
                    # RAG first (document analysis), then SQL (property data)
                    plan['sequence'] = ['rag', 'sql']
                    plan['dependencies']['sql'] = ['rag']
                    
                    # Other nodes can run in parallel after SQL
                    remaining_nodes = nodes_to_invoke - {'rag', 'sql', 'synthesizer'}
                    if remaining_nodes:
                        plan['parallel_groups'].append(list(remaining_nodes))
                        plan['dependencies']['synthesizer'] = ['rag', 'sql'] + list(remaining_nodes)
                    else:
                        plan['dependencies']['synthesizer'] = ['rag', 'sql']
                    
                    plan['sequence'].append('synthesizer')
                    
                elif 'rag' in nodes_to_invoke:
                    # RAG first, then others in parallel
                    plan['sequence'] = ['rag']
                    remaining_nodes = nodes_to_invoke - {'rag', 'synthesizer'}
                    if remaining_nodes:
                        plan['parallel_groups'].append(list(remaining_nodes))
                        plan['dependencies']['synthesizer'] = ['rag'] + list(remaining_nodes)
                    else:
                        plan['dependencies']['synthesizer'] = ['rag']
                    plan['sequence'].append('synthesizer')
                else:
                    # All data gathering nodes in parallel, then synthesizer
                    data_nodes = list(nodes_to_invoke - {'synthesizer'})
                    if data_nodes:
                        plan['parallel_groups'].append(data_nodes)
                        plan['dependencies']['synthesizer'] = data_nodes
                    plan['sequence'].append('synthesizer')
        else:
            # Single intent - simple execution
            if 'meeting' in nodes_to_invoke:
                # Meeting booking - run other nodes first to gather context, then meeting
                context_nodes = list(nodes_to_invoke - {'meeting', 'synthesizer'})
                if context_nodes:
                    if 'sql' in context_nodes and 'maps' in context_nodes:
                        # SQL before Maps for property context
                        plan['sequence'] = ['sql', 'maps', 'meeting']
                        plan['dependencies']['maps'] = ['sql']
                        plan['dependencies']['meeting'] = ['sql', 'maps']
                    else:
                        # Other context nodes, then meeting
                        plan['sequence'] = context_nodes + ['meeting']
                        plan['dependencies']['meeting'] = context_nodes
                else:
                    # Just meeting
                    plan['sequence'] = ['meeting']
                
                # Synthesizer depends on meeting
                plan['dependencies']['synthesizer'] = ['meeting']
                plan['sequence'].append('synthesizer')
                
            elif 'sql' in nodes_to_invoke and 'maps' in nodes_to_invoke:
                # For single intent with both SQL and Maps, SQL should go first
                plan['sequence'] = ['sql', 'maps', 'synthesizer']
                plan['dependencies']['maps'] = ['sql']
                plan['dependencies']['synthesizer'] = ['sql', 'maps']
            elif len(nodes_to_invoke) > 2:  # Multiple nodes
                # Run data nodes in parallel, then synthesizer
                data_nodes = list(nodes_to_invoke - {'synthesizer'})
                plan['parallel_groups'].append(data_nodes)
                plan['dependencies']['synthesizer'] = data_nodes
                plan['sequence'].append('synthesizer')
            else:
                # Simple sequence
                data_nodes = list(nodes_to_invoke - {'synthesizer'})
                if data_nodes:
                    plan['sequence'] = data_nodes + ['synthesizer']
                    plan['dependencies']['synthesizer'] = data_nodes
        
        return plan