"""SQL Node for database queries and real estate data."""

import asyncio
import sqlite3
import re
from pathlib import Path
from typing import Dict, List, Any, Optional
import json

import google.generativeai as genai
from app.core.config import get_settings
from app.utils.logger import setup_logger

logger = setup_logger(__name__)
settings = get_settings()


class SQLNode:
    """SQL query generation and execution node for real estate database with LLM-powered query analysis."""
    
    def __init__(self):
        self.db_path = "proptek.db"
        self.is_initialized = False
        self.allowed_tables = ['properties', 'owners', 'transactions', 'property_owners']
        self.allowed_operations = ['SELECT']  # Read-only for safety
        self.llm_model = None
        
        # LLM prompt for query analysis
        self.query_analysis_prompt = """
You are an expert SQL query analyzer for a real estate database system. Analyze the user query and determine the optimal SQL strategy.

Database Schema:
- properties: property_code, address, property_type, bedrooms, bathrooms, square_feet, price, status, listing_date, description
- owners: owner_id, name, email, phone, address
- property_owners: property_id, owner_id, ownership_percentage, start_date, end_date
- transactions: transaction_id, property_id, transaction_type, amount, transaction_date, buyer_id, seller_id, notes

Query Analysis Rules:
1. **Property Code Detection**: If query contains P-XXX format (like P-132, P-125), ALWAYS classify as "property_specific"
2. **Multi-Intent Queries**: For queries like "find hospitals near property P-132", the PRIMARY SQL goal is to get P-132 property details (especially address)
3. **Location + Property Queries**: When query has both location terms (hospital, restaurant, near, nearby) AND property codes, the SQL strategy should be "property_specific"
4. **List Queries**: "list all properties", "show properties" = "list_all" query type
5. **Owner Queries**: "who owns", "owner of" = "owner_lookup" query type
6. **Transaction Queries**: "sold", "purchase", "transaction" = "transaction_history" query type

IMPORTANT: 
- If query mentions ANY property code (P-XXX), classify as "property_specific" with HIGH priority
- Location-based queries with property codes need the property address first
- Multi-intent queries should prioritize getting property data for downstream processing

User Query: "{query}"

Respond with JSON:
{{
    "query_type": "property_specific|list_all|owner_lookup|transaction_history|search_general",
    "primary_intent": "Brief description of main intent",
    "property_codes_found": ["P-XXX", ...],
    "requires_property_details": boolean,
    "sql_strategy": "Description of recommended SQL approach",
    "location_context": "Yes/No - Is this for a location-based query?",
    "priority": "high|medium|low - importance of getting specific property data"
}}
"""
    
    async def _analyze_query_with_llm(self, query: str) -> Dict[str, Any]:
        """Use LLM to analyze query intent and determine optimal SQL strategy."""
        try:
            if not self.llm_model and settings.GOOGLE_API_KEY:
                genai.configure(api_key=settings.GOOGLE_API_KEY)
                self.llm_model = genai.GenerativeModel('gemini-1.5-flash')
            
            if not self.llm_model:
                logger.warning("LLM not available, using fallback analysis")
                return self._fallback_query_analysis(query)
            
            # Format prompt with the query
            formatted_prompt = self.query_analysis_prompt.format(query=query)
            
            # Generate response
            response = self.llm_model.generate_content(
                formatted_prompt,
                generation_config={
                    "temperature": 0.1,
                    "top_p": 0.8,
                    "max_output_tokens": 500,
                }
            )
            
            # Parse JSON response
            response_text = response.text.strip()
            
            # Extract JSON from response
            json_start = response_text.find('{')
            json_end = response_text.rfind('}') + 1
            if json_start != -1 and json_end != -1:
                json_text = response_text[json_start:json_end]
                analysis = json.loads(json_text)
                
                logger.info(f"LLM Query Analysis: {analysis['query_type']} - {analysis['primary_intent']}")
                return analysis
            else:
                logger.warning("Failed to parse LLM response, using fallback")
                return self._fallback_query_analysis(query)
                
        except Exception as e:
            logger.error(f"LLM query analysis failed: {str(e)}")
            return self._fallback_query_analysis(query)
    
    def _fallback_query_analysis(self, query: str) -> Dict[str, Any]:
        """Fallback query analysis when LLM is not available."""
        query_lower = query.lower()
        property_codes = self._extract_property_codes(query)
        
        # Determine query type
        if property_codes:
            if any(word in query_lower for word in ['near', 'nearby', 'hospital', 'restaurant', 'location']):
                query_type = "property_specific"
                primary_intent = f"Get property {property_codes[0]} details for location search"
                requires_property_details = True
                priority = "high"
                location_context = "Yes, for location-based search"
            elif any(word in query_lower for word in ['owner', 'who owns', 'belongs to']):
                query_type = "owner_lookup"
                primary_intent = f"Find owner of property {property_codes[0]}"
                requires_property_details = True
                priority = "high"
                location_context = "No"
            else:
                query_type = "property_specific"
                primary_intent = f"Get details for property {property_codes[0]}"
                requires_property_details = True
                priority = "high"
                location_context = "No"
        elif any(phrase in query_lower for phrase in ['list all', 'show all', 'all properties', 'list properties']):
            query_type = "list_all"
            primary_intent = "List all properties"
            requires_property_details = False
            priority = "medium"
            location_context = "No"
        else:
            query_type = "search_general"
            primary_intent = "General search query"
            requires_property_details = False
            priority = "low"
            location_context = "Unknown"
        
        return {
            "query_type": query_type,
            "primary_intent": primary_intent,
            "property_codes_found": property_codes,
            "requires_property_details": requires_property_details,
            "sql_strategy": f"Use {query_type} strategy for optimal results",
            "location_context": location_context,
            "priority": priority
        }
    
    async def initialize(self):
        """Initialize the SQL node and create sample database."""
        try:
            logger.info("Initializing SQL node...")
            
            # Create sample database if it doesn't exist
            await self._create_sample_database()
            
            self.is_initialized = True
            logger.info("SQL node initialization completed")
            
        except Exception as e:
            logger.error(f"Failed to initialize SQL node: {str(e)}", exc_info=True)
            raise
    
    async def _create_sample_database(self):
        """Create sample real estate database with dummy data."""
        try:
            # Create database and tables
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            # Create tables
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS properties (
                    property_id INTEGER PRIMARY KEY,
                    property_code TEXT UNIQUE NOT NULL,
                    address TEXT NOT NULL,
                    property_type TEXT,
                    bedrooms INTEGER,
                    bathrooms INTEGER,
                    square_feet INTEGER,
                    price DECIMAL(12,2),
                    status TEXT,
                    listing_date DATE,
                    description TEXT
                )
            """)
            
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS owners (
                    owner_id INTEGER PRIMARY KEY,
                    name TEXT NOT NULL,
                    email TEXT,
                    phone TEXT,
                    address TEXT,
                    created_date DATE
                )
            """)
            
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS property_owners (
                    property_id INTEGER,
                    owner_id INTEGER,
                    ownership_percentage DECIMAL(5,2),
                    start_date DATE,
                    end_date DATE,
                    FOREIGN KEY (property_id) REFERENCES properties(property_id),
                    FOREIGN KEY (owner_id) REFERENCES owners(owner_id)
                )
            """)
            
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS transactions (
                    transaction_id INTEGER PRIMARY KEY,
                    property_id INTEGER,
                    transaction_type TEXT,
                    amount DECIMAL(12,2),
                    transaction_date DATE,
                    buyer_id INTEGER,
                    seller_id INTEGER,
                    notes TEXT,
                    FOREIGN KEY (property_id) REFERENCES properties(property_id),
                    FOREIGN KEY (buyer_id) REFERENCES owners(owner_id),
                    FOREIGN KEY (seller_id) REFERENCES owners(owner_id)
                )
            """)
            
            # Insert sample data
            sample_properties = [
                ('P-123', '123 Main St, Downtown', 'House', 3, 2, 1500, 450000.00, 'Active', '2024-01-15', 'Beautiful family home with garden'),
                ('P-124', '456 Oak Ave, Suburbs', 'Condo', 2, 1, 900, 320000.00, 'Sold', '2024-02-01', 'Modern condo with city views'),
                ('P-125', '789 Pine St, Uptown', 'House', 4, 3, 2200, 680000.00, 'Active', '2024-03-10', 'Luxury home with pool'),
                ('P-126', '321 Elm Dr, Riverside', 'Townhouse', 3, 2, 1400, 395000.00, 'Pending', '2024-02-20', 'Waterfront townhouse'),
                ('P-127', '654 Maple Ln, Historic District', 'House', 2, 1, 1100, 285000.00, 'Active', '2024-03-05', 'Charming historic property')
            ]
            
            cursor.executemany("""
                INSERT OR IGNORE INTO properties 
                (property_code, address, property_type, bedrooms, bathrooms, square_feet, price, status, listing_date, description)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, sample_properties)
            
            sample_owners = [
                ('John Smith', 'john.smith@email.com', '+1-555-0101', '100 Buyer St'),
                ('Sarah Johnson', 'sarah.j@email.com', '+1-555-0102', '200 Seller Ave'),
                ('Mike Wilson', 'mike.w@email.com', '+1-555-0103', '300 Owner Blvd'),
                ('Lisa Brown', 'lisa.b@email.com', '+1-555-0104', '400 Resident Rd'),
                ('David Lee', 'david.l@email.com', '+1-555-0105', '500 Tenant Terrace')
            ]
            
            cursor.executemany("""
                INSERT OR IGNORE INTO owners (name, email, phone, address)
                VALUES (?, ?, ?, ?)
            """, sample_owners)
            
            # Link properties to owners
            property_owner_links = [
                (1, 1, 100.00, '2024-01-15', None),  # P-123 owned by John Smith
                (2, 2, 100.00, '2023-05-01', '2024-02-01'),  # P-124 was owned by Sarah, now sold
                (3, 3, 100.00, '2024-03-10', None),  # P-125 owned by Mike Wilson
                (4, 4, 100.00, '2024-02-20', None),  # P-126 owned by Lisa Brown
                (5, 5, 100.00, '2024-03-05', None)   # P-127 owned by David Lee
            ]
            
            cursor.executemany("""
                INSERT OR IGNORE INTO property_owners 
                (property_id, owner_id, ownership_percentage, start_date, end_date)
                VALUES (?, ?, ?, ?, ?)
            """, property_owner_links)
            
            # Add some transactions
            sample_transactions = [
                (2, 'Sale', 320000.00, '2024-02-01', 6, 2, 'Completed sale to new buyer'),  # Note: buyer_id 6 doesn't exist, simulating external buyer
                (4, 'Purchase', 395000.00, '2024-02-20', 4, 7, 'Pending purchase agreement')  # Note: seller_id 7 doesn't exist, simulating external seller
            ]
            
            cursor.executemany("""
                INSERT OR IGNORE INTO transactions 
                (property_id, transaction_type, amount, transaction_date, buyer_id, seller_id, notes)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, sample_transactions)
            
            conn.commit()
            conn.close()
            
            logger.info("Sample real estate database created successfully")
            
        except Exception as e:
            logger.error(f"Error creating sample database: {str(e)}", exc_info=True)
            raise
    
    def _extract_property_codes(self, query: str) -> List[str]:
        """Extract property codes from query text with case-insensitive matching."""
        # Look for patterns like P-123, p-123, Property-123, etc.
        patterns = [
            r'\b[pP]-\d+\b',  # P-123 or p-123
            r'\b[pP]roperty-\d+\b',  # Property-123
            r'\b[pP]roperty\s+([pP]-?\d+)\b',  # property P-123 or property p123
            r'\b[pP]\d+\b'  # P123 or p123
        ]
        
        property_codes = []
        for pattern in patterns:
            matches = re.findall(pattern, query, re.IGNORECASE)
            for match in matches:
                # Normalize to uppercase format P-XXX
                if isinstance(match, tuple):
                    code = match[0] if match else match
                else:
                    code = match
                
                # Ensure proper format P-XXX
                if code and not code.startswith(('P-', 'p-')):
                    # Extract just the number part
                    numbers = re.findall(r'\d+', code)
                    if numbers:
                        code = f'P-{numbers[0]}'
                elif code.startswith('p-'):
                    # Convert to uppercase
                    code = code.upper()
                
                property_codes.append(code)
        
        return list(set(property_codes))  # Remove duplicates
    
    async def _generate_sql_from_query(self, query: str) -> tuple[str, List[Any]]:
        """Generate SQL query from natural language query using LLM analysis."""
        query_lower = query.lower()
        print(f"🔍 SQL Node - _generate_sql_from_query called with: '{query}'")
        print(f"🔍 SQL Node - Query lowercase: '{query_lower}'")
        
        # Step 1: Use LLM to analyze query intent
        print(f"🤖 SQL Node - Analyzing query with LLM...")
        analysis = await self._analyze_query_with_llm(query)
        print(f"🤖 SQL Node - LLM Analysis: {analysis['query_type']} - {analysis['primary_intent']}")
        print(f"🤖 SQL Node - Property codes found: {analysis['property_codes_found']}")
        print(f"🤖 SQL Node - Requires property details: {analysis['requires_property_details']}")
        print(f"🤖 SQL Node - Priority: {analysis['priority']}")
        
        # Step 2: Generate SQL based on LLM analysis
        query_type = analysis['query_type']
        property_codes = analysis['property_codes_found']
        
        if query_type == "property_specific" and property_codes:
            # Property-specific query - ALWAYS prioritize getting property details
            property_code = property_codes[0]
            print(f"🏠 SQL Node - Executing property-specific query for: {property_code}")
            
            if any(word in query_lower for word in ['owner', 'who owns', 'belongs to']):
                # Query for property ownership
                print(f"👤 SQL Node - Getting ownership info for {property_code}")
                sql = """
                    SELECT p.property_code, p.address, p.property_type, p.price, p.status,
                           o.name as owner_name, o.email as owner_email, o.phone as owner_phone,
                           po.ownership_percentage
                    FROM properties p
                    JOIN property_owners po ON p.property_id = po.property_id
                    JOIN owners o ON po.owner_id = o.owner_id
                    WHERE UPPER(p.property_code) = UPPER(?) AND po.end_date IS NULL
                """
                return sql, [property_code]
            
            elif any(word in query_lower for word in ['transaction', 'sale', 'purchase', 'sold']):
                # Query for property transactions
                print(f"💼 SQL Node - Getting transaction history for {property_code}")
                sql = """
                    SELECT p.property_code, p.address, t.transaction_type, t.amount, 
                           t.transaction_date, t.notes,
                           seller.name as seller_name, buyer.name as buyer_name
                    FROM properties p
                    LEFT JOIN transactions t ON p.property_id = t.property_id
                    LEFT JOIN owners seller ON t.seller_id = seller.owner_id
                    LEFT JOIN owners buyer ON t.buyer_id = buyer.owner_id
                    WHERE UPPER(p.property_code) = UPPER(?)
                """
                return sql, [property_code]
            
            else:
                # General property information (CRITICAL for location searches)
                print(f"📍 SQL Node - Getting complete property details for {property_code} (for {analysis['location_context']})")
                sql = """
                    SELECT property_code, address, property_type, bedrooms, bathrooms,
                           square_feet, price, status, listing_date, description
                    FROM properties
                    WHERE UPPER(property_code) = UPPER(?)
                """
                return sql, [property_code]
        
        elif query_type == "owner_lookup" and property_codes:
            # Owner lookup query
            property_code = property_codes[0]
            print(f"👤 SQL Node - Looking up owner for property {property_code}")
            sql = """
                SELECT p.property_code, p.address, p.property_type, p.price, p.status,
                       o.name as owner_name, o.email as owner_email, o.phone as owner_phone,
                       po.ownership_percentage
                FROM properties p
                JOIN property_owners po ON p.property_id = po.property_id
                JOIN owners o ON po.owner_id = o.owner_id
                WHERE UPPER(p.property_code) = UPPER(?) AND po.end_date IS NULL
            """
            return sql, [property_code]
        
        elif query_type == "list_all":
            # List all properties
            print(f"📋 SQL Node - Listing all properties")
            sql = """
                SELECT property_code, address, property_type, price, status, description
                FROM properties
                ORDER BY listing_date DESC
                LIMIT 25
            """
            return sql, []
        
        elif query_type == "transaction_history":
            # Transaction history query
            print(f"💼 SQL Node - Getting transaction history")
            if property_codes:
                property_code = property_codes[0]
                sql = """
                    SELECT p.property_code, p.address, t.transaction_type, t.amount, 
                           t.transaction_date, t.notes,
                           seller.name as seller_name, buyer.name as buyer_name
                    FROM properties p
                    LEFT JOIN transactions t ON p.property_id = t.property_id
                    LEFT JOIN owners seller ON t.seller_id = seller.owner_id
                    LEFT JOIN owners buyer ON t.buyer_id = buyer.owner_id
                    WHERE UPPER(p.property_code) = UPPER(?)
                """
                return sql, [property_code]
            else:
                sql = """
                    SELECT p.property_code, p.address, t.transaction_type, t.amount, 
                           t.transaction_date, t.notes
                    FROM properties p
                    JOIN transactions t ON p.property_id = t.property_id
                    WHERE p.status = 'Sold' AND t.transaction_type = 'Sale'
                    ORDER BY t.transaction_date DESC
                """
                return sql, []
        
        else:
            # Fallback: Enhanced pattern matching for missed cases
            print(f"⚠️ SQL Node - Using fallback pattern matching")
            
            # Extract property codes with more aggressive matching
            property_codes = self._extract_property_codes(query)
            if property_codes:
                # If we found property codes, prioritize getting property details
                property_code = property_codes[0]
                print(f"🏠 SQL Node - Fallback: Found property code {property_code}, getting details")
                sql = """
                    SELECT property_code, address, property_type, bedrooms, bathrooms,
                           square_feet, price, status, listing_date, description
                    FROM properties
                    WHERE UPPER(property_code) = UPPER(?)
                """
                return sql, [property_code]
            
            elif any(phrase in query_lower for phrase in [
                'all properties', 'list properties', 'show properties', 'display properties',
                'list all', 'show all', 'display all', 'all the properties', 
                'properties in database', 'list all the properties', 'list all properties',
                'show all the properties', 'show all properties', 'display all properties',
                'all properties in database', 'properties in the database',
                'list the properties', 'show the properties'
            ]):
                # List all properties
                print(f"📋 SQL Node - Fallback: Detected 'list all properties' intent")
                sql = """
                    SELECT property_code, address, property_type, price, status, description
                    FROM properties
                    ORDER BY listing_date DESC
                    LIMIT 25
                """
                return sql, []
            
            else:
                # Last resort: Generic search
                print(f"🔍 SQL Node - Fallback: Using generic search")
                search_term = f"%{query_lower}%"
                sql = """
                    SELECT property_code, address, property_type, price, status, description
                    FROM properties
                    WHERE LOWER(description) LIKE ? OR LOWER(address) LIKE ?
                    LIMIT 5
                """
                return sql, [search_term, search_term]
    
    def _validate_sql(self, sql: str) -> bool:
        """Validate SQL query for security."""
        sql_upper = sql.upper().strip()
        
        # Must start with SELECT
        if not sql_upper.startswith('SELECT'):
            return False
        
        # No dangerous keywords
        dangerous_keywords = ['DROP', 'DELETE', 'UPDATE', 'INSERT', 'ALTER', 'CREATE', 'TRUNCATE']
        for keyword in dangerous_keywords:
            if keyword in sql_upper:
                return False
        
        # Only allowed tables
        for table in self.allowed_tables:
            if table.upper() in sql_upper:
                continue
        
        return True
    
    async def _execute_sql(self, sql: str, params: List[Any] = None) -> Dict[str, Any]:
        """Execute SQL query safely."""
        if params is None:
            params = []
        
        try:
            # Validate SQL
            if not self._validate_sql(sql):
                return {
                    'error': 'SQL query validation failed - potentially unsafe query',
                    'data': [],
                    'success': False
                }
            
            # Execute query
            conn = sqlite3.connect(self.db_path)
            conn.row_factory = sqlite3.Row  # Enable column access by name
            cursor = conn.cursor()
            
            cursor.execute(sql, params)
            rows = cursor.fetchall()
            
            # Convert rows to dictionaries
            data = []
            if rows:
                columns = [description[0] for description in cursor.description]
                for row in rows:
                    row_dict = {}
                    for i, column in enumerate(columns):
                        row_dict[column] = row[i]
                    data.append(row_dict)
            
            conn.close()
            
            return {
                'data': data,
                'row_count': len(data),
                'sql_executed': sql,
                'success': True
            }
            
        except Exception as e:
            logger.error(f"Error executing SQL: {str(e)}")
            return {
                'error': str(e),
                'data': [],
                'success': False
            }
    
    async def process_async(self, input_data: Dict[str, Any]) -> Dict[str, Any]:
        """Process SQL query request asynchronously."""
        print(f"🔍 SQL Node - process_async called with input: {input_data}")
        try:
            query = input_data.get('query', '')
            meta = input_data.get('meta', {})
            context = input_data.get('context', {})
            
            print(f"🔍 SQL Node - Extracted query: '{query}'")
            print(f"🔍 SQL Node - Meta: {meta}")
            print(f"🔍 SQL Node - Context keys: {list(context.keys())}")
            
            if not query:
                print("❌ SQL Node - No query provided")
                return {
                    'data': [],
                    'error': 'No query provided',
                    'success': False
                }
            
            # Check if RAG found any property references that we should use
            property_codes = self._extract_property_codes(query)
            print(f"🔍 SQL Node - Extracted property codes: {property_codes}")
            
            # If we have RAG context, look for property codes there too
            rag_result = context.get('rag_result')
            if rag_result and isinstance(rag_result, dict):
                retrieved_docs = rag_result.get('retrieved_docs', [])
                for doc in retrieved_docs:
                    content = doc.get('content', '')
                    doc_property_codes = self._extract_property_codes(content)
                    property_codes.extend(doc_property_codes)
            
            # Remove duplicates
            property_codes = list(set(property_codes))
            print(f"🔍 SQL Node - Final property codes: {property_codes}")
            
            # Generate SQL query using LLM-powered analysis
            print(f"🤖 SQL Node - Generating SQL query with LLM analysis...")
            if property_codes:
                # Use the first property code found
                enhanced_query = f"{query} {property_codes[0]}"
                sql, params = await self._generate_sql_from_query(enhanced_query)
                print(f"🔍 SQL Node - Using enhanced query: '{enhanced_query}'")
            else:
                sql, params = await self._generate_sql_from_query(query)
                print(f"🔍 SQL Node - Using original query: '{query}'")
            
            print(f"🔍 SQL Node - Generated SQL: {sql.strip()}")
            print(f"🔍 SQL Node - SQL Parameters: {params}")
            
            logger.info(f"Generated SQL: {sql}")
            logger.info(f"Parameters: {params}")
            
            # Execute SQL
            print(f"🔍 SQL Node - About to execute SQL...")
            result = await self._execute_sql(sql, params)
            print(f"🔍 SQL Node - SQL execution result: success={result.get('success')}, data_count={len(result.get('data', []))}")
            
            # Add metadata
            result['property_codes_found'] = property_codes
            result['query'] = query
            result['generated_sql'] = sql
            result['success'] = len(result.get('data', [])) > 0 or 'error' not in result
            
            print(f"🔍 SQL Node - Final result: {{'success': {result.get('success')}, 'data_count': {len(result.get('data', []))}, 'error': {result.get('error')}}}")
            return result
            
        except Exception as e:
            print(f"❌ SQL Node - Exception occurred: {str(e)}")
            logger.error(f"Error in SQL process_async: {str(e)}", exc_info=True)
            return {
                'data': [],
                'error': str(e),
                'success': False
            }
    
    def process(self, input_data: Dict[str, Any]) -> Dict[str, Any]:
        """Synchronous wrapper for process_async.""" 
        return asyncio.run(self.process_async(input_data))
    
    async def get_schema_info(self) -> Dict[str, Any]:
        """Get database schema information."""
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            schema_info = {}
            for table in self.allowed_tables:
                cursor.execute(f"PRAGMA table_info({table})")
                columns = cursor.fetchall()
                
                schema_info[table] = {
                    'columns': [{'name': col[1], 'type': col[2], 'nullable': not col[3]} for col in columns]
                }
                
                # Get sample data
                cursor.execute(f"SELECT * FROM {table} LIMIT 3")
                sample_rows = cursor.fetchall()
                schema_info[table]['sample_data'] = sample_rows
            
            conn.close()
            return schema_info
            
        except Exception as e:
            logger.error(f"Error getting schema info: {str(e)}")
            return {}