import folium
import base64
import io
from typing import Dict, Any, List
from .base_mcp import BaseMCP

class MapVisualizationMCP(BaseMCP):
    def process(self, query: str, parameters: Dict[str, Any] = None) -> Dict[str, Any]:
        """Process map visualization requests"""
        try:
            if not parameters or 'locations' not in parameters:
                return {"error": "No location data provided"}
            
            locations = parameters['locations']
            map_type = parameters.get('type', 'observation_map')
            
            if map_type == 'observation_map':
                return self._create_observation_map(locations, parameters)
            else:
                return {"error": f"Unsupported map type: {map_type}"}
                
        except Exception as e:
            return {"error": str(e)}
    
    def _create_observation_map(self, locations: List[Dict], parameters: Dict[str, Any]) -> Dict[str, Any]:
        """Create map with observation points"""
        if not locations:
            return {"error": "No locations provided"}
        
        # Calculate center point
        lats = [loc.get('latitude', 0) for loc in locations if 'latitude' in loc]
        lons = [loc.get('longitude', 0) for loc in locations if 'longitude' in loc]
        
        if not lats or not lons:
            return {"error": "No valid coordinates found"}
        
        center_lat = sum(lats) / len(lats)
        center_lon = sum(lons) / len(lons)
        
        # Create map
        m = folium.Map(location=[center_lat, center_lon], zoom_start=8)
        
        # Add markers
        for i, loc in enumerate(locations):
            if 'latitude' in loc and 'longitude' in loc:
                popup_text = f"Station: {loc.get('station', 'Unknown')}<br>"
                popup_text += f"Observation: {loc.get('observation', 'N/A')}<br>"
                popup_text += f"Depth: {loc.get('depth', 'N/A')}m"
                
                folium.Marker(
                    [loc['latitude'], loc['longitude']],
                    popup=popup_text,
                    tooltip=f"Point {i+1}"
                ).add_to(m)
        
        # Convert to HTML
        map_html = m._repr_html_()
        
        return {
            "map_html": map_html,
            "center": [center_lat, center_lon],
            "points_count": len([loc for loc in locations if 'latitude' in loc and 'longitude' in loc]),
            "bounds": {
                "north": max(lats),
                "south": min(lats),
                "east": max(lons),
                "west": min(lons)
            }
        }