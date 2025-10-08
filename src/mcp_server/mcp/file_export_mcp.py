import pandas as pd
import io
import base64
from typing import Dict, Any, List
from .base_mcp import BaseMCP

class FileExportMCP(BaseMCP):
    def process(self, query: str, parameters: Dict[str, Any] = None) -> Dict[str, Any]:
        """Process file export requests"""
        try:
            if not parameters or 'data' not in parameters:
                return {"error": "No data provided for export"}
            
            data = parameters['data']
            export_format = parameters.get('format', 'excel').lower()
            filename = parameters.get('filename', 'export')
            
            if export_format == 'excel':
                return self._create_excel(data, filename)
            elif export_format == 'csv':
                return self._create_csv(data, filename)
            else:
                return {"error": f"Unsupported format: {export_format}"}
                
        except Exception as e:
            return {"error": str(e)}
    
    def _create_excel(self, data: List[Dict], filename: str) -> Dict[str, Any]:
        """Create Excel file from data"""
        df = pd.DataFrame(data)
        
        # Create Excel file in memory
        buffer = io.BytesIO()
        with pd.ExcelWriter(buffer, engine='openpyxl') as writer:
            df.to_excel(writer, sheet_name='Data', index=False)
        
        # Encode as base64 for transfer
        excel_data = base64.b64encode(buffer.getvalue()).decode()
        
        return {
            "file_data": excel_data,
            "filename": f"{filename}.xlsx",
            "format": "excel",
            "rows": len(df),
            "columns": list(df.columns)
        }
    
    def _create_csv(self, data: List[Dict], filename: str) -> Dict[str, Any]:
        """Create CSV file from data"""
        df = pd.DataFrame(data)
        csv_data = df.to_csv(index=False)
        
        return {
            "file_data": base64.b64encode(csv_data.encode()).decode(),
            "filename": f"{filename}.csv",
            "format": "csv",
            "rows": len(df),
            "columns": list(df.columns)
        }