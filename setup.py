# #!/usr/bin/env python3
# """
# Setup script for the Proptek Multi-Node LangGraph application.
# Run this script to initialize the environment and database.
# """

# import os
# import asyncio
# import sys
# from pathlib import Path

# # Add the project root to Python path
# project_root = Path(__file__).parent
# sys.path.insert(0, str(project_root))

# from app.core.config import get_settings
# from app.nodes.rag_node import RAGNode
# from app.nodes.sql_node import SQLNode
# from app.utils.logger import setup_logger

# logger = setup_logger(__name__)

# async def setup_environment():
#     """Set up the environment for the application."""
#     logger.info("Setting up Proptek Multi-Node LangGraph environment...")
    
#     try:
#         # Create necessary directories
#         directories = [
#             'data/legal_docs',
#             'data/vector_store',
#             'logs',
#             'tests/unit',
#             'tests/integration'
#         ]
        
#         for directory in directories:
#             Path(directory).mkdir(parents=True, exist_ok=True)
#             logger.info(f"Created directory: {directory}")
        
#         # Initialize SQL database
#         logger.info("Initializing SQL database...")
#         sql_node = SQLNode()
#         await sql_node.initialize()
#         logger.info("SQL database initialized successfully")
        
#         # Initialize RAG vector store
#         logger.info("Initializing RAG vector store...")
#         rag_node = RAGNode()
#         await rag_node.initialize()
#         logger.info("RAG vector store initialized successfully")
        
#         # Create .env file if it doesn't exist
#         env_file = Path('.env')
#         if not env_file.exists():
#             env_example = Path('.env.example')
#             if env_example.exists():
#                 with open(env_example, 'r') as f:
#                     env_content = f.read()
                
#                 with open(env_file, 'w') as f:
#                     f.write(env_content)
                
#                 logger.info("Created .env file from .env.example")
#                 logger.warning("Please update .env file with your actual API keys!")
#             else:
#                 logger.warning(".env.example file not found")
        
#         logger.info("Environment setup completed successfully!")
#         logger.info("\nNext steps:")
#         logger.info("1. Update .env file with your API keys")
#         logger.info("2. Install dependencies: pip install -r requirements.txt")
#         logger.info("3. Start the server: python main.py")
#         logger.info("4. Run Streamlit UI: streamlit run ui/streamlit_app.py")
        
#     except Exception as e:
#         logger.error(f"Error during setup: {str(e)}", exc_info=True)
#         sys.exit(1)

# if __name__ == "__main__":
#     asyncio.run(setup_environment())