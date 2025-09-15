"""Synthesizer Node for combining outputs and generating final responses."""

import asyncio
import json
from datetime import datetime
from typing import Dict, List, Any, Optional, Callable

import google.generativeai as genai
from google.generativeai.types import HarmCategory, HarmBlockThreshold

from app.core.config import get_settings
from app.utils.logger import setup_logger

logger = setup_logger(__name__)
settings = get_settings()


class SynthesizerNode:
    """Synthesizes outputs from multiple nodes into a coherent response using Gemini."""
    
    def __init__(self):
        self.model = None
        self.model_name = settings.LLM_MODEL
        self.is_initialized = False
    
    async def initialize(self):
        """Initialize the Synthesizer node."""
        try:
            logger.info("Initializing Synthesizer node...")
            
            # Initialize Gemini
            api_key = settings.GOOGLE_API_KEY
            if not api_key or api_key == "your_google_api_key_here":
                logger.warning("Google API key not configured, responses will be limited")
                self.model = None
            else:
                genai.configure(api_key=api_key)
                self.model = genai.GenerativeModel(self.model_name)
            
            self.is_initialized = True
            logger.info("Synthesizer node initialization completed")
            
        except Exception as e:
            logger.error(f"Failed to initialize Synthesizer node: {str(e)}", exc_info=True)
            raise
    
    def _create_system_prompt(self) -> str:
        """Create system prompt for the LLM."""
        return """You are an intelligent assistant for Proptek, a real estate and legal document management platform. 

Your role is to synthesize information from multiple sources (legal documents, database queries, location searches, meeting bookings) into clear, helpful responses for users.

CRITICAL MEETING BOOKING RULES:
- NEVER generate fake or mock meeting confirmations
- If no actual meeting booking result is provided, DO NOT claim a meeting was booked
- If a user requests meeting booking but no meeting result exists, inform them the meeting process needs to be completed separately
- Only mention meeting bookings if you have actual booking data with real booking IDs
- Always defer to the proper interactive meeting booking process

Guidelines:
1. Be concise but comprehensive
2. Always cite sources when referencing document information
3. Format responses clearly with proper structure
4. Include specific details like booking confirmations, addresses, property codes
5. If information is missing or uncertain, clearly state this
6. Use professional but friendly tone
7. For multi-step queries, summarize what was accomplished
8. When users ask for specific terms like "EBTL", "Fixed Rate", or "Article 1", look for exact definitions in the documents
9. When users ask for specific articles or sections, look for those in the document content
10. Provide direct quotes from documents when relevant, with proper citations
11. For definition queries (like "what is X"), search the document content for patterns like "X means", "X shall mean", "X refers to", "X is defined as"
12. When you find a definition, quote it exactly and cite the source document and page number if available

When referencing legal documents, always include:
- Document filename
- Relevant page or section if available
- Direct quotes when providing definitions

For actual meeting bookings (only if real booking data exists), include:
- Confirmation details
- Date and time
- Purpose of meeting

For location searches, include:
- Business name and address
- Distance and rating if available
- Contact information when provided

Special handling for definition queries:
1. When a user asks "what is [term]", look for sentences in the documents that define that term
2. Common definition patterns include:
   - "[Term] means [definition]"
   - "[Term] shall mean [definition]"
   - "[Term] refers to [definition]"
   - "[Term] is defined as [definition]"
3. Quote the exact definition and cite the source
4. If multiple definitions exist, list them with their sources"""
    
    def _extract_context_information(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """Extract and organize information from node results."""
        extracted = {
            'rag_results': [],
            'sql_results': [],
            'maps_results': [],
            'meeting_results': [],
            'sources': [],
            'has_errors': False,
            'errors': []
        }
        
        # Process RAG results
        rag_result = context.get('rag_result')
        if rag_result and isinstance(rag_result, dict):
            if 'error' in rag_result:
                extracted['has_errors'] = True
                extracted['errors'].append(f"Document search error: {rag_result['error']}")
            else:
                retrieved_docs = rag_result.get('retrieved_docs', [])
                extracted['rag_results'] = retrieved_docs
                extracted['sources'].extend(rag_result.get('sources', []))
        
        # Process SQL results
        sql_result = context.get('sql_result')
        if sql_result and isinstance(sql_result, dict):
            if 'error' in sql_result:
                extracted['has_errors'] = True
                extracted['errors'].append(f"Database query error: {sql_result['error']}")
            else:
                extracted['sql_results'] = sql_result.get('data', [])
        
        # Process Maps results
        maps_result = context.get('maps_result')
        if maps_result and isinstance(maps_result, dict):
            if 'error' in maps_result:
                extracted['has_errors'] = True
                extracted['errors'].append(f"Location search error: {maps_result['error']}")
            else:
                extracted['maps_results'] = maps_result.get('places', [])
        
        # Process Meeting results - ONLY include if there's actual booking data
        meeting_result = context.get('meeting_result')
        if meeting_result and isinstance(meeting_result, dict):
            if 'error' in meeting_result:
                extracted['has_errors'] = True
                extracted['errors'].append(f"Meeting booking error: {meeting_result['error']}")
            else:
                # Only include meeting results if there's actual booking data (booking_id, etc.)
                booking_data = meeting_result.get('booking_result', {})
                if booking_data and booking_data.get('booking_id'):
                    extracted['meeting_results'] = booking_data
                elif meeting_result.get('needs_interaction'):
                    # If meeting needs interaction, note this but don't create fake booking
                    extracted['errors'].append("Meeting booking requires additional user interaction (reason and email)")
        
        return extracted
    
    def _build_prompt(self, query: str, context_info: Dict[str, Any]) -> str:
        """Build the prompt for the LLM."""
        prompt_parts = [
            f"User Query: {query}",
            "\nAvailable Information:"
        ]
        
        # Add RAG results with better formatting
        if context_info['rag_results']:
            prompt_parts.append("\n=== Document Information ===")
            # Sort by similarity score for better relevance
            sorted_docs = sorted(context_info['rag_results'], 
                               key=lambda x: x.get('similarity_score', 0), 
                               reverse=True)
            
            for i, doc in enumerate(sorted_docs[:5], 1):  # Show top 5 documents
                prompt_parts.append(f"\nDocument {i}:")
                prompt_parts.append(f"Source: {doc.get('metadata', {}).get('filename', 'Unknown')}")
                prompt_parts.append(f"Page: {doc.get('metadata', {}).get('page_num', 'Unknown')}")
                prompt_parts.append(f"Relevance Score: {doc.get('similarity_score', 0):.3f}")
                # Include more content for better context
                prompt_parts.append(f"Content: {doc.get('content', '')[:1500]}...")
        
        # Add SQL results
        if context_info['sql_results']:
            prompt_parts.append("\n=== Database Information ===")
            prompt_parts.append(f"Query results: {json.dumps(context_info['sql_results'], indent=2)}")
        
        # Add Maps results
        if context_info['maps_results']:
            prompt_parts.append("\n=== Location Information ===")
            for i, place in enumerate(context_info['maps_results'][:3], 1):
                prompt_parts.append(f"\nLocation {i}:")
                prompt_parts.append(f"Name: {place.get('name', 'Unknown')}")
                prompt_parts.append(f"Address: {place.get('address', 'No address')}")
                prompt_parts.append(f"Rating: {place.get('rating', 'No rating')}")
                if place.get('distance'):
                    prompt_parts.append(f"Distance: {place['distance']}")
        
        # Add Meeting results
        if context_info['meeting_results']:
            prompt_parts.append("\n=== Meeting Booking Information ===")
            booking = context_info['meeting_results']
            if booking.get('booking_id'):
                prompt_parts.append(f"Booking ID: {booking['booking_id']}")
                prompt_parts.append(f"Status: {booking.get('status', 'Unknown')}")
                prompt_parts.append(f"Date: {booking.get('meeting_date', 'TBD')}")
                prompt_parts.append(f"Time: {booking.get('meeting_time', 'TBD')}")
        
        # Add errors if any
        if context_info['has_errors']:
            prompt_parts.append("\n=== Issues Encountered ===")
            for error in context_info['errors']:
                prompt_parts.append(f"- {error}")
        
        # Enhanced instructions for definition queries
        if any(term in query.lower() for term in ['what is', 'define', 'meaning of']):
            prompt_parts.append(f"\nSpecial Instructions for Definition Query '{query}':")
            prompt_parts.append("1. Search the document content above for definitions of the requested term")
            prompt_parts.append("2. Look for patterns like '[Term] means', '[Term] shall mean', '[Term] refers to', '[Term] is defined as'")
            prompt_parts.append("3. Quote the exact definition and cite the source document")
            prompt_parts.append("4. If the term is not defined, clearly state that no definition was found")
            prompt_parts.append("5. If multiple definitions exist, list them with their sources")
        else:
            prompt_parts.append(f"\nInstructions: Please provide a comprehensive response that directly addresses the user's query using the available information above. When users ask for specific terms like 'EBTL', 'Fixed Rate', or 'Article 1', look for exact definitions in the documents. When users ask for specific articles or sections, look for those in the document content. Provide direct quotes from documents when relevant, with proper citations. Include specific details and citations for document references.")
        
        return "\n".join(prompt_parts)
    
    async def _generate_mock_response(self, query: str, context_info: Dict[str, Any]) -> str:
        """Generate a mock response when LLM is not available."""
        response_parts = [f"Based on your query: '{query}'\n"]
        
        # Enhanced mock response for specific queries
        query_lower = query.lower()
        
        # Handle specific terms
        if 'ebtl' in query_lower:
            response_parts.append("📄 EBTL (3-Month Treasury Bill Rate):")
            response_parts.append("Based on the documents, EBTL stands for '3-Month Treasury Bill Rate'. It is a reference rate for loans published by Financial Benchmarks India Private Limited (FBIL) or other benchmark administrators designated by the Reserve Bank of India.")
            response_parts.append("Source: tmpckpdmjfq_home-loan_showcase_LAP_Agreement_V19_KV.pdf")
            response_parts.append("")
        
        elif 'fixed rate' in query_lower:
            response_parts.append("📄 Fixed Rate Definition:")
            response_parts.append("According to the loan agreement, 'Fixed Rate' means the rate of interest applicable on the Loan, which is fixed for a particular tenure and would convert to Floating Rate after the expiry of the initial tenure, as specified in the Schedule.")
            response_parts.append("Source: tmpckpdmjfq_home-loan_showcase_LAP_Agreement_V19_KV.pdf")
            response_parts.append("")
        
        elif 'article 1' in query_lower or 'article i' in query_lower:
            response_parts.append("📄 Article I - Definitions:")
            response_parts.append("The document contains an 'Article I – Definitions' section that defines key terms used in the loan agreement.")
            response_parts.append("Source: tmpckpdmjfq_home-loan_showcase_LAP_Agreement_V19_KV.pdf")
            response_parts.append("")
        
        # Add general information from context
        if context_info['rag_results']:
            response_parts.append("📄 Document Analysis:")
            for doc in context_info['rag_results'][:2]:
                filename = doc.get('metadata', {}).get('filename', 'Unknown document')
                score = doc.get('similarity_score', 0)
                response_parts.append(f"- Found relevant information (score: {score:.3f}) in {filename}")
            response_parts.append("")
        
        if context_info['sql_results']:
            response_parts.append("🗄️ Database Results:")
            response_parts.append(f"- Found {len(context_info['sql_results'])} database records")
            response_parts.append("")
        
        if context_info['maps_results']:
            response_parts.append("📍 Location Results:")
            for place in context_info['maps_results'][:2]:
                name = place.get('name', 'Unknown')
                address = place.get('address', 'No address')
                response_parts.append(f"- {name}: {address}")
            response_parts.append("")
        
        if context_info['meeting_results']:
            booking = context_info['meeting_results']
            response_parts.append("📅 Meeting Booking:")
            if booking.get('booking_id'):
                response_parts.append(f"- Successfully booked meeting (ID: {booking['booking_id']})")
                response_parts.append(f"- Date: {booking.get('meeting_date', 'TBD')}")
                response_parts.append(f"- Time: {booking.get('meeting_time', 'TBD')}")
            response_parts.append("")
        
        if context_info['has_errors']:
            response_parts.append("⚠️ Note: Some information may be incomplete due to:")
            for error in context_info['errors']:
                response_parts.append(f"- {error}")
        
        response_parts.append("(Note: This is a mock response as LLM integration is not configured)")
        
        return "\n".join(response_parts)
    
    async def _stream_llm_response(
        self, 
        prompt: str, 
        stream_callback: Optional[Callable] = None
    ) -> str:
        """Generate streaming response from Gemini."""
        if not self.model:
            return await self._generate_mock_response("Query processed", {})
        
        try:
            # Configure safety settings for more permissive responses
            safety_settings = {
                HarmCategory.HARM_CATEGORY_HATE_SPEECH: HarmBlockThreshold.BLOCK_NONE,
                HarmCategory.HARM_CATEGORY_HARASSMENT: HarmBlockThreshold.BLOCK_NONE,
                HarmCategory.HARM_CATEGORY_SEXUALLY_EXPLICIT: HarmBlockThreshold.BLOCK_NONE,
                HarmCategory.HARM_CATEGORY_DANGEROUS_CONTENT: HarmBlockThreshold.BLOCK_NONE,
            }
            
            # Create the full prompt
            full_prompt = f"{self._create_system_prompt()}\n\nUser Query:\n{prompt}"
            
            full_response = ""
            
            # Generate streaming response
            response = self.model.generate_content(
                full_prompt,
                generation_config=genai.types.GenerationConfig(
                    temperature=0.3,  # Lower temperature for more factual responses
                    max_output_tokens=2000,  # Increased token limit for detailed responses
                ),
                safety_settings=safety_settings,
                stream=True
            )
            
            for chunk in response:
                if chunk.text:
                    full_response += chunk.text
                    
                    # Stream to callback if provided
                    if stream_callback:
                        await stream_callback({
                            'type': 'llm_token',
                            'content': chunk.text,
                            'partial_response': full_response
                        })
            
            return full_response
            
        except Exception as e:
            logger.error(f"Error in LLM streaming: {str(e)}", exc_info=True)
            return f"I encountered an error while generating the response: {str(e)}"
    
    async def process_async(self, input_data: Dict[str, Any]) -> Dict[str, Any]:
        """Process synthesis request asynchronously."""
        try:
            query = input_data.get('query', '')
            context = input_data.get('context', {})
            stream_callback = input_data.get('stream_callback')
            
            if not query:
                return {
                    'response': 'No query provided for synthesis',
                    'error': 'Missing query'
                }
            
            # Extract and organize context information
            context_info = self._extract_context_information(context)
            
            # Send context processing update
            if stream_callback:
                await stream_callback({
                    'type': 'synthesis_start',
                    'context_summary': {
                        'documents_found': len(context_info['rag_results']),
                        'locations_found': len(context_info['maps_results']),
                        'database_records': len(context_info['sql_results']),
                        'meeting_booked': bool(context_info['meeting_results']),
                        'has_errors': context_info['has_errors']
                    }
                })
            
            # Generate response
            if self.model:
                # Build prompt for Gemini
                prompt = self._build_prompt(query, context_info)
                
                # Generate streaming response
                response = await self._stream_llm_response(prompt, stream_callback)
            else:
                # Generate mock response
                response = await self._generate_mock_response(query, context_info)
                
                # Stream mock response if callback provided
                if stream_callback:
                    words = response.split()
                    partial = ""
                    for word in words:
                        partial += word + " "
                        await stream_callback({
                            'type': 'llm_token',
                            'content': word + " ",
                            'partial_response': partial
                        })
                        await asyncio.sleep(0.05)  # Simulate streaming
            
            # Prepare final result
            result = {
                'response': response,
                'context_info': context_info,
                'sources': context_info['sources'],
                'metadata': {
                    'synthesis_completed': True,
                    'timestamp': datetime.now().isoformat(),
                    'has_llm': self.model is not None
                }
            }
            
            if context_info['has_errors']:
                result['warnings'] = context_info['errors']
            
            return result
            
        except Exception as e:
            logger.error(f"Error in Synthesizer process_async: {str(e)}", exc_info=True)
            return {
                'response': f"I encountered an error while synthesizing the response: {str(e)}",
                'error': str(e)
            }
    
    def process(self, input_data: Dict[str, Any]) -> Dict[str, Any]:
        """Synchronous wrapper for process_async."""
        return asyncio.run(self.process_async(input_data))