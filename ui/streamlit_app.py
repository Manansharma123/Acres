"""Streamlit UI for demonstrating the Multi-Node LangGraph application."""

import streamlit as st
import requests
import json
from datetime import datetime

# Page configuration
st.set_page_config(
    page_title="Proptek Multi-Node LangGraph Demo",
    page_icon="🏢",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Title and description
st.title("🏢  Multi-Node LangGraph Demo")
st.markdown("""
This demo showcases a Multi-Node LangGraph application that can:
- 📄 Search legal documents (RAG)
- 🗄️ Query real estate database (SQL)
- 📍 Find nearby locations (Maps)
- 📅 Book meetings (Meeting API)
- 🤖 Synthesize intelligent responses
""")

# Sidebar configuration
st.sidebar.header("⚙️ Configuration")

# Server settings
server_base_url = st.sidebar.text_input(
    "Backend Server URL",
    value="http://localhost:8000",
    help="Backend API server endpoint"
)

# Document Upload Section
st.sidebar.header("📄 Document Upload")
uploaded_file = st.sidebar.file_uploader(
    "Upload a document for analysis",
    type=['pdf', 'txt', 'docx'],
    help="Upload legal documents, contracts, or any text files for RAG analysis"
)

if uploaded_file is not None:
    # Auto-process document on upload
    upload_key = f"uploaded_{uploaded_file.name}_{len(uploaded_file.getvalue())}"
    
    if upload_key not in st.session_state.get('processed_files', set()):
        with st.spinner(f"🔄 Processing {uploaded_file.name} in parallel..."):
            try:
                # Call document ingestion endpoint immediately
                files = {'file': (uploaded_file.name, uploaded_file.getvalue(), uploaded_file.type)}
                response = requests.post(
                    f"{server_base_url}/ingest-document",
                    files=files,
                    timeout=120
                )
                
                if response.status_code == 200:
                    result = response.json()
                    st.sidebar.success(f"✅ Document processed: {result.get('chunks_created', 0)} chunks created")
                    
                    # Track processed files
                    if 'processed_files' not in st.session_state:
                        st.session_state.processed_files = set()
                    st.session_state.processed_files.add(upload_key)
                    
                    # Add to chat history that document was processed
                    doc_message = f"📄 Document '{uploaded_file.name}' has been processed and is ready for analysis."
                    st.session_state.messages.append({
                        "role": "assistant", 
                        "content": doc_message,
                        "metadata": {"type": "document_upload", "filename": uploaded_file.name}
                    })
                    
                    st.session_state.document_uploaded = True
                    st.rerun()  # Refresh to show the message
                else:
                    st.sidebar.error(f"❌ Upload failed: {response.status_code}")
                    
            except Exception as e:
                st.sidebar.error(f"❌ Upload error: {str(e)}")
    else:
        st.sidebar.info(f"✅ {uploaded_file.name} already processed")

# Example Queries (Helper Section)
with st.sidebar.expander("💡 Example Queries (Auto Intent Detection)"):
    st.markdown("""
    **📄 RAG (Upload documents first):**
    - "What are the key terms in this contract?"
    - "Summarize the payment clauses"
    - "Explain the legal obligations mentioned"
    
    **🗄️ Database Queries:**
    - "Find property P-123 in the database"
    - "Show me all active properties for sale"
    - "Check property details for P-456"
    
    **📅 Meeting Booking:**
    - "Schedule a meeting tomorrow morning"
    - "Book appointment with the agent next week"
    - "Arrange a call with the seller"
    
    **🗺️ Location Search:**
    - "Find hospitals within 2 km of downtown"
    - "Show restaurants near the property"
    
    **🤖 Multi-Intent (RAG→SQL→Meeting chains):**
    - "Find property P-123 and book a meeting tomorrow"
    - "Check the contract terms and schedule an appointment"
    - "Analyze uploaded document then find nearby restaurants"
    
    🎆 **The system automatically detects your intent - no manual selection needed!**
    """)

# Connection test
if st.sidebar.button("Test Connection"):
    try:
        response = requests.get(f"{server_base_url}/health", timeout=5)
        if response.status_code == 200:
            health_data = response.json()
            st.sidebar.success("✅ Server is running")
            st.sidebar.json(health_data)
        else:
            st.sidebar.error(f"❌ Server error: {response.status_code}")
    except Exception as e:
        st.sidebar.error(f"❌ Connection failed: {str(e)}")

# Main interface
st.header("💬 Chat Interface")

# Initialize chat history
if "messages" not in st.session_state:
    st.session_state.messages = []

# Display chat messages from history on app rerun
for message in st.session_state.messages:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])
        if "metadata" in message:
            with st.expander("Response Details"):
                st.json(message["metadata"])

# Get user input - pure intent detection, no manual selection
user_input = st.chat_input("Ask anything - I'll automatically route to the right system (RAG, SQL, Maps, Meetings)...")

