"""
LangGraph Multi-Agent Workflow Router
====================================

This module implements a LangGraph-based workflow for multi-agent coordination
with intelligent state management and conditional routing.
"""

import asyncio
from typing import Dict, List, Any, Optional, TypedDict, Annotated
from dataclasses import dataclass, field
import json

from langgraph.graph import StateGraph, END
from app.core.llm_intent_classifier import LLMIntentClassifier, Intent
from app.core.config import get_settings
from app.utils.logger import setup_logger

logger = setup_logger(__name__)
settings = get_settings()


class AgentState(TypedDict):
    """State shared across all agents in the workflow."""
    query: str
    session_id: str
    meta: Dict[str, Any]
    context: Dict[str, Any]
    
    # Intent classification results
    intents: List[str]
    confidence: float
    reasoning: str
    
    # Node execution results
    rag_result: Optional[Dict[str, Any]]
    sql_result: Optional[Dict[str, Any]]
    meeting_result: Optional[Dict[str, Any]]
    maps_result: Optional[Dict[str, Any]]
    
    # Final outputs
    node_results: List[Dict[str, Any]]
    final_response: str
    execution_path: List[str]
    
    # Workflow control
    next_nodes: List[str]
    completed_nodes: List[str]
    errors: List[str]


@dataclass
class LangGraphRouter:
    """LangGraph-based multi-agent router with intelligent workflow management."""
    
    def __init__(self):
        self.graph = None
        self.nodes = {}
        self.intent_classifier = LLMIntentClassifier()
        self.is_initialized = False
    
    async def initialize(self):
        """Initialize the LangGraph workflow and all nodes."""
        try:
            logger.info("Initializing LangGraph Router...")
            
            # Initialize intent classifier
            await self.intent_classifier.initialize()
            
            # Initialize nodes
            from app.nodes.rag_node import RAGNode
            from app.nodes.maps_node import MapsNode 
            from app.nodes.meeting_node import MeetingNode
            from app.nodes.sql_node import SQLNode
            from app.nodes.synthesizer_node import SynthesizerNode
            
            self.nodes = {
                'rag': RAGNode(),
                'maps': MapsNode(),
                'meeting': MeetingNode(), 
                'sql': SQLNode(),
                'synthesizer': SynthesizerNode()
            }
            
            # Initialize each node
            init_tasks = []
            for name, node in self.nodes.items():
                if hasattr(node, 'initialize'):
                    init_tasks.append(node.initialize())
            
            if init_tasks:
                await asyncio.gather(*init_tasks, return_exceptions=True)
            
            # Build the LangGraph workflow
            self._build_workflow()
            
            self.is_initialized = True
            logger.info("LangGraph Router initialization completed")
            
        except Exception as e:
            logger.error(f"Failed to initialize LangGraph Router: {str(e)}", exc_info=True)
            raise

    def _build_workflow(self):
        """Build the LangGraph workflow with conditional routing."""
        
        # Create the state graph
        workflow = StateGraph(AgentState)
        
        # Add nodes to the graph
        workflow.add_node("intent_classifier", self._classify_intent)
        workflow.add_node("execution_planner", self._plan_execution)
        workflow.add_node("rag_agent", self._execute_rag)
        workflow.add_node("sql_agent", self._execute_sql)
        workflow.add_node("meeting_agent", self._execute_meeting)
        workflow.add_node("maps_agent", self._execute_maps)
        workflow.add_node("synthesizer_agent", self._execute_synthesizer)
        workflow.add_node("workflow_controller", self._control_workflow)
        
        # Define the workflow edges
        workflow.set_entry_point("intent_classifier")
        
        # Intent classifier always goes to execution planner
        workflow.add_edge("intent_classifier", "execution_planner")
        
        # Execution planner decides the next steps
        workflow.add_conditional_edges(
            "execution_planner",
            self._route_execution,
            {
                "rag": "rag_agent",
                "sql": "sql_agent", 
                "meeting": "meeting_agent",
                "maps": "maps_agent",
                "synthesizer": "synthesizer_agent",
                "end": END
            }
        )
        
        # All agent nodes go to workflow controller
        workflow.add_edge("rag_agent", "workflow_controller")
        workflow.add_edge("sql_agent", "workflow_controller")
        workflow.add_edge("meeting_agent", "workflow_controller")
        workflow.add_edge("maps_agent", "workflow_controller")
        
        # Workflow controller decides next steps or ends
        workflow.add_conditional_edges(
            "workflow_controller",
            self._control_next_step,
            {
                "rag": "rag_agent",
                "sql": "sql_agent",
                "meeting": "meeting_agent", 
                "maps": "maps_agent",
                "synthesizer": "synthesizer_agent",
                "end": END
            }
        )
        
        # Synthesizer always ends the workflow
        workflow.add_edge("synthesizer_agent", END)
        
        # Compile the graph
        self.graph = workflow.compile()

    async def _classify_intent(self, state: AgentState) -> AgentState:
        """LLM-powered intent classification node."""
        try:
            logger.info(f"Classifying intent for query: {state['query'][:100]}...")
            
            # Prepare context for better classification
            context = {
                'session_id': state['session_id'],
                'has_uploaded_docs': bool(state.get('context', {}).get('uploaded_docs')),
                'session_history': state.get('context', {}).get('session_history', [])
            }
            
            # Classify intent using LLM
            classification_result = await self.intent_classifier.classify_intent(
                query=state['query'],
                context=context
            )
            
            # Update state with classification results
            state['intents'] = [intent.value for intent in classification_result['intents']]
            state['confidence'] = classification_result['confidence']
            state['reasoning'] = classification_result['reasoning']
            state['execution_path'] = ['intent_classifier']
            
            logger.info(f"Detected intents: {state['intents']} (confidence: {state['confidence']:.2f})")
            
            return state
            
        except Exception as e:
            logger.error(f"Intent classification failed: {str(e)}")
            state['errors'].append(f"Intent classification error: {str(e)}")
            return state

    async def _plan_execution(self, state: AgentState) -> AgentState:
        """Execution planning node."""
        try:
            logger.info("Planning execution based on detected intents...")
            
            # CRITICAL: Check if there's an active meeting session first
            session_id = state.get('session_id', 'default')
            meeting_node = self.nodes.get('meeting')
            
            if meeting_node and hasattr(meeting_node, 'pending_meetings'):
                # First check exact session match
                if session_id in meeting_node.pending_meetings:
                    logger.info(f"Active meeting session found for {session_id} - prioritizing meeting node")
                    state['next_nodes'] = ['meeting']
                    state['completed_nodes'] = []
                    state['execution_path'].append('execution_planner')
                    logger.info("Execution plan: Continuing active meeting session")
                    return state
                
                # Fallback: Check for any recent incomplete meeting sessions (in case session ID changed)
                # This handles cases where frontend doesn't maintain session properly
                from datetime import datetime, timedelta
                recent_cutoff = datetime.now() - timedelta(minutes=10)  # 10 minute window
                
                for pending_session_id, meeting_data in meeting_node.pending_meetings.items():
                    created_time = datetime.fromisoformat(meeting_data.get('created_at', '2000-01-01T00:00:00'))
                    if created_time > recent_cutoff:
                        logger.warning(f"Found recent incomplete meeting session {pending_session_id}, using current session {session_id}")
                        # Transfer the pending meeting to current session
                        meeting_node.pending_meetings[session_id] = meeting_data
                        # Remove the old session
                        del meeting_node.pending_meetings[pending_session_id]
                        logger.info(f"Transferred meeting session from {pending_session_id} to {session_id}")
                        state['next_nodes'] = ['meeting']
                        state['completed_nodes'] = []
                        state['execution_path'].append('execution_planner') 
                        logger.info("Execution plan: Continuing transferred meeting session")
                        return state
            
            # Convert string intents back to enum for planning
            intent_enums = []
            for intent_str in state['intents']:
                try:
                    intent_enums.append(Intent(intent_str))
                except ValueError:
                    logger.warning(f"Unknown intent in planning: {intent_str}")
            
            # Get execution plan
            execution_plan = await self.intent_classifier.get_execution_plan(
                intents=intent_enums,
                query=state['query']
            )
            
            # Determine next nodes based on plan
            next_nodes = []
            
            # Add sequence nodes
            if execution_plan.get('sequence'):
                next_nodes.extend(execution_plan['sequence'])
            
            # Add parallel nodes
            for parallel_group in execution_plan.get('parallel_groups', []):
                next_nodes.extend(parallel_group)
            
            state['next_nodes'] = next_nodes
            state['completed_nodes'] = []
            state['execution_path'].append('execution_planner')
            
            logger.info(f"Execution plan: {execution_plan}")
            logger.info(f"Next nodes: {next_nodes}")
            
            return state
            
        except Exception as e:
            logger.error(f"Execution planning failed: {str(e)}")
            state['errors'].append(f"Execution planning error: {str(e)}")
            return state

    def _route_execution(self, state: AgentState) -> str:
        """Route to the next node based on execution plan."""
        if not state.get('next_nodes'):
            return "end"
        
        # Get the first node from the plan
        next_node = state['next_nodes'][0]
        
        # Map node names to graph node names
        node_mapping = {
            'rag': 'rag',
            'sql': 'sql', 
            'meeting': 'meeting',
            'maps': 'maps',
            'synthesizer': 'synthesizer'
        }
        
        return node_mapping.get(next_node, 'end')

    async def _execute_rag(self, state: AgentState) -> AgentState:
        """Execute RAG agent."""
        try:
            logger.info("Executing RAG agent...")
            
            node_input = {
                'query': state['query'],
                'meta': state['meta'],
                'context': state['context']
            }
            
            result = await self.nodes['rag'].process_async(node_input)
            state['rag_result'] = result
            
            # Add to node results
            state['node_results'].append({
                'node_name': 'rag',
                'success': True,
                'data': result,
                'error': None
            })
            
            state['execution_path'].append('rag_agent')
            logger.info("RAG agent execution completed")
            
            return state
            
        except Exception as e:
            logger.error(f"RAG agent failed: {str(e)}")
            state['errors'].append(f"RAG error: {str(e)}")
            state['node_results'].append({
                'node_name': 'rag',
                'success': False,
                'data': None,
                'error': str(e)
            })
            return state

    async def _execute_sql(self, state: AgentState) -> AgentState:
        """Execute SQL agent."""
        try:
            logger.info("Executing SQL agent...")
            
            # Prepare context with RAG results if available
            enhanced_context = state['context'].copy()
            if state.get('rag_result'):
                enhanced_context['rag_result'] = state['rag_result']
            
            node_input = {
                'query': state['query'],
                'meta': state['meta'],
                'context': enhanced_context
            }
            
            result = await self.nodes['sql'].process_async(node_input)
            state['sql_result'] = result
            
            state['node_results'].append({
                'node_name': 'sql',
                'success': True,
                'data': result,
                'error': None
            })
            
            state['execution_path'].append('sql_agent')
            logger.info("SQL agent execution completed")
            
            return state
            
        except Exception as e:
            logger.error(f"SQL agent failed: {str(e)}")
            state['errors'].append(f"SQL error: {str(e)}")
            state['node_results'].append({
                'node_name': 'sql',
                'success': False,
                'data': None,
                'error': str(e)
            })
            return state

    async def _execute_meeting(self, state: AgentState) -> AgentState:
        """Execute Meeting agent."""
        try:
            logger.info("Executing Meeting agent...")
            
            node_input = {
                'query': state['query'],
                'meta': state['meta'],
                'context': state['context']
            }
            
            result = await self.nodes['meeting'].process_async(node_input)
            state['meeting_result'] = result
            
            # Check if meeting needs interaction - if so, return immediately
            if result.get('needs_interaction'):
                logger.info("Meeting agent requires interaction - returning immediately")
                state['final_response'] = result.get('message', 'Meeting booking requires additional information.')
                state['node_results'].append({
                    'node_name': 'meeting',
                    'success': True,
                    'data': result,
                    'error': None,
                    'needs_interaction': True
                })
                state['execution_path'].append('meeting_agent')
                # Skip synthesizer - return meeting's interactive message directly
                return state
            
            state['node_results'].append({
                'node_name': 'meeting',
                'success': True,
                'data': result,
                'error': None
            })
            
            state['execution_path'].append('meeting_agent')
            logger.info("Meeting agent execution completed")
            
            return state
            
        except Exception as e:
            logger.error(f"Meeting agent failed: {str(e)}")
            state['errors'].append(f"Meeting error: {str(e)}")
            state['node_results'].append({
                'node_name': 'meeting',
                'success': False,
                'data': None,
                'error': str(e)
            })
            return state

    async def _execute_maps(self, state: AgentState) -> AgentState:
        """Execute Maps agent with property context from SQL results."""
        try:
            logger.info("Executing Maps agent...")
            
            # Prepare enhanced context with SQL results if available
            enhanced_context = state['context'].copy()
            enhanced_query = state['query']
            
            # If we have SQL results with property data, enhance the maps query
            if state.get('sql_result') and state['sql_result'].get('data'):
                property_data = state['sql_result']['data'][0]  # Get first property
                property_address = property_data.get('address', '')
                property_code = property_data.get('property_code', '')
                
                logger.info(f"Using property {property_code} address: {property_address} for Maps search")
                
                # Enhance the query with actual property address
                if property_address and 'property' in state['query'].lower():
                    # Replace property reference with actual address
                    import re
                    # Replace "property P-XXX" or "property p-xxx" with actual address
                    enhanced_query = re.sub(
                        r'property\s+[pP]-?\d+', 
                        property_address, 
                        state['query'], 
                        flags=re.IGNORECASE
                    )
                    # Also replace just "P-XXX" with address
                    enhanced_query = re.sub(
                        r'\b[pP]-?\d+\b', 
                        property_address, 
                        enhanced_query, 
                        flags=re.IGNORECASE
                    )
                    logger.info(f"Enhanced Maps query: {enhanced_query}")
                
                # Add property context to the enhanced context
                enhanced_context['property_data'] = property_data
                enhanced_context['sql_result'] = state['sql_result']
                enhanced_context['property_address'] = property_address
            else:
                logger.warning("No SQL results available for Maps enhancement")
            
            node_input = {
                'query': enhanced_query,
                'meta': state['meta'],
                'context': enhanced_context
            }
            
            result = await self.nodes['maps'].process_async(node_input)
            state['maps_result'] = result
            
            state['node_results'].append({
                'node_name': 'maps',
                'success': True,
                'data': result,
                'error': None
            })
            
            state['execution_path'].append('maps_agent')
            logger.info(f"Maps agent execution completed with enhanced query: {enhanced_query}")
            
            return state
            
        except Exception as e:
            logger.error(f"Maps agent failed: {str(e)}")
            state['errors'].append(f"Maps error: {str(e)}")
            state['node_results'].append({
                'node_name': 'maps',
                'success': False,
                'data': None,
                'error': str(e)
            })
            return state

    async def _execute_synthesizer(self, state: AgentState) -> AgentState:
        """Execute Synthesizer agent."""
        try:
            logger.info("Executing Synthesizer agent...")
            
            # Prepare comprehensive context with all results
            enhanced_context = state['context'].copy()
            if state.get('rag_result'):
                enhanced_context['rag_result'] = state['rag_result']
            if state.get('sql_result'):
                enhanced_context['sql_result'] = state['sql_result']
            if state.get('meeting_result'):
                enhanced_context['meeting_result'] = state['meeting_result']
            if state.get('maps_result'):
                enhanced_context['maps_result'] = state['maps_result']
            
            node_input = {
                'query': state['query'],
                'meta': state['meta'],
                'context': enhanced_context
            }
            
            result = await self.nodes['synthesizer'].process_async(node_input)
            
            state['node_results'].append({
                'node_name': 'synthesizer',
                'success': True,
                'data': result,
                'error': None
            })
            
            state['final_response'] = result.get('response', 'Processing completed.')
            state['execution_path'].append('synthesizer_agent')
            
            logger.info("Synthesizer agent execution completed")
            
            return state
            
        except Exception as e:
            logger.error(f"Synthesizer agent failed: {str(e)}")
            state['errors'].append(f"Synthesizer error: {str(e)}")
            state['final_response'] = f"An error occurred during synthesis: {str(e)}"
            return state

    async def _control_workflow(self, state: AgentState) -> AgentState:
        """Control workflow execution and determine next steps."""
        try:
            # Mark current node as completed
            if state['next_nodes']:
                current_node = state['next_nodes'].pop(0)
                state['completed_nodes'].append(current_node)
            
            logger.info(f"Workflow control - Completed: {state['completed_nodes']}, Remaining: {state['next_nodes']}")
            
            return state
            
        except Exception as e:
            logger.error(f"Workflow control failed: {str(e)}")
            state['errors'].append(f"Workflow control error: {str(e)}")
            return state

    def _control_next_step(self, state: AgentState) -> str:
        """Determine the next step in the workflow."""
        
        # Check if any node needs interaction - if so, end workflow immediately
        for node_result in state.get('node_results', []):
            if node_result.get('needs_interaction'):
                logger.info(f"Node {node_result['node_name']} needs interaction - ending workflow")
                return "end"
        
        # If there are errors and no more nodes, go to synthesizer
        if state.get('errors') and not state.get('next_nodes'):
            return "synthesizer"
        
        # If no more nodes, check if we need synthesizer
        if not state.get('next_nodes'):
            if 'synthesizer' not in state.get('completed_nodes', []):
                return "synthesizer"
            else:
                return "end"
        
        # Get next node
        next_node = state['next_nodes'][0]
        
        # Map node names
        node_mapping = {
            'rag': 'rag',
            'sql': 'sql',
            'meeting': 'meeting', 
            'maps': 'maps',
            'synthesizer': 'synthesizer'
        }
        
        return node_mapping.get(next_node, 'end')

    async def handle_query(
        self,
        query: str,
        meta: Dict[str, Any],
        session_id: str,
        stream_callback: Optional[Any] = None
    ) -> Dict[str, Any]:
        """Main entry point for handling queries through LangGraph workflow."""
        print(f"🔍 LangGraphRouter - handle_query called with: '{query}'")
        print(f"🔍 LangGraphRouter - Meta: {meta}")
        print(f"🔍 LangGraphRouter - Session ID: {session_id}")
        
        try:
            if not self.is_initialized:
                print("❌ LangGraphRouter - Not initialized!")
                raise RuntimeError("LangGraph Router not initialized")
            
            print(f"🔍 LangGraphRouter - Router is initialized, proceeding...")
            logger.info(f"Processing query through LangGraph workflow: {query[:100]}...")
            
            # Initialize state
            print(f"🔍 LangGraphRouter - Creating initial state...")
            initial_state = AgentState(
                query=query,
                session_id=session_id,
                meta=meta,
                context={'session_id': session_id, 'query': query, 'meta': meta},
                intents=[],
                confidence=0.0,
                reasoning="",
                rag_result=None,
                sql_result=None,
                meeting_result=None,
                maps_result=None,
                node_results=[],
                final_response="",
                execution_path=[],
                next_nodes=[],
                completed_nodes=[],
                errors=[]
            )
            
            print(f"🔍 LangGraphRouter - About to execute workflow graph...")
            # Execute the workflow
            final_state = await self.graph.ainvoke(initial_state)
            print(f"🔍 LangGraphRouter - Workflow completed. Final state keys: {list(final_state.keys())}")
            
            # Format the response
            print(f"🔍 LangGraphRouter - Formatting response...")
            print(f"🔍 LangGraphRouter - Final intents: {final_state['intents']}")
            print(f"🔍 LangGraphRouter - Node results count: {len(final_state['node_results'])}")
            print(f"🔍 LangGraphRouter - Final response length: {len(final_state['final_response'])}")
            
            response = {
                'intents': final_state['intents'],
                'node_results': final_state['node_results'],
                'final_response': final_state['final_response'],
                'metadata': {
                    'execution_path': final_state['execution_path'],
                    'completed_nodes': final_state['completed_nodes'],
                    'confidence': final_state['confidence'],
                    'reasoning': final_state['reasoning'],
                    'errors': final_state['errors'],
                    'session_id': session_id,
                    'method': 'langgraph'
                }
            }
            
            print(f"🔍 LangGraphRouter - Returning response")
            return response
            
        except Exception as e:
            print(f"❌ LangGraphRouter - Exception in handle_query: {str(e)}")
            logger.error(f"LangGraph workflow failed: {str(e)}", exc_info=True)
            return {
                'intents': [],
                'node_results': [],
                'final_response': f"An error occurred while processing your request: {str(e)}",
                'metadata': {
                    'error': str(e),
                    'session_id': session_id,
                    'method': 'langgraph_error'
                }
            }