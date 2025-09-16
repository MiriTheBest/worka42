"""
Response formatting utilities for MCP tools.

This module provides standardized response formatting functions to reduce
code duplication across MCP tool functions.
"""

from typing import Dict, Any, Optional, List
from datetime import datetime, timezone


def success_response(data: Any, message: Optional[str] = None, metadata: Optional[Dict[str, Any]] = None, timestamp: Optional[str] = None) -> Dict[str, Any]:
    """
    Create a standardized success response.
    
    Args:
        data: The main data payload
        message: Optional success message
        metadata: Optional metadata dictionary
        timestamp: Optional timestamp (if None, uses current UTC time)
        
    Returns:
        Standardized success response dictionary
    """
    response = {
        "status": "success",
        "data": data,
        "timestamp": timestamp or datetime.now(timezone.utc).isoformat()
    }
    
    if message:
        response["message"] = message
        
    if metadata:
        response["metadata"] = metadata
        
    return response


def error_response(message: str, error: Optional[str] = None, details: Optional[Dict[str, Any]] = None, timestamp: Optional[str] = None) -> Dict[str, Any]:
    """
    Create a standardized error response.
    
    Args:
        message: Human-readable error message
        error: Technical error details
        details: Optional additional error details
        timestamp: Optional timestamp (if None, uses current UTC time)
        
    Returns:
        Standardized error response dictionary
    """
    response = {
        "status": "error",
        "message": message,
        "timestamp": timestamp or datetime.now(timezone.utc).isoformat()
    }
    
    if error:
        response["error"] = error
        
    if details:
        response["details"] = details
        
    return response


def paginated_response(
    items: List[Any], 
    page: int, 
    per_page: int, 
    total: Optional[int] = None,
    metadata: Optional[Dict[str, Any]] = None,
    timestamp: Optional[str] = None
) -> Dict[str, Any]:
    """
    Create a standardized paginated response.
    
    Args:
        items: List of items for current page
        page: Current page number
        per_page: Items per page
        total: Total number of items (if known)
        metadata: Optional additional metadata
        timestamp: Optional timestamp (if None, uses current UTC time)
        
    Returns:
        Standardized paginated response dictionary
    """
    response = {
        "status": "success",
        "data": {
            "items": items,
            "pagination": {
                "page": page,
                "per_page": per_page,
                "count": len(items),
                "total": total
            }
        },
        "timestamp": timestamp or datetime.now(timezone.utc).isoformat()
    }
    
    if metadata:
        response["metadata"] = metadata
        
    return response


def log_operation_success(operation: str, context: Optional[str] = None, count: Optional[int] = None):
    """
    Standardized success logging for MCP tools.
    
    Args:
        operation: Description of the successful operation
        context: Optional additional context (e.g., resource ID)
        count: Optional count of items processed
    """
    from app.utils.logging import logger
    
    message = f"Successfully {operation}"
    if context:
        message += f" {context}"
    if count is not None:
        message += f" (count: {count})"
        
    logger.info(message)


def handle_tool_error(operation: str, error: Exception, context: Optional[str] = None) -> Dict[str, Any]:
    """
    Standardized error handling for MCP tools.
    
    Args:
        operation: Description of the operation that failed
        error: The exception that occurred
        context: Optional additional context (e.g., resource ID)
        
    Returns:
        Standardized error response
    """
    from app.utils.logging import logger
    
    error_message = f"Failed to {operation}"
    if context:
        error_message += f" {context}"
    
    logger.exception(error_message)
    
    return error_response(
        message=f"{error_message}: {str(error)}",
        error=str(error),
        details={"operation": operation, "context": context}
    )
