"""Google Maps/Places Node for location-based queries."""

import asyncio
import re
from typing import Dict, List, Any, Optional
import aiohttp

from app.core.config import get_settings
from app.utils.logger import setup_logger

logger = setup_logger(__name__)
settings = get_settings()


class MapsNode:
    """Google Maps/Places integration node."""
    
    def __init__(self):
        self.api_key = settings.GOOGLE_MAPS_API_KEY
        self.base_url = "https://maps.googleapis.com/maps/api"
        self.rate_limiter = None
        self.is_initialized = False
    
    async def initialize(self):
        """Initialize the Maps node."""
        try:
            logger.info("Initializing Maps node...")
            
            # Basic validation
            if not self.api_key or self.api_key == "":
                logger.error("Google Maps API key not configured. Please set GOOGLE_MAPS_API_KEY in your environment.")
                self.api_key = None
            
            self.is_initialized = True
            logger.info("Maps node initialization completed")
            
        except Exception as e:
            logger.error(f"Failed to initialize Maps node: {str(e)}", exc_info=True)
            raise
    
    def _extract_location_info(self, query: str) -> Dict[str, Any]:
        """Extract location and search type from query."""
        query_lower = query.lower()
        
        # Extract search terms
        location_keywords = ['near', 'nearby', 'around', 'within', 'at', 'in']
        business_types = ['hospital', 'restaurant', 'store', 'pharmacy', 'bank', 'school', 'hotel', 'gas station','cafe']
        
        # Find business type
        business_type = None
        for btype in business_types:
            if btype in query_lower:
                business_type = btype
                break
        
        # Extract location/address
        location = None
        
        # Check if there's a property code in the query
        import re
        property_code_match = re.search(r'\b[pP]-?\d+\b', query)
        if property_code_match:
            # If there's a property code, we expect the SQL context to provide the address
            # For now, mark that we found a property reference
            location = f"property {property_code_match.group()}"
        else:
            # Look for location keywords
            for keyword in location_keywords:
                if keyword in query_lower:
                    # Try to extract what comes after the location keyword
                    parts = query_lower.split(keyword)
                    if len(parts) > 1:
                        location_part = parts[1].strip()
                        # Remove distance qualifiers
                        location_part = re.sub(r'\b\d+\s*(km|miles?|meters?|blocks?)\b', '', location_part).strip()
                        # Remove common words that aren't location-specific
                        location_part = re.sub(r'\b(for|the|a|an|this|that)\b', '', location_part).strip()
                        if location_part:
                            location = location_part
                    break
        
        # Extract distance
        distance = None
        distance_match = re.search(r'(\d+)\s*(km|miles?|meters?|blocks?)', query_lower)
        if distance_match:
            distance = {
                'value': int(distance_match.group(1)),
                'unit': distance_match.group(2)
            }
        
        return {
            'business_type': business_type,
            'location': location,
            'distance': distance,
            'original_query': query,
            'has_property_reference': bool(property_code_match)
        }
    
    async def _search_places(self, search_info: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Search for places using Google Places API."""
        if not self.api_key:
            logger.error("Google Maps API key not configured")
            return []
        
        try:
            # Prepare search parameters
            query = search_info.get('original_query', '')
            location = search_info.get('location', '')
            business_type = search_info.get('business_type', '')
            
            # Build search query
            search_query = f"{business_type} near {location}" if business_type and location else query
            
            params = {
                'query': search_query,
                'key': self.api_key,
                'type': 'establishment'
            }
            
            # Add location bias if we have coordinates or a specific location
            if location:
                # For simplicity, we'll use text search. In production, you might want to
                # geocode the location first to get lat/lng for more precise results
                pass
            
            async with aiohttp.ClientSession() as session:
                url = f"{self.base_url}/place/textsearch/json"
                
                async with session.get(url, params=params) as response:
                    if response.status != 200:
                        logger.error(f"Google Places API error: {response.status}")
                        return []
                    
                    data = await response.json()
                    
                    if data.get('status') != 'OK':
                        logger.warning(f"Google Places API status: {data.get('status')}")
                        return []
                    
                    # Process results
                    results = []
                    for place in data.get('results', [])[:5]:  # Limit to top 5 results
                        result = {
                            'name': place.get('name', 'Unknown'),
                            'address': place.get('formatted_address', 'Address not available'),
                            'rating': place.get('rating', 0),
                            'place_id': place.get('place_id', ''),
                            'business_status': place.get('business_status', 'UNKNOWN'),
                            'price_level': place.get('price_level'),
                            'types': place.get('types', [])
                        }
                        
                        # Calculate distance if we have geometry
                        geometry = place.get('geometry', {})
                        if geometry.get('location'):
                            # You could implement distance calculation here
                            result['distance'] = 'Distance not calculated'
                        
                        results.append(result)
                    
                    return results
            
        except Exception as e:
            logger.error(f"Error in Google Places search: {str(e)}", exc_info=True)
            return []
    
    async def _get_place_details(self, place_id: str) -> Dict[str, Any]:
        """Get detailed information for a specific place."""
        if not self.api_key:
            return {}
        
        try:
            params = {
                'place_id': place_id,
                'key': self.api_key,
                'fields': 'name,formatted_address,formatted_phone_number,website,rating,opening_hours,reviews'
            }
            
            async with aiohttp.ClientSession() as session:
                url = f"{self.base_url}/place/details/json"
                
                async with session.get(url, params=params) as response:
                    if response.status == 200:
                        data = await response.json()
                        if data.get('status') == 'OK':
                            return data.get('result', {})
            
            return {}
            
        except Exception as e:
            logger.error(f"Error getting place details: {str(e)}")
            return {}
    
    async def process_async(self, input_data: Dict[str, Any]) -> Dict[str, Any]:
        """Process location-based query asynchronously."""
        try:
            query = input_data.get('query', '')
            meta = input_data.get('meta', {})
            context = input_data.get('context', {})
            
            if not query:
                return {
                    'places': [],
                    'error': 'No query provided'
                }
            
            # Check if we have property context from SQL results
            sql_result = context.get('sql_result', {})
            property_address = context.get('property_address', '')
            property_data = context.get('property_data', {})
            
            # If we have SQL result with property data, extract the address
            if sql_result and sql_result.get('data'):
                for prop in sql_result['data']:
                    if prop.get('property_code') and prop.get('address'):
                        property_data = prop
                        property_address = prop['address']
                        logger.info(f"Maps node found property {prop['property_code']} with address: {property_address}")
                        break
            
            # Log the context we received
            if property_address:
                logger.info(f"Maps node received property context: {property_data.get('property_code', 'Unknown')} at {property_address}")
            else:
                logger.info(f"Maps node did not receive property context. SQL result: {bool(sql_result)}, Context keys: {list(context.keys())}")
            
            # Extract location information from query
            search_info = self._extract_location_info(query)
            logger.info(f"Extracted search info: {search_info}")
            
            # If we have property address from context, use it to enhance the search
            if property_address:
                if search_info.get('has_property_reference') or not search_info.get('location'):
                    # Replace property reference with actual address or provide missing location
                    search_info['location'] = property_address
                    search_info['enhanced_with_property_address'] = True
                    logger.info(f"Enhanced search with property address: {property_address}")
                elif 'property' in search_info.get('location', '').lower():
                    # Replace property reference with actual address
                    search_info['location'] = property_address
                    search_info['enhanced_with_property_address'] = True
                    logger.info(f"Replaced property reference with address: {property_address}")
            elif search_info.get('has_property_reference'):
                # We have a property reference but no address context - this is an issue
                logger.warning(f"Property reference found in query but no property address available in context")
                logger.warning(f"Available context keys: {list(context.keys())}")
                if sql_result:
                    logger.warning(f"SQL result structure: {sql_result.keys() if isinstance(sql_result, dict) else type(sql_result)}")
            
            # Search for places
            places = await self._search_places(search_info)
            
            # Enhance with additional details if needed
            enhanced_places = []
            for place in places[:3]:  # Limit detailed lookups
                enhanced_place = place.copy()
                
                # Get additional details if we have a place_id and real API
                if place.get('place_id') and self.api_key:
                    details = await self._get_place_details(place['place_id'])
                    enhanced_place.update(details)
                
                enhanced_places.append(enhanced_place)
            
            result = {
                'places': enhanced_places,
                'search_info': search_info,
                'total_found': len(places),
                'query': query,
                'property_context': {
                    'used_property_address': bool(property_address),
                    'property_code': property_data.get('property_code', ''),
                    'property_address': property_address
                } if property_address else None
            }
    
            
            
            logger.info(f"Found {len(enhanced_places)} places for query")
            return result
            
        except Exception as e:
            logger.error(f"Error in Maps process_async: {str(e)}", exc_info=True)
            return {
                'places': [],
                'error': str(e)
            }
    
    def process(self, input_data: Dict[str, Any]) -> Dict[str, Any]:
        """Synchronous wrapper for process_async."""
        return asyncio.run(self.process_async(input_data))