if user_input:
    # Add user message to chat history
    st.session_state.messages.append({"role": "user", "content": user_input})
    
    # Display user message
    with st.chat_message("user"):
        st.markdown(user_input)
    
    # Display assistant response
    with st.chat_message("assistant"):
        message_placeholder = st.empty()
        
        try:
            # Show processing message
            message_placeholder.markdown("🔄 Processing your request...")
            
            # Call the full query endpoint for intelligent routing
            response = requests.get(
                f"{server_base_url}/query",
                params={"query": user_input},
                timeout=None
            )
            
            if response.status_code == 200:
                result = response.json()
                
                if result.get("status") == "success":
                    # Extract the full router result
                    router_result = result.get("result", {})
                    
                    # Get detected intents
                    intents = router_result.get("intents", [])
                    node_results = router_result.get("node_results", [])
                    final_response = router_result.get("final_response", "")
                    
                    # Create response based on intents and results
                    response_text = ""
                    
                    # Show detected intents
                    if intents:
                        response_text += f"🎯 **Detected intents:** {', '.join(intents)}\n\n"
                    
                    # Show node results with better formatting
                    for node_result in node_results:
                        node_name = node_result.get("node_name", "")
                        node_data = node_result.get("data", {})  # Changed from 'result' to 'data'
                        
                        if node_name == "rag" and node_data.get("retrieved_docs"):
                            docs = node_data.get("retrieved_docs", [])
                            # response_text += f"📄 **RAG Analysis - Found {len(docs)} relevant sections:**\n\n"
                            
                            # for i, doc in enumerate(docs[:3], 1):
                            #     content = doc.get("content", "")
                            #     if len(content) > 300:
                            #         content = content[:300] + "..."
                            #     response_text += f"**Section {i}:** {content}\n\n"
                                
                            response_text += f"📊 **Total documents found:** {node_data.get('total_docs_found', 0)}\n"
                            response_text += f"📁 **Source:** {node_data.get('sources', [{}])[0].get('filename', 'Document')}\n\n"
                        
                        elif node_name == "meeting" and node_data.get("booking_result"):
                            booking = node_data.get("booking_result", {})
                            response_text += f"📅 **Meeting booked successfully!**\n"
                            response_text += f"• **Booking ID:** {booking.get('booking_id', 'N/A')}\n"
                            response_text += f"• **Date:** {booking.get('meeting_date', 'N/A')}\n"
                            response_text += f"• **Time:** {booking.get('meeting_time', 'N/A')}\n"
                            response_text += f"• **Purpose:** {booking.get('purpose', 'Meeting')}\n\n"
                        
                        elif node_name == "sql" and node_data.get("data"):
                            results = node_data.get("data", [])
                            sql_query = node_data.get("generated_sql", "")
                            response_text += f"🗄️ **Database Query Results:**\n"
                            response_text += f"• **SQL:** `{sql_query[:100]}{'...' if len(sql_query) > 100 else ''}`\n"
                            response_text += f"• **Found {len(results)} records**\n"
                            
                            # Show first few results
                            for i, record in enumerate(results[:2], 1):
                                if isinstance(record, dict) and 'property_code' in record:
                                    response_text += f"  - **Property {i}:** {record.get('property_code')} - {record.get('address', 'No address')}\n"
                            response_text += "\n"
                        
                        elif node_name == "maps" and node_data.get("places"):
                            places = node_data.get("places", [])
                            response_text += f"📍 **Found {len(places)} nearby locations:**\n"
                            for i, place in enumerate(places[:3], 1):
                                response_text += f"  - **{place.get('name', 'Unknown')}**: {place.get('address', 'No address')}\n"
                            response_text += "\n"
                    
                    # Add final response
                    if final_response:
                        response_text += f"\n🤖 **AI Response:**\n{final_response}"
                    
                    # If no specific node results, show the final response
                    if not response_text.strip() and final_response:
                        response_text = final_response
                    elif not response_text.strip():
                        response_text = "❌ No relevant results found for your query."
                    
                    message_placeholder.markdown(response_text)
                    
                    # Add to chat history
                    st.session_state.messages.append({
                        "role": "assistant", 
                        "content": response_text,
                        "metadata": result
                    })
                    
                else:
                    error_msg = f"❌ Error: {result.get('error', 'Unknown error')}"
                    message_placeholder.markdown(error_msg)
                    st.session_state.messages.append({"role": "assistant", "content": error_msg})
            else:
                error_msg = f"❌ Server error: HTTP {response.status_code}"
                message_placeholder.markdown(error_msg)
                st.session_state.messages.append({"role": "assistant", "content": error_msg})
                
        except requests.exceptions.Timeout:
            error_msg = "❌ Request timeout. The server might be busy processing your request."
            message_placeholder.markdown(error_msg)
            st.session_state.messages.append({"role": "assistant", "content": error_msg})
            
        except Exception as e:
            error_msg = f"❌ Error: {str(e)}"
            message_placeholder.markdown(error_msg)
            st.session_state.messages.append({"role": "assistant", "content": error_msg})

# Sidebar tools
st.sidebar.header("🛠️ Tools")

if st.sidebar.button("Clear Chat History"):
    st.session_state.messages = []
    st.rerun()

# API endpoints info
with st.sidebar.expander("API Endpoints"):
    st.markdown(f"""
    **Backend Server:** {server_base_url}
    
    - Health Check: `/health`
    - Full Query Router: `/query?query=YOUR_QUESTION`
    - RAG Test: `/test-rag?query=YOUR_QUESTION`
    - API Docs: `/docs`
    """)

# Footer
st.markdown("---")
