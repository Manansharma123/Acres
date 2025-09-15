"""Router node for intent classification and node orchestration."""

import asyncio
import json
import re
from typing import Dict, List, Any, Optional, Callable
from dataclasses import dataclass
from enum import Enum

from app.core.config import get_settings
from app.core.llm_intent_classifier import LLMIntentClassifier
from app.core.langgraph_router import LangGraphRouter
from app.nodes.rag_node import RAGNode
from app.nodes.maps_node import MapsNode 
from app.nodes.meeting_node import MeetingNode
from app.nodes.sql_node import SQLNode
from app.nodes.synthesizer_node import SynthesizerNode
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


@dataclass
class NodeResult:
    """Result from a node execution."""
    node_name: str
    success: bool
    data: Any = None
    error: Optional[str] = None
    metadata: Optional[Dict[str, Any]] = None
    
    def __post_init__(self):
        if self.metadata is None:
            self.metadata = {}


@dataclass  
class RouterResult:
    """Final result from router processing."""
    intents: List[Intent]
    node_results: List[NodeResult]
    final_response: str
    metadata: Dict[str, Any]
    processing_time: float


class Router:
    """Main router with both LangGraph and fallback implementations."""
    
    def __init__(self):
        self.is_initialized = False
        self.nodes = {}
        self.langgraph_router = None
        self.llm_classifier = None
        self.use_langgraph = True  # Try LangGraph first, fallback to regex
        
        # Fallback regex patterns (kept for backup)
        self.intent_patterns = {
            Intent.LEGAL_QUERY: [
                r"\b(legal|contract|agreement|document|pdf|clause|law|regulation|terms|conditions)\b",
                r"\b(lease|property|real estate|sale|purchase|loan|mortgage)\b",
                r"\b(mentioned in|referenced in|document|file|uploaded|analyze|summarize)\b",
                r"\b(what does|what are|explain|describe|review)\b.*\b(document|contract|agreement)\b",
                r"\b(uploaded|ingested|processed)\b.*\b(document|file|pdf)\b",
                r"\b(key terms|clauses|provisions|sections)\b"
            ],
            Intent.LOCATION_SEARCH: [
                r"\b(near|nearby|within|around|distance|location|address|directions)\b",
                r"\b(hospital|restaurant|store|pharmacy|bank|school|hotel|gas station)\b",
                r"\b(km|miles|meters|blocks|away|radius)\b",
                r"\b(find|search|locate|get directions|show me)\b.*\b(near|around|within)\b",
                r"\b(map|maps|navigation|route|gps)\b"
            ],
            Intent.MEETING_BOOKING: [
                r"\b(book|schedule|arrange|set up|plan|reserve)\b.*\b(meeting|appointment|call|session)\b",
                r"\b(tomorrow|today|next week|morning|afternoon|evening|monday|tuesday|wednesday|thursday|friday)\b",
                r"\b(seller|buyer|agent|client|contact|manager|owner)\b",
                r"\b(calendar|available|time|slot|appointment|meeting)\b",
                r"\b(book.*meeting|schedule.*appointment|arrange.*call)\b"
            ],
            Intent.DATABASE_QUERY: [
                r"\b(database|db|table|record|property|owner|transaction|data)\b",
                r"\b(check|find|search|query|select|get|show|list|display)\b.*\b(property|properties|owner|transaction)\b",
                r"\b(P-\d+|property.?\d+|id|code|reference)\b",
                r"\b(active|sold|available|pending|for sale|properties)\b",
                r"\b(find property|property details|check property|get property)\b"
            ]
        }
    
    async def initialize(self):
        """Initialize LangGraph router with fallback to legacy implementation."""
        try:
            logger.info("Initializing Router with LangGraph support...")
            
            # Try to initialize LangGraph router first
            try:
                self.langgraph_router = LangGraphRouter()
                await self.langgraph_router.initialize()
                self.use_langgraph = True
                logger.info("✅ LangGraph router initialized successfully")
            except Exception as e:
                logger.warning(f"LangGraph initialization failed: {str(e)}")
                logger.info("📦 Falling back to legacy router implementation")
                self.use_langgraph = False
            
            # Initialize legacy nodes as backup
            self.nodes = {
                'rag': RAGNode(),
                'maps': MapsNode(),
                'meeting': MeetingNode(), 
                'sql': SQLNode(),
                'synthesizer': SynthesizerNode()
            }
            
            # Initialize LLM classifier for enhanced intent detection
            if not self.use_langgraph:
                self.llm_classifier = LLMIntentClassifier()
                await self.llm_classifier.initialize()
            
            # Initialize legacy nodes
            init_tasks = []
            for name, node in self.nodes.items():
                if hasattr(node, 'initialize'):
                    init_tasks.append(node.initialize())
            
            if init_tasks:
                await asyncio.gather(*init_tasks, return_exceptions=True)
            
            self.is_initialized = True
            
            if self.use_langgraph:
                logger.info("🚀 Router initialization completed with LangGraph workflow")
            else:
                logger.info("📡 Router initialization completed with enhanced LLM classification")
            
        except Exception as e:
            logger.error(f"Failed to initialize router: {str(e)}", exc_info=True)
            raise
    
    def detect_intents(self, query: str) -> List[Intent]:
        """Detect user intents - enhanced with LLM when available."""
        if self.llm_classifier and self.llm_classifier.is_initialized:
            # Use LLM-based classification
            try:
                classification_result = asyncio.run(
                    self.llm_classifier.classify_intent(query)
                )
                return classification_result['intents']
            except Exception as e:
                logger.warning(f"LLM classification failed: {str(e)}, using regex fallback")
        
        # Fallback to regex-based detection
        query_lower = query.lower()
        detected_intents = []
        
        for intent, patterns in self.intent_patterns.items():
            for pattern in patterns:
                if re.search(pattern, query_lower):
                    if intent not in detected_intents:
                        detected_intents.append(intent)
                    break
        
        # If no specific intent detected, default to general question
        if not detected_intents:
            detected_intents.append(Intent.GENERAL_QUESTION)
        
        # If multiple intents detected, mark as multi-intent
        if len(detected_intents) > 1:
            detected_intents.append(Intent.MULTI_INTENT)
        
        return detected_intents
    
    def plan_execution(self, intents: List[Intent], query: str, meta: Dict[str, Any]) -> Dict[str, Any]:
        """Plan the execution sequence based on detected intents - Enhanced for better multi-intent support."""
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
        
        # Optimized execution planning based on user requirements:
        # "Multi step intent query if call for first RAG then SQL, if want to book the meeting"
        if Intent.MULTI_INTENT in intents:
            # Handle specific multi-intent patterns
            if 'rag' in nodes_to_invoke and 'sql' in nodes_to_invoke:
                # RAG first (might find property codes), then SQL can use RAG results
                plan['sequence'] = ['rag', 'sql']
                plan['dependencies']['sql'] = ['rag']
                
                # Other nodes (meeting, maps) can run in parallel after SQL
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
            # Single intent - simpler execution
            if 'rag' in nodes_to_invoke and 'sql' in nodes_to_invoke:
                # RAG first, then SQL (might need RAG results), then synthesizer
                plan['sequence'] = ['rag', 'sql', 'synthesizer']
                plan['dependencies']['sql'] = ['rag']
                plan['dependencies']['synthesizer'] = ['rag', 'sql']
            elif len(nodes_to_invoke) > 2:  # Multiple nodes
                # Run data nodes in parallel, then synthesizer
                data_nodes = list(nodes_to_invoke - {'synthesizer'})
                plan['parallel_groups'].append(data_nodes)
                plan['sequence'].append('synthesizer')
                plan['dependencies']['synthesizer'] = data_nodes
            else:
                # Simple sequence
                sequence = list(nodes_to_invoke - {'synthesizer'})
                sequence.append('synthesizer')
                plan['sequence'] = sequence
                if len(sequence) > 1:
                    plan['dependencies']['synthesizer'] = sequence[:-1]
        
        return plan
    
    async def execute_node(
        self, 
        node_name: str, 
        query: str, 
        meta: Dict[str, Any],
        context: Dict[str, Any],
        stream_callback: Optional[Callable] = None
    ) -> NodeResult:
        """Execute a single node."""
        try:
            logger.info(f"Executing node: {node_name}")
            
            if node_name not in self.nodes:
                return NodeResult(
                    node_name=node_name,
                    success=False,
                    error=f"Node {node_name} not found"
                )
            
            node = self.nodes[node_name]
            
            # Prepare node input
            node_input = {
                'query': query,
                'meta': meta,
                'context': context
            }
            
            # Add stream callback for synthesizer
            if node_name == 'synthesizer' and stream_callback:
                node_input['stream_callback'] = stream_callback
            
            # Execute node
            if hasattr(node, 'process_async'):
                result = await node.process_async(node_input)
            else:
                result = await asyncio.to_thread(node.process, node_input)
            
            return NodeResult(
                node_name=node_name,
                success=True,
                data=result,
                metadata={'execution_time': 0}  # TODO: Add timing
            )
            
        except Exception as e:
            logger.error(f"Error executing node {node_name}: {str(e)}", exc_info=True)
            return NodeResult(
                node_name=node_name,
                success=False,
                error=str(e)
            )
    
    async def handle_query(
        self,
        query: str,
        meta: Dict[str, Any],
        session_id: str,
        stream_callback: Optional[Callable] = None
    ) -> Dict[str, Any]:
        """Main entry point - uses LangGraph workflow when available."""
        print(f"🔍 Router - handle_query called with: '{query}'")
        print(f"🔍 Router - Meta: {meta}")
        print(f"🔍 Router - Session ID: {session_id}")
        print(f"🔍 Router - LangGraph enabled: {self.use_langgraph}")
        
        start_time = asyncio.get_event_loop().time()
        
        try:
            # Use LangGraph workflow if available
            if self.use_langgraph and self.langgraph_router:
                print(f"🔍 Router - Using LangGraph workflow")
                logger.info(f"🤖 Processing query with LangGraph workflow: {query[:100]}...")
                
                result = await self.langgraph_router.handle_query(
                    query=query,
                    meta=meta,
                    session_id=session_id,
                    stream_callback=stream_callback
                )
                
                print(f"🔍 Router - LangGraph result: {{'intents': {result.get('intents', [])}, 'node_count': {len(result.get('node_results', []))}}}")
                
                # Add processing time to metadata
                processing_time = asyncio.get_event_loop().time() - start_time
                result['metadata']['processing_time'] = processing_time
                result['metadata']['router_type'] = 'langgraph'
                
                logger.info(f"✅ LangGraph workflow completed in {processing_time:.2f}s")
                return result
            
            else:
                # Fallback to enhanced legacy implementation
                print(f"🔍 Router - Using legacy implementation")
                logger.info(f"📡 Processing query with enhanced legacy router: {query[:100]}...")
                result = await self._handle_query_legacy(query, meta, session_id, stream_callback)
                print(f"🔍 Router - Legacy result: {{'intents': {result.get('intents', [])}, 'node_count': {len(result.get('node_results', []))}}}")
                return result
                
        except Exception as e:
            print(f"❌ Router - Exception in handle_query: {str(e)}")
            logger.error(f"Router.handle_query failed: {str(e)}", exc_info=True)
            processing_time = asyncio.get_event_loop().time() - start_time
            
            return {
                'intents': [],
                'node_results': [],
                'final_response': f"An error occurred while processing your request: {str(e)}",
                'metadata': {
                    'processing_time': processing_time,
                    'error': str(e),
                    'session_id': session_id,
                    'router_type': 'error'
                }
            }
    
    async def _handle_query_legacy(
        self,
        query: str,
        meta: Dict[str, Any],
        session_id: str,
        stream_callback: Optional[Callable] = None
    ) -> Dict[str, Any]:
        """Legacy query handling with enhanced LLM intent detection."""
        start_time = asyncio.get_event_loop().time()
        
        try:
            # Detect intents
            intents = self.detect_intents(query)
            logger.info(f"Detected intents for query: {[i.value for i in intents]}")
            
            # Send intent detection update
            if stream_callback:
                await stream_callback({
                    'type': 'intent_detection',
                    'intents': [i.value for i in intents]
                })
            
            # Plan execution
            execution_plan = self.plan_execution(intents, query, meta)
            logger.info(f"Execution plan: {execution_plan}")
            
            if stream_callback:
                await stream_callback({
                    'type': 'execution_plan',
                    'plan': execution_plan
                })
            
            # Execute nodes
            node_results = []
            context = {'session_id': session_id, 'query': query, 'meta': meta}
            
            # Execute parallel groups
            for parallel_group in execution_plan.get('parallel_groups', []):
                tasks = []
                for node_name in parallel_group:
                    task = self.execute_node(node_name, query, meta, context, stream_callback)
                    tasks.append(task)
                
                if tasks:
                    parallel_results = await asyncio.gather(*tasks)
                    node_results.extend(parallel_results)
                    
                    # Update context with results
                    for result in parallel_results:
                        if result.success:
                            context[f'{result.node_name}_result'] = result.data
            
            # Execute sequential nodes
            for node_name in execution_plan.get('sequence', []):
                # Check dependencies
                dependencies = execution_plan.get('dependencies', {}).get(node_name, [])
                missing_deps = [dep for dep in dependencies if f'{dep}_result' not in context]
                
                if missing_deps:
                    logger.warning(f"Missing dependencies for {node_name}: {missing_deps}")
                
                result = await self.execute_node(node_name, query, meta, context, stream_callback)
                node_results.append(result)
                
                if result.success:
                    context[f'{result.node_name}_result'] = result.data
            
            # Extract final response
            final_response = "I encountered an issue processing your request."
            synthesizer_result = next((r for r in node_results if r.node_name == 'synthesizer'), None)
            
            if synthesizer_result and synthesizer_result.success:
                final_response = synthesizer_result.data.get('response', final_response)
            elif len(node_results) == 1 and node_results[0].success:
                # Single node result
                final_response = str(node_results[0].data)
            
            processing_time = asyncio.get_event_loop().time() - start_time
            
            return {
                'intents': [i.value for i in intents],
                'node_results': [
                    {
                        'node_name': r.node_name,
                        'success': r.success,
                        'data': r.data,
                        'error': r.error,
                        'metadata': r.metadata
                    } for r in node_results
                ],
                'final_response': final_response,
                'metadata': {
                    'processing_time': processing_time,
                    'execution_plan': execution_plan,
                    'session_id': session_id,
                    'router_type': 'enhanced_legacy'
                }
            }
            
        except Exception as e:
            logger.error(f"Error in router.handle_query: {str(e)}", exc_info=True)
            processing_time = asyncio.get_event_loop().time() - start_time
            
            return {
                'intents': [],
                'node_results': [],
                'final_response': f"An error occurred while processing your request: {str(e)}",
                'metadata': {
                    'processing_time': processing_time,
                    'error': str(e),
                    'session_id': session_id,
                    'router_type': 'enhanced_legacy_error'
                }
            }