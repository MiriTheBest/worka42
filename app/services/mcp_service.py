"""
MCP Service for Workato API

This module provides MCP-compatible FastAPI wrappers for the WorkatoService,
exposing all Workato API methods as both MCP tools and REST endpoints.
"""

import os
import json
from typing import Dict, List, Optional, Any, Union
from fastapi import APIRouter
from datetime import datetime

# Import utilities with fallback for direct script execution
try:
    # CHANGED: import parse_str_list from params utils
    from app.utils.params import parse_optional_int, parse_optional_bool, parse_str_list
    from app.utils.logging import logger

except ImportError:
    # Fallback when running as script - create minimal implementations
    import logging, json
    logger = logging.getLogger(__name__)
    
    def parse_optional_int(value, name, min_value=None, max_value=None):
        # CHANGED: treat empty string as None (consistent with utils/params.py)
        if value is None or (isinstance(value, str) and value.strip() == ""):  # CHANGED
            return None
        try:
            result = int(value)
            if min_value is not None and result < min_value:
                raise ValueError(f"{name} must be >= {min_value}")
            if max_value is not None and result > max_value:
                raise ValueError(f"{name} must be <= {max_value}")
            return result
        except (ValueError, TypeError):
            raise ValueError(f"{name} must be a valid integer")

    def parse_optional_bool(value, name):
        if value is None:
            return None
        if isinstance(value, str) and value.strip() == "":  # CHANGED: empty string -> None
            return None
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            value = value.lower().strip()
            if value in ('true', '1', 'yes', 'on'):
                return True
            elif value in ('false', '0', 'no', 'off'):
                return False
        raise ValueError(f"{name} must be a valid boolean")

    # CHANGED: add a minimal parse_str_list fallback
    def parse_str_list(
        value,
        name: str,
        *,
        allowed: Optional[List[str]] = None,
        unique: bool = False,
        lower: bool = False,
        max_items: Optional[int] = None,
    ) -> Optional[List[str]]:
        if value is None:
            return None

        items: List[str] = []

        if isinstance(value, list):
            items = [str(v).strip() for v in value if v is not None and str(v).strip()]

        elif isinstance(value, str):
            s = value.strip()
            if not s:
                return None
            parsed = False
            if s.startswith("[") and s.endswith("]"):
                try:
                    jsonish = s if '"' in s else s.replace("'", '"')
                    arr = json.loads(jsonish)
                    if isinstance(arr, list):
                        items = [str(v).strip() for v in arr if v is not None and str(v).strip()]
                        parsed = True
                except Exception:
                    parsed = False
            if not parsed:
                items = [part.strip() for part in s.split(",") if part.strip()]

        else:
            s = str(value).strip()
            if not s:
                return None
            items = [s]

        if lower:
            items = [it.lower() for it in items]

        if max_items is not None and len(items) > max_items:
            raise ValueError(f"'{name}' may contain at most {max_items} items (got {len(items)})")

        if allowed is not None:
            allowed_set = set(allowed if not lower else (a.lower() for a in allowed))
            invalid = [it for it in items if it not in allowed_set]
            if invalid:
                raise ValueError(f"'{name}' contains invalid values: {invalid}. Allowed: {sorted(allowed_set)}")

        if unique:
            seen = set()
            deduped: List[str] = []
            for it in items:
                if it not in seen:
                    seen.add(it)
                    deduped.append(it)
            items = deduped

        return items or None


def validate_list_param(param_value, param_name: str) -> Optional[List[str]]:
    """Validate and convert list parameters to handle both string and list inputs."""
    if param_value is None:
        return None

    if isinstance(param_value, list):
        return param_value

    if isinstance(param_value, str):
        if param_value.strip() == '':
            return None
        return [item.strip() for item in param_value.split(',') if item.strip()]

    logger.warning(
        "%s parameter received unexpected type %s, expected list or string. Returning None.",
        param_name, type(param_value).__name__,
    )
    return None

    
    # Simple result cache implementation
    class ResultCache:
        _cache = {}
        
        @classmethod
        def put(cls, data):
            import uuid
            cache_id = str(uuid.uuid4())
            cls._cache[cache_id] = data
            return cache_id
        
        @classmethod
        def get(cls, cache_id):
            return cls._cache.get(cache_id)

try:
    # You don't actually use `tool` directly; you use @app.tool below.
    # Keeping this import is harmless, but not required.
    from mcp.server.fastmcp import tool  # unused
except ImportError:
    # Fallback if running only as FastAPI (not used for MCP)
    def tool(name, description):
        def decorator(func):
            return func
        return decorator

try:
    from .workato_service import WorkatoService
except ImportError:
    # Fallback for when running as script
    from workato_service import WorkatoService

# Create router for FastAPI
router = APIRouter()

# MCP app (must be a single instance used by all @app.tool decorators)
try:
    from mcp.server.fastmcp import FastMCP
    app = FastMCP("workato")
except ImportError:
    # Fallback if MCP is not available
    logger.error("MCP package not available. Please install mcp-server-fastmcp")
    # Create a mock app for development/testing
    class MockFastMCP:
        def tool(self, name, description):
            def decorator(func):
                return func
            return decorator
        def run(self):
            logger.info("Mock MCP server running (no actual MCP functionality)")
    app = MockFastMCP()

# Lazy initialization of WorkatoService
_workato_service = None

def get_workato_service():
    """Get or create WorkatoService instance with proper error handling."""
    global _workato_service

    if _workato_service is None:
        # Try to load config from mcp_config.json if environment variables are not set
        if not os.getenv('WORKATO_API_BASE_URL') or not os.getenv('WORKATO_API_TOKEN'):
            config_path = os.path.join(
                os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
                'mcp_config.json'
            )
            try:
                with open(config_path, 'r') as f:
                    config = json.load(f)
                    env_vars = config.get('mcpServers', {}).get('workato', {}).get('env', {})
                    if 'WORKATO_API_BASE_URL' in env_vars:
                        os.environ['WORKATO_API_BASE_URL'] = env_vars['WORKATO_API_BASE_URL']
                    if 'WORKATO_API_TOKEN' in env_vars:
                        os.environ['WORKATO_API_TOKEN'] = env_vars['WORKATO_API_TOKEN']
            except (FileNotFoundError, json.JSONDecodeError, KeyError) as e:
                # CHANGED: log to stderr, not stdout
                logger.warning("Could not load config from %s: %s", config_path, e)

        try:
            _workato_service = WorkatoService()
        except ValueError as e:
            # CHANGED: log to stderr, not stdout
            logger.error("Error initializing WorkatoService: %s", e)
            logger.error("Please ensure WORKATO_API_BASE_URL and WORKATO_API_TOKEN environment variables are set.")

            # Return a mock service for development/testing
            class MockWorkatoService:
                def __getattr__(self, name):
                    def mock_method(*args, **kwargs):
                        return {"error": "WorkatoService not properly configured", "method": name}
                    return mock_method
            _workato_service = MockWorkatoService()

    return _workato_service

def validate_list_param(param_value, param_name: str) -> Optional[List[str]]:
    """Validate and convert list parameters to handle both string and list inputs."""
    if param_value is None:
        return None

    # If it's already a list, return as is
    if isinstance(param_value, list):
        return param_value

    # If it's a string, try to parse it as a comma-separated list
    if isinstance(param_value, str):
        if param_value.strip() == '':
            return None
        # Split by comma and strip whitespace
        return [item.strip() for item in param_value.split(',') if item.strip()]

    # CHANGED: log warning to stderr instead of printing to stdout
    logger.warning(
        "%s parameter received unexpected type %s, expected list or string. Returning None.",
        param_name, type(param_value).__name__,
    )
    return None

@app.tool(
    name="get_recipe",
    # CHANGED: clarify formats and behavior
    description=(
        "Get detailed information about a specific recipe by ID. "
        "For 'includes', you may pass an array (['tags']) or a string ('tags' or \"['tags']\"). "
        "Leave empty to include nothing."
    )
)
async def get_recipe(
    recipe_id: str,
    includes: Optional[Union[str, List[str]]] = None  # CHANGED: accept string OR list for MCP compatibility
) -> Dict[str, Any]:
    """
    Get detailed information about a specific recipe.

    Args:
        recipe_id: The ID of the recipe to retrieve
        includes: Optional fields to include (e.g., ['tags'])

    Returns:
        Dictionary containing recipe details
    """
    try:
        # CHANGED: robust list parsing and validation; allows None, list, JSON-ish string, CSV string
        # Only 'tags' is supported by Workato for recipe includes today; extend if needed.
        validated_includes = parse_str_list(includes, "includes", allowed=["tags"], unique=True)

        workato_service = get_workato_service()
        result = workato_service.get_recipe(recipe_id, includes=validated_includes)

        logger.info("Retrieved recipe %s (name=%s)", recipe_id, result.get("name"))

        # Optional: strip large fields to keep response small
        recipe = dict(result)
        if "code" in recipe:
            recipe.pop("code", None)

        return {
            "status": "success",
            "recipe": recipe
        }
    except Exception as e:
        logger.exception("Failed to get recipe %s", recipe_id)
        return {
            "status": "error",
            "message": f"Failed to get recipe {recipe_id}: {str(e)}",
            "error": str(e)
        }

@app.tool(
    name="get_recipe_versions",
    description="Get version history for a specific recipe."
)
async def get_recipe_versions(recipe_id: str, page: Optional[int] = None, per_page: Optional[int] = None) -> Dict[str, Any]:
    """
    Get version history for a specific recipe.
    
    Args:
        recipe_id: The ID of the recipe
        page: Page number to retrieve (defaults to 1)
        per_page: Number of versions per page (defaults to 100)
        
    Returns:
        Dictionary containing recipe version history
    """
    try:
        workato_service = get_workato_service()
        result = workato_service.get_recipe_versions(recipe_id, page=page, per_page=per_page)
        
        logger.info("Retrieved versions for recipe %s", recipe_id)
        logger.info("Version count: %s", len(result) if isinstance(result, list) else 'N/A')
        
        return {
            "status": "success",
            "versions": result,
            "count": len(result) if isinstance(result, list) else 0
        }
    except Exception as e:
        logger.error("Failed to get recipe versions for %s: %s", recipe_id, str(e))
        return {
            "status": "error",
            "message": f"Failed to get recipe versions for {recipe_id}: {str(e)}",
            "error": str(e)
        }

@app.tool(
    name="get_recipe_health",
    description="Get health and optimization report for a specific recipe."
)
async def get_recipe_health(recipe_id: str) -> Dict[str, Any]:
    """
    Get health and optimization report for a specific recipe.
    
    Args:
        recipe_id: The ID of the recipe
        
    Returns:
        Dictionary containing recipe health information
    """
    try:
        workato_service = get_workato_service()
        result = workato_service.get_recipe_health(recipe_id)
        
        logger.info("Retrieved health report for recipe %s", recipe_id)
        logger.info("Health status: %s", result.get('status', 'N/A'))
        
        return {
            "status": "success",
            "health_report": result
        }
    except Exception as e:
        logger.error("Failed to get health report for recipe %s: %s", recipe_id, str(e))
        return {
            "status": "error",
            "message": f"Failed to get health report for recipe {recipe_id}: {str(e)}",
            "error": str(e)
        }

@app.tool(
    name="list_recipe_jobs",
    description="List jobs for a specific recipe with optional filtering."
)
async def list_recipe_jobs(
    recipe_id: str,
    status: Optional[str] = None,
    offset_job_id: Optional[str] = None,
    prev: Optional[bool] = None,
    rerun_only: Optional[bool] = None
) -> Dict[str, Any]:
    """
    List jobs for a specific recipe with optional filtering.
    
    Args:
        recipe_id: The ID of the recipe
        status: Filter by status ('succeeded', 'failed', or 'pending')
        offset_job_id: Job ID to use as pagination cursor
        prev: If True, returns jobs newer than offset_job_id
        rerun_only: If True, returns only rerun jobs
        
    Returns:
        Dictionary containing job list and metadata
    """
    try:
        workato_service = get_workato_service()
        result = workato_service.list_recipe_jobs(
            recipe_id, status=status, offset_job_id=offset_job_id, 
            prev=prev, rerun_only=rerun_only
        )
        
        logger.info("Retrieved jobs for recipe %s", recipe_id)
        logger.info("Job count: %s", result.get('count', 'N/A'))
        if status:
            logger.info("Filtered by status: %s", status)
        
        return {
            "status": "success",
            "jobs": result
        }
    except Exception as e:
        logger.error("Failed to list jobs for recipe %s: %s", recipe_id, str(e))
        return {
            "status": "error",
            "message": f"Failed to list jobs for recipe {recipe_id}: {str(e)}",
            "error": str(e)
        }

@app.tool(
    name="get_recipe_job",
    description="Get detailed information about a specific recipe job."
)
async def get_recipe_job(recipe_id: str, job_handle: str) -> Dict[str, Any]:
    """
    Get detailed information about a specific recipe job.
    
    Args:
        recipe_id: The ID of the recipe
        job_handle: The job handle/ID to retrieve
        
    Returns:
        Dictionary containing job metadata
    """
    try:
        workato_service = get_workato_service()
        result = workato_service.get_recipe_job(recipe_id, job_handle)
        
        # Format the output prettily
        if result and isinstance(result, dict):
            job_id = result.get('id', job_handle)
            started_at = result.get('started_at')
            completed_at = result.get('completed_at')
            status = result.get('status', 'Unknown')
            title = result.get('title', 'N/A')
            
            # Format timestamps
            started_str = "N/A"
            completed_str = "N/A"
            duration_str = "N/A"
            
            if started_at:
                try:
                    started_dt = datetime.fromisoformat(started_at.replace('Z', '+00:00'))
                    started_str = started_dt.strftime("%B %d, %Y at %H:%M:%S (UTC%z)")
                except:
                    started_str = started_at
            
            if completed_at:
                try:
                    completed_dt = datetime.fromisoformat(completed_at.replace('Z', '+00:00'))
                    completed_str = completed_dt.strftime("%B %d, %Y at %H:%M:%S (UTC%z)")
                except:
                    completed_str = completed_at
            
            # Calculate duration
            if started_at and completed_at:
                try:
                    start_dt = datetime.fromisoformat(started_at.replace('Z', '+00:00'))
                    end_dt = datetime.fromisoformat(completed_at.replace('Z', '+00:00'))
                    duration = end_dt - start_dt
                    if duration.total_seconds() < 60:
                        duration_str = f"~{int(duration.total_seconds())} seconds"
                    elif duration.total_seconds() < 3600:
                        minutes = int(duration.total_seconds() // 60)
                        seconds = int(duration.total_seconds() % 60)
                        duration_str = f"~{minutes} minutes {seconds} seconds"
                    else:
                        hours = int(duration.total_seconds() // 3600)
                        minutes = int((duration.total_seconds() % 3600) // 60)
                        duration_str = f"~{hours} hours {minutes} minutes"
                except:
                    duration_str = "N/A"
            
            # Format status with emoji
            status_emoji = "✅" if status.lower() == "success" else "❌" if status.lower() == "failed" else "⏳"
            status_display = f"{status_emoji} {status}"
            
            # Log formatted output
            logger.info("Job ID: %s", job_id)
            logger.info("Started: %s", started_str)
            logger.info("Completed: %s", completed_str)
            logger.info("Duration: %s", duration_str)
            logger.info("Status: %s", status_display)
            logger.info("Title: %s", title)
        
        logger.info("Retrieved job %s for recipe %s", job_handle, recipe_id)
        
        return {
            "status": "success",
            "job": result
        }
    except Exception as e:
        logger.error("Failed to get job %s for recipe %s: %s", job_handle, recipe_id, str(e))
        return {
            "status": "error",
            "message": f"Failed to get job {job_handle} for recipe {recipe_id}: {str(e)}",
            "error": str(e)
        }

@app.tool(
    name="get_lookup_table_row",
    description="Get a specific row in a lookup table by row ID."
)
async def get_lookup_table_row(lookup_table_id: str, row_id: str) -> Dict[str, Any]:
    """
    Get a specific row in a lookup table by row ID.
    
    Args:
        lookup_table_id: The ID of the lookup table
        row_id: The ID of the specific row to retrieve
        
    Returns:
        Dictionary containing the row data
    """
    try:
        workato_service = get_workato_service()
        result = workato_service.get_lookup_table_row(lookup_table_id, row_id)
        
        logger.info("Retrieved row %s from lookup table %s", row_id, lookup_table_id)
        
        return {
            "status": "success",
            "row_data": result
        }
    except Exception as e:
        logger.error("Failed to get row %s from table %s: %s", row_id, lookup_table_id, str(e))
        return {
            "status": "error",
            "message": f"Failed to get row {row_id} from table {lookup_table_id}: {str(e)}",
            "error": str(e)
        }

@app.tool(
    name="list_lookup_table_rows",
    description="List all rows in a lookup table with pagination."
)
async def list_lookup_table_rows(lookup_table_id: str, limit: int = 100, offset: int = 0) -> Dict[str, Any]:
    """
    List all rows in a lookup table with pagination.
    
    Args:
        lookup_table_id: The ID of the lookup table
        limit: Maximum number of rows to return (default: 100)
        offset: Number of rows to skip (default: 0)
        
    Returns:
        Dictionary containing row list and metadata
    """
    try:
        workato_service = get_workato_service()
        result = workato_service.list_lookup_table_rows(lookup_table_id, limit=limit, offset=offset)
        
        logger.info("Retrieved rows from lookup table %s", lookup_table_id)
        logger.info("Row count: %s", len(result.get('data', [])) if isinstance(result, dict) else len(result))
        
        return {
            "status": "success",
            "rows": result
        }
    except Exception as e:
        logger.error("Failed to list rows from table %s: %s", lookup_table_id, str(e))
        return {
            "status": "error",
            "message": f"Failed to list rows from table {lookup_table_id}: {str(e)}",
            "error": str(e)
        }

@app.tool(
    name="list_all_connectors",
    description="List all connectors (standard and platform) from Workato workspace."
)
async def list_all_connectors(page: int = 1, per_page: int = 100) -> Dict[str, Any]:
    """
    List all connectors from Workato workspace with pagination.
    
    Args:
        page: Page number to retrieve (default: 1)
        per_page: Number of connectors per page (default: 100)
        
    Returns:
        Dictionary containing connector list and pagination metadata
    """
    try:
        workato_service = get_workato_service()
        result = workato_service.list_all_connectors(page=page, per_page=per_page)
        
        logger.info("Retrieved connectors list")
        logger.info("Connector count: %s", len(result.get('data', [])) if isinstance(result, dict) else len(result))
        
        return {
            "status": "success",
            "connectors": result
        }
    except Exception as e:
        logger.error("Failed to list connectors: %s", str(e))
        return {
            "status": "error",
            "message": f"Failed to list connectors: {str(e)}",
            "error": str(e)
        }

@app.tool(
    name="list_data_tables",
    description="List all data tables in the workspace with pagination."
)
async def list_data_tables(page: Optional[int] = None, per_page: Optional[int] = None) -> Dict[str, Any]:
    """
    List all data tables in the workspace with pagination.
    
    Args:
        page: Page number to fetch (optional)
        per_page: Page size, max 100 (optional)
        
    Returns:
        Dictionary containing data table list and metadata
    """
    try:
        workato_service = get_workato_service()
        result = workato_service.list_data_tables(page=page, per_page=per_page)
        
        logger.info("Retrieved data tables list")
        logger.info("Table count: %s", len(result.get('data', [])) if isinstance(result, dict) else len(result))
        
        return {
            "status": "success",
            "data_tables": result
        }
    except Exception as e:
        logger.error("Failed to list data tables: %s", str(e))
        return {
            "status": "error",
            "message": f"Failed to list data tables: {str(e)}",
            "error": str(e)
        }

@app.tool(
    name="get_data_table",
    description="Get data table details by ID."
)
async def get_data_table(data_table_id: str) -> Dict[str, Any]:
    """
    Get data table details by ID.
    
    Args:
        data_table_id: The ID of the data table to retrieve
        
    Returns:
        Dictionary containing data table details
    """
    try:
        workato_service = get_workato_service()
        result = workato_service.get_data_table(data_table_id)
        
        logger.info("Retrieved data table %s", data_table_id)
        logger.info("Table name: %s", result.get('name', 'N/A'))
        
        return {
            "status": "success",
            "data_table": result
        }
    except Exception as e:
        logger.error("Failed to get data table %s: %s", data_table_id, str(e))
        return {
            "status": "error",
            "message": f"Failed to get data table {data_table_id}: {str(e)}",
            "error": str(e)
        }

@app.tool(
    name="get_activity_logs",
    description="Get detailed activity audit log records with filtering and pagination."
)
async def get_activity_logs(
    page_size: Union[str, int] = "20",     # CHANGED: accept str or int
    page_after: Union[str, int] = "0",    # CHANGED: accept str or int
    from_time: Optional[str] = None,
    to_time: Optional[str] = None,
    users_ids: Optional[List[int]] = None,
    include_resource_types: Optional[List[str]] = None,
    exclude_resource_types: Optional[List[str]] = None,
    include_event_types: Optional[List[str]] = None,
    exclude_event_types: Optional[List[str]] = None
) -> Dict[str, Any]:
    """
    Get detailed activity audit log records with filtering and pagination.
    """
    try:
        # CHANGED: parse numeric parameters with shared helper
        try:
            validated_page_size = parse_optional_int(page_size, "page_size", min_value=1, max_value=100)  # CHANGED
            validated_page_after = parse_optional_int(page_after, "page_after", min_value=0)              # CHANGED
        except ValueError as e:
            logger.error("Invalid pagination parameters: %s", e)
            return {
                "status": "error",
                "message": f"Invalid parameters: {e}",
                "error": str(e)
            }

        # Validate and convert list parameters (kept as-is)
        validated_include_resource_types = validate_list_param(include_resource_types, "include_resource_types")
        validated_exclude_resource_types = validate_list_param(exclude_resource_types, "exclude_resource_types")
        validated_include_event_types = validate_list_param(include_event_types, "include_event_types")
        validated_exclude_event_types = validate_list_param(exclude_event_types, "exclude_event_types")

        workato_service = get_workato_service()
        result = workato_service.get_activity_logs(
            page_size=validated_page_size,
            page_after=validated_page_after,
            from_time=from_time,
            to_time=to_time,
            users_ids=users_ids,
            include_resource_types=validated_include_resource_types,
            exclude_resource_types=validated_exclude_resource_types,
            include_event_types=validated_include_event_types,
            exclude_event_types=validated_exclude_event_types
        )
        
        logger.info("Retrieved activity logs")
        logger.info("Log count: %s", len(result.get('data', [])) if isinstance(result, dict) else len(result))
        
        return {
            "status": "success",
            "activity_logs": result
        }
    except Exception as e:
        logger.error("Failed to get activity logs: %s", str(e))
        return {
            "status": "error",
            "message": f"Failed to get activity logs: {str(e)}",
            "error": str(e)
        }


@app.tool(
    name="list_tags",
    # CHANGED: clarify accepted formats for list params
    description=(
        "List tags with filtering, sorting, and pagination options. "
        "List params (handles_in, sort_by, sort_direction, includes) may be arrays "
        "like ['name'] or strings like \"['name']\" or 'name,name2'."
    )
)
async def list_tags(
    page: Union[str, int] = "1",
    per_page: Union[str, int] = "100",
    title_or_description_contains: Optional[str] = None,
    # CHANGED: accept string OR list so MCP schema allows both
    handles_in: Optional[Union[str, List[str]]] = None,          # CHANGED
    author_id_equals: Optional[Union[str, int]] = None,
    recipe_id_equals: Optional[Union[str, int]] = None,
    connection_id_equals: Optional[Union[str, int]] = None,
    only_assigned: Optional[Union[str, bool]] = None,
    # CHANGED: accept string OR list for sort fields and directions
    sort_by: Optional[Union[str, List[str]]] = None,             # CHANGED
    sort_direction: Optional[Union[str, List[str]]] = None,      # CHANGED
    includes: Optional[Union[str, List[str]]] = None             # CHANGED
) -> Dict[str, Any]:
    """
    List tags with filtering, sorting, and pagination options.
    """
    try:
        # Normalize empty string filters to None
        if isinstance(title_or_description_contains, str) and title_or_description_contains.strip() == "":
            title_or_description_contains = None

        # Parse numeric/bool parameters
        try:
            validated_page = parse_optional_int(page, "page", min_value=1)
            validated_per_page = parse_optional_int(per_page, "per_page", min_value=1, max_value=100)
            validated_author_id = parse_optional_int(author_id_equals, "author_id_equals", min_value=1)
            validated_recipe_id = parse_optional_int(recipe_id_equals, "recipe_id_equals", min_value=1)
            validated_connection_id = parse_optional_int(connection_id_equals, "connection_id_equals", min_value=1)
            validated_only_assigned = parse_optional_bool(only_assigned, "only_assigned")
        except ValueError as e:
            logger.error("Invalid parameters: %s", e)
            return {
                "status": "error",
                "message": f"Invalid parameters: {e}",
                "error": str(e)
            }

        # CHANGED: robust parsing for list params using parse_str_list
        try:
            # handles_in: no strict allowed list; dedupe to keep query small
            validated_handles_in = parse_str_list(handles_in, "handles_in", unique=True)

            # sort_by: leave allowed=None unless you have a documented set of fields
            validated_sort_by = parse_str_list(sort_by, "sort_by", unique=True, lower=True)

            # sort_direction: enforce allowed values asc|desc, lower-cased, unique
            validated_sort_direction = parse_str_list(
                sort_direction,
                "sort_direction",
                allowed=["asc", "desc"],
                unique=True,
                lower=True,
                max_items=2  # at most 2 directions if multi-field sort is supported
            )

            # includes: allow flexible inputs; if you know the allowed set, add it here
            validated_includes = parse_str_list(includes, "includes", unique=True)
        except ValueError as e:
            logger.error("Invalid list parameter: %s", e)
            return {
                "status": "error",
                "message": f"Invalid list parameter: {e}",
                "error": str(e)
            }

        workato_service = get_workato_service()
        result = workato_service.list_tags(
            page=validated_page,
            per_page=validated_per_page,
            title_or_description_contains=title_or_description_contains,
            handles_in=validated_handles_in,
            author_id_equals=validated_author_id,
            recipe_id_equals=validated_recipe_id,
            connection_id_equals=validated_connection_id,
            only_assigned=validated_only_assigned,
            sort_by=validated_sort_by,
            sort_direction=validated_sort_direction,
            includes=validated_includes
        )
        
        logger.info("Retrieved tags list")
        # Handle both list and dict response shapes
        tag_count = (
            len(result.get('data', []))
            if isinstance(result, dict) else
            len(result) if isinstance(result, list) else
            0
        )
        logger.info("Tag count: %s", tag_count)
        
        return {
            "status": "success",
            "tags": result
        }
    except Exception as e:
        logger.error("Failed to list tags: %s", str(e))
        return {
            "status": "error",
            "message": f"Failed to list tags: {str(e)}",
            "error": str(e)
        }

@app.tool(
    name="list_environment_properties",
    description="List environment properties that match a specific prefix."
)
async def list_environment_properties(prefix: str) -> Dict[str, Any]:
    """
    List environment properties that match a specific prefix.
    
    Args:
        prefix: The prefix to filter properties by (e.g., "salesforce_sync.")
        
    Returns:
        Dictionary containing environment properties
    """
    try:
        workato_service = get_workato_service()
        result = workato_service.list_environment_properties(prefix)
        
        logger.info("Retrieved environment properties with prefix '%s'", prefix)
        logger.info("Property count: %s", len(result) if isinstance(result, list) else 'N/A')
        
        return {
            "status": "success",
            "properties": result
        }
    except Exception as e:
        logger.error("Failed to list environment properties: %s", str(e))
        return {
            "status": "error",
            "message": f"Failed to list environment properties: {str(e)}",
            "error": str(e)
        }

@app.tool(
    name="list_folders",
    description="List folders with optional parent folder filtering and pagination."
)
async def list_folders(
    parent_id: Optional[str] = None,
    page: Union[str, int] = "1",        # CHANGED: accept str or int
    per_page: Union[str, int] = "100"   # CHANGED: accept str or int
) -> Dict[str, Any]:
    """
    List folders with optional parent folder filtering and pagination.
    
    Args:
        parent_id: Parent folder ID to list subfolders from (defaults to root)
        page: Page number to retrieve (defaults to 1)
        per_page: Number of folders per page (defaults to 100)
        
    Returns:
        Dictionary containing folder list and metadata
    """
    try:
        # CHANGED: parse pagination with shared helper
        try:
            validated_page = parse_optional_int(page, "page", min_value=1)                   # CHANGED
            validated_per_page = parse_optional_int(per_page, "per_page", min_value=1, max_value=100)  # CHANGED
        except ValueError as e:
            logger.error("Invalid parameters: %s", e)
            return {
                "status": "error",
                "message": f"Invalid parameters: {e}",
                "error": str(e)
            }

        workato_service = get_workato_service()
        result = workato_service.list_folders(
            parent_id=parent_id,
            page=validated_page,           # CHANGED
            per_page=validated_per_page    # CHANGED
        )
        
        logger.info("Retrieved folders list")
        logger.info("Folder count: %s", len(result) if isinstance(result, list) else 'N/A')
        if parent_id:
            logger.info("Parent folder: %s", parent_id)
        
        return {
            "status": "success",
            "folders": result
        }
    except Exception as e:
        logger.error("Failed to list folders: %s", str(e))
        return {
            "status": "error",
            "message": f"Failed to list folders: {str(e)}",
            "error": str(e)
        }

@app.tool(
    name="get_folder_assets",
    description="View assets in a specific folder."
)
async def get_folder_assets(
    folder_id: Optional[str] = None,       # CHANGED: accept string (or None) for MCP schema
    include_data: Optional[str] = None     # CHANGED: accept string (or None) for MCP schema
) -> Dict[str, Any]:
    """
    View assets in a specific folder.
    
    Args:
        folder_id: The ID of the folder (defaults to root folder)
        include_data: If True, includes data from the assets list
        
    Returns:
        Dictionary containing the folder's assets
    """
    try:
        # CHANGED: parse using shared helpers (convert to int/bool for service)
        try:
            validated_folder_id = parse_optional_int(folder_id, "folder_id", min_value=1)   # CHANGED
            validated_include_data = parse_optional_bool(include_data, "include_data")      # CHANGED
        except ValueError as e:
            logger.error("Invalid parameters: %s", e)
            return {
                "status": "error",
                "message": f"Invalid parameters: {e}",
                "error": str(e)
            }

        workato_service = get_workato_service()
        result = workato_service.get_folder_assets(
            folder_id=validated_folder_id,          # CHANGED: pass parsed int (or None)
            include_data=validated_include_data     # CHANGED: pass parsed bool (or None)
        )
        
        logger.info("Retrieved assets for folder %s", validated_folder_id or 'root')
        logger.info("Asset count: %s", len(result.get('data', [])) if isinstance(result, dict) else len(result))
        
        return {
            "status": "success",
            "assets": result
        }
    except Exception as e:
        logger.error("Failed to get folder assets: %s", str(e))
        return {
            "status": "error",
            "message": f"Failed to get folder assets: {str(e)}",
            "error": str(e)
        }

@app.tool(
    name="list_projects",
    description="List all projects in the workspace with pagination."
)
async def list_projects(
    page: Union[str, int] = "1",        # CHANGED: accept str or int; default to "1"
    per_page: Union[str, int] = "100"   # CHANGED: accept str or int; default to "100"
) -> Dict[str, Any]:
    """
    List all projects in the workspace with pagination.
    
    Args:
        page: Page number to retrieve (defaults to 1)
        per_page: Number of projects per page (defaults to 100)
        
    Returns:
        Dictionary containing project list and metadata
    """
    try:
        # CHANGED: parse pagination params using shared helper
        try:
            validated_page = parse_optional_int(page, "page", min_value=1)                     # CHANGED
            validated_per_page = parse_optional_int(per_page, "per_page", min_value=1, max_value=100)  # CHANGED
        except ValueError as e:
            logger.error("Invalid pagination parameters: %s", e)
            return {
                "status": "error",
                "message": f"Invalid parameters: {e}",
                "error": str(e)
            }

        workato_service = get_workato_service()
        result = workato_service.list_projects(
            page=validated_page,            # CHANGED: pass parsed ints
            per_page=validated_per_page     # CHANGED: pass parsed ints
        )
        
        logger.info("Retrieved projects list")
        logger.info("Project count: %s", len(result) if isinstance(result, list) else 'N/A')
        
        return {
            "status": "success",
            "projects": result
        }
    except Exception as e:
        logger.error("Failed to list projects: %s", str(e))
        return {
            "status": "error",
            "message": f"Failed to list projects: {str(e)}",
            "error": str(e)
        }

@app.tool(
    name="list_deployments",
    description="List deployments with optional filtering options."
)
async def list_deployments(
    project_id: Optional[str] = None,
    folder_id: Optional[str] = None,
    environment_type: Optional[str] = None,
    state: Optional[str] = None,
    from_time: Optional[str] = None,
    to_time: Optional[str] = None
) -> Dict[str, Any]:
    """
    List deployments with optional filtering options.
    
    Args:
        project_id: Filter by project ID
        folder_id: Filter by folder ID
        environment_type: Filter by environment ('sandbox', 'test', 'prod')
        state: Filter by deployment state ('pending', 'success', 'failed')
        from_time: Filter for deployments created after this timestamp
        to_time: Filter for deployments created before this timestamp
        
    Returns:
        Dictionary containing deployment list and metadata
    """
    try:
        workato_service = get_workato_service()
        result = workato_service.list_deployments(
            project_id=project_id, folder_id=folder_id, environment_type=environment_type,
            state=state, from_time=from_time, to_time=to_time
        )
        
        logger.info("Retrieved deployments list")
        logger.info("Deployment count: %s", len(result) if isinstance(result, list) else 'N/A')
        
        return {
            "status": "success",
            "deployments": result
        }
    except Exception as e:
        logger.error("Failed to list deployments: %s", str(e))
        return {
            "status": "error",
            "message": f"Failed to list deployments: {str(e)}",
            "error": str(e)
        }

@app.tool(
    name="list_members",
    description="List all users (collaborators) in the workspace."
)
async def list_members(email_contains: Optional[str] = None) -> Dict[str, Any]:
    """
    List all users (collaborators) in the workspace.
    
    Args:
        email_contains: Optional filter for collaborators whose email contains this value
        
    Returns:
        Dictionary containing member list and total count
    """
    try:
        workato_service = get_workato_service()
        result = workato_service.list_members(email_contains=email_contains)
        
        logger.info("Retrieved members list")
        logger.info("Member count: %s", result.get('total', 'N/A'))
        
        return {
            "status": "success",
            "members": result
        }
    except Exception as e:
        logger.error("Failed to list members: %s", str(e))
        return {
            "status": "error",
            "message": f"Failed to list members: {str(e)}",
            "error": str(e)
        }

@app.tool(
    name="list_event_topics",
    description="List event topics with optional filtering and sorting."
)
async def list_event_topics(
    name_contains: Optional[str] = None,
    sort_by: Optional[str] = None,
    include_schema: Optional[bool] = None
) -> Dict[str, Any]:
    """ 
    List event topics with optional filtering and sorting.
    
    Args:
        name_contains: Filter topics by name (supports partial matching)
        sort_by: Sort results by 'activity', 'name', or 'id'
        include_schema: Boolean to include schema in response
        
    Returns:
        Dictionary containing event topic list and metadata
    """
    try:

        # Optional: normalize/validate sort_by to allowed values
        if sort_by is not None:
            sort_by_clean = sort_by.strip().lower()
            allowed_sort = {"activity", "name", "id"}
            if sort_by_clean not in allowed_sort:
                return {
                    "status": "error",
                    "message": f"Invalid sort_by: {sort_by!r}. Allowed: {sorted(allowed_sort)}",
                    "error": "invalid_sort_by",
                }
            sort_by = sort_by_clean  # normalize

        workato_service = get_workato_service()
        result = workato_service.list_event_topics(
            name_contains=name_contains,
            sort_by=sort_by,
            include_schema=include_schema
        )
        
        logger.info("Retrieved event topics list")
        logger.info("Topic count: %s", len(result) if isinstance(result, list) else 'N/A')
        
        return {
            "status": "success",
            "event_topics": result
        }
    except Exception as e:
        logger.error("Failed to list event topics: %s", str(e))
        return {
            "status": "error",
            "message": f"Failed to list event topics: {str(e)}",
            "error": str(e)
        }

# NEW: Shared helper functions for data management
def estimate_data_size(data: Dict[str, Any]) -> int:
    """Estimate data size in bytes"""
    import json
    return len(json.dumps(data, separators=(',', ':')).encode('utf-8'))

def parse_size_limit(size_str: str) -> int:
    """Parse size limit string (e.g., '2MB', '1GB') to bytes"""
    size_str = size_str.upper().strip()
    if size_str.endswith('KB'):
        return int(float(size_str[:-2]) * 1024)
    elif size_str.endswith('MB'):
        return int(float(size_str[:-2]) * 1024 * 1024)
    elif size_str.endswith('GB'):
        return int(float(size_str[:-2]) * 1024 * 1024 * 1024)
    else:
        return int(size_str) if size_str.isdigit() else 1024 * 1024  # Default 1MB

def truncate_large_fields(recipe: Dict[str, Any], complexity: str = "simple") -> Dict[str, Any]:
    """Truncate large fields based on complexity level to prevent memory issues"""
    truncated = recipe.copy()
    
    if complexity == "simple":
        # Keep only essential fields
        essential_fields = ['id', 'name', 'running', 'folder_id', 'status', 'created_at']
        truncated = {k: v for k, v in truncated.items() if k in essential_fields}
    elif complexity == "standard":
        # Keep standard fields, truncate large ones
        if 'code' in truncated:
            truncated['code'] = f"[TRUNCATED - Code size: {len(str(truncated['code']))} chars]"
        if 'steps' in truncated and len(truncated['steps']) > 10:
            truncated['steps'] = truncated['steps'][:10] + [{"note": f"... and {len(truncated['steps'])-10} more steps"}]
    else:  # detailed
        # Keep all fields but truncate extremely large ones
        if 'code' in truncated and len(str(truncated['code'])) > 10000:
            truncated['code'] = f"[TRUNCATED - Original size: {len(str(truncated['code']))} chars]"
        if 'steps' in truncated and len(truncated['steps']) > 50:
            truncated['steps'] = truncated['steps'][:50] + [{"note": f"... and {len(truncated['steps'])-50} more steps"}]
    
    return truncated

def summarize(items: List[Dict[str, Any]], limit: int = 20, complexity: str = "simple") -> str:
    """Create a text summary of recipe items for display in chat"""
    if not items:
        return "No recipes found."
    
    lines = []
    total = len(items)
    lines.append(f"Recipe Summary ({total} recipes)")
    lines.append("")
    
    for i, r in enumerate(items[:limit], 1):
        rid = r.get("id", "N/A")
        name = r.get("name", "N/A")
        running_flag = "[RUNNING]" if r.get("running") else "[STOPPED]"
        folder = r.get("folder_id", "N/A")
        status = r.get("status", "N/A")
        created_at = r.get("created_at", "N/A")
        
        lines.append(f"{i:2d}. {running_flag} {rid}: {name}")
        lines.append(f"     Folder: {folder} | Status: {status} | Created: {created_at}")
    
    if total > limit:
        lines.append(f"\n... and {total - limit} more recipes")
    
    lines.append(f"\nTip: Use 'get_recipe' with recipe ID for detailed information")
    
    return "\n".join(lines)

@app.tool(
    name="list_recipes",
    # CHANGED: clarify accepted formats for list params
    description=(
        "List recipes from Workato with optional filtering and pagination. "
        "IMPORTANT: Cursor sends primitives as strings. Provide numeric params as numeric strings (e.g., '1'). "
        "For list params (includes, adapter_names_*), you may pass arrays (['tags']) or strings "
        "like \"['tags']\" or 'tags,a,b'. WARNING: Large datasets are automatically truncated to prevent failures."
    )
)
async def list_recipes(
    page: str = "1",
    per_page: str = "10",
    adapter_names_all: Optional[Union[str, List[str]]] = None,  # CHANGED: allow str or list
    adapter_names_any: Optional[Union[str, List[str]]] = None,
    folder_id: Optional[str] = None,
    order: Optional[str] = None,
    running: Optional[bool] = None,
    since_id: str = "",
    stopped_after: Optional[str] = None,
    stop_cause: Optional[str] = None,
    updated_after: Optional[str] = None,
    # CHANGED: accept string OR list so MCP schema allows both
    includes: Optional[Union[str, List[str]]] = None,  # CHANGED
    exclude_code: str = "true",
    as_text: str = "true",
    max_data_size: str = "2MB",
    complexity: str = "simple"
) -> Any:
    try:
        # Normalize empty strings so numeric parsers don't choke
        if isinstance(since_id, str) and since_id.strip() == "":
            since_id = None

        # Validate list parameters
        validated_adapter_names_all = parse_str_list(adapter_names_all, "adapter_names_all", unique=True)
        validated_adapter_names_any = parse_str_list(adapter_names_any, "adapter_names_any", unique=True)
        # CHANGED: robust parse + validation for includes
        validated_includes = parse_str_list(  # CHANGED
            includes,
            "includes",
            allowed=["tags"],   # extend if Workato adds other includeable fields
            unique=True
        )

        # Parse numerics
        try:
            validated_page = parse_optional_int(page, "page", min_value=1)
            validated_per_page = parse_optional_int(per_page, "per_page", min_value=1, max_value=100)
            validated_since_id = parse_optional_int(since_id, "since_id", min_value=1)
        except ValueError as e:
            logger.error("Invalid parameters: %s", e)
            return {
                "status": "error",
                "message": f"Invalid parameters: {e}",
                "error": str(e)
            }

        # Parse flags
        validated_exclude_code = parse_optional_bool(exclude_code, "exclude_code") or True
        validated_as_text = parse_optional_bool(as_text, "as_text") or True
        # If running arrives as string in your client, consider switching signature to `running: str = ""`
        # and parsing here with parse_optional_bool.

        # Parse size + complexity (unchanged)
        max_size_bytes = parse_size_limit(max_data_size)
        if complexity not in ["simple", "standard", "detailed"]:
            complexity = "simple"

        workato_service = get_workato_service()
        result = workato_service.list_recipes(
            page=validated_page,
            per_page=validated_per_page,
            adapter_names_all=validated_adapter_names_all,
            adapter_names_any=validated_adapter_names_any,
            folder_id=folder_id,
            order=order,
            running=running,  # or a parsed bool if you change type
            since_id=validated_since_id,
            stopped_after=stopped_after,
            stop_cause=stop_cause,
            updated_after=updated_after,
            includes=validated_includes,  # CHANGED: always a clean List[str] or None
            exclude_code=validated_exclude_code,
        )

        # ... rest of your function unchanged ...
        items = result.get("items") if isinstance(result, dict) else result
        if not isinstance(items, list):
            logger.warning("Unexpected result shape from workato_service.list_recipes: %s", type(result))
            items = []

        processed_items = []
        total_original_size = 0
        total_processed_size = 0
        
        for item in items:
            processed_item = truncate_large_fields(item, complexity)
            processed_items.append(processed_item)
            original_size = estimate_data_size(item)
            processed_size = estimate_data_size(processed_item)
            total_original_size += original_size
            total_processed_size += processed_size
        
        logger.info(
            "Data processing: original=%s bytes, processed=%s bytes, complexity=%s",
            total_original_size, total_processed_size, complexity
        )
        
        if total_processed_size > max_size_bytes:
            logger.warning(
                "Processed data size %s exceeds limit %s, truncating further", 
                total_processed_size, max_size_bytes
            )
            processed_items = [truncate_large_fields(item, "simple") for item in processed_items[:5]]
            logger.info("Further truncated to %s items with simple complexity", len(processed_items))

        if validated_as_text:
            return summarize(processed_items, limit=20, complexity=complexity)
        else:
            return {
                "status": "success",
                "recipes": {
                    "items": processed_items,
                    "metadata": result.get("metadata", {})
                },
                "summary": {
                    "count": len(processed_items),
                    "total_available": len(items),
                    "page": validated_page,
                    "per_page": validated_per_page,
                    "exclude_code": validated_exclude_code,
                    "complexity": complexity,
                    "data_size_bytes": total_processed_size,
                    "original_size_bytes": total_original_size,
                    "size_reduction_percent": round((1 - total_processed_size / total_original_size) * 100, 1) if total_original_size > 0 else 0
                },
            }
    except Exception as e:
        logger.exception("Failed to list recipes")
        return {
            "status": "error",
            "message": f"Failed to list recipes: {str(e)}",
            "error": str(e)
        }

# NEW: Lightweight summary endpoint for better performance
# @app.tool(
#     name="list_recipes_summary",
#     description="Get lightweight recipe summary only - fast and prevents data overload. Returns minimal data for quick overview."
# )
# async def list_recipes_summary(
#     page: str = "1",
#     per_page: str = "20",  # Larger page size for summary since data is minimal
#     folder_id: Optional[str] = None,
#     running: Optional[bool] = None
# ) -> str:
#     """
#     Get lightweight recipe summary - optimized for performance and prevents data overload.
#     Returns only essential fields: id, name, running status, folder, and status.
#     """
#     try:
#         # Parse parameters
#         try:
#             validated_page = parse_optional_int(page, "page", min_value=1)
#             validated_per_page = parse_optional_int(per_page, "per_page", min_value=1, max_value=50)
#         except ValueError as e:
#             return f"Invalid parameters: {e}"

#         workato_service = get_workato_service()
#         result = workato_service.list_recipes(
#             page=validated_page,
#             per_page=validated_per_page,
#             folder_id=folder_id,
#             running=running,
#             exclude_code=True,  # Always exclude code for summary
#             includes=None  # No additional includes for summary
#         )

#         items = result.get("items") if isinstance(result, dict) else result
#         if not isinstance(items, list):
#             items = []

#         # Create lightweight summary
#         lines = []
#         total = len(items)
#         lines.append(f"📋 Recipe Summary (Page {validated_page}, {validated_per_page} per page)")
#         lines.append(f"Found {total} recipes")
#         lines.append("")
        
#         for i, r in enumerate(items[:20], 1):  # Show up to 20
#             rid = r.get("id")
#             name = r.get("name", "N/A")
#             running_flag = "🟢" if r.get("running") else "🔴"
#             folder = r.get("folder_id", "N/A")
#             status = r.get("status", "N/A")
#             lines.append(f"{i:2d}. {running_flag} {rid}: {name}")
#             lines.append(f"     📁 Folder: {folder} | 📊 Status: {status}")
        
#         if total > 20:
#             lines.append(f"\n... and {total - 20} more recipes")
        
#         lines.append(f"\n💡 Use 'list_recipes' for detailed information or 'get_recipe' for specific recipe details")
        
#         return "\n".join(lines)

#     except Exception as e:
#         logger.exception("Failed to get recipe summary")
#         return f"Failed to get recipe summary: {str(e)}"

# NEW: Progressive loading endpoint for large datasets
@app.tool(
    name="list_recipes_progressive",
    description="Load recipes in small, manageable chunks to prevent data overload. Use for large datasets."
)
async def list_recipes_progressive(
    page: str = "1",
    chunk_size: str = "5",  # Very small chunks
    complexity: str = "simple",
    folder_id: Optional[str] = None
) -> Dict[str, Any]:
    """
    Progressive loading approach for large datasets:
    1. Load recipes in small chunks to prevent memory issues
    2. Return metadata for pagination
    3. Allow client to request specific chunks
    """
    try:
        # Parse parameters
        try:
            validated_page = parse_optional_int(page, "page", min_value=1)
            validated_chunk_size = parse_optional_int(chunk_size, "chunk_size", min_value=1, max_value=10)
        except ValueError as e:
            return {
                "status": "error",
                "message": f"Invalid parameters: {e}",
                "error": str(e)
            }

        if complexity not in ["simple", "standard", "detailed"]:
            complexity = "simple"

        workato_service = get_workato_service()
        result = workato_service.list_recipes(
            page=validated_page,
            per_page=validated_chunk_size,
            folder_id=folder_id,
            exclude_code=True,
            includes=None
        )

        items = result.get("items") if isinstance(result, dict) else result
        if not isinstance(items, list):
            items = []

        # Process chunk with specified complexity
        processed_items = []
        for item in items:
            processed_item = truncate_large_fields(item, complexity)
            processed_items.append(processed_item)

        # Estimate total available (this is approximate)
        total_available = result.get("total", len(items) * 2)  # Rough estimate
        
        return {
            "status": "success",
            "chunk": {
                "items": processed_items,
                "page": validated_page,
                "chunk_size": validated_chunk_size,
                "complexity": complexity
            },
            "pagination": {
                "current_page": validated_page,
                "chunk_size": validated_chunk_size,
                "estimated_total": total_available,
                "has_more": len(items) == validated_chunk_size
            },
            "recommendations": {
                "next_page": validated_page + 1 if len(items) == validated_chunk_size else None,
                "suggested_chunk_size": "5" if complexity == "detailed" else "10",
                "complexity_notes": {
                    "simple": "Minimal data, fastest performance",
                    "standard": "Moderate data, balanced performance", 
                    "detailed": "Full data, slower performance"
                }
            }
        }

    except Exception as e:
        logger.exception("Failed to load recipe chunk")
        return {
            "status": "error",
            "message": f"Failed to load recipe chunk: {str(e)}",
            "error": str(e)
        }

@app.tool(
    name="get_recipe_version",
    description="Get detailed information about a specific recipe version."
)
async def get_recipe_version(recipe_id: str, version_id: str) -> Dict[str, Any]:
    """
    Get detailed information about a specific recipe version.
    
    Args:
        recipe_id: The ID of the recipe
        version_id: The ID of the specific recipe version to retrieve
        
    Returns:
        Dictionary containing the details of the recipe version
    """
    try:
        workato_service = get_workato_service()
        result = workato_service.get_recipe_version(recipe_id, version_id)
        
        logger.info("Retrieved version %s for recipe %s", version_id, recipe_id)
        logger.info("Version details: %s", result.get('name', 'N/A'))
        
        return {
            "status": "success",
            "recipe_version": result
        }
    except Exception as e:
        logger.error("Failed to get recipe version %s for recipe %s: %s", version_id, recipe_id, str(e))
        return {
            "status": "error",
            "message": f"Failed to get recipe version {version_id} for recipe {recipe_id}: {str(e)}",
            "error": str(e)
        }

@app.tool(
    name="list_connections",
    # CHANGED: make it explicit what formats are accepted
    description=(
        "List all connections from Workato workspace with optional filtering. "
        "For 'includes', you may pass an array (['tags'] or []), a JSON string like '[\"tags\"]', "
        "a Python-literal string like \"['tags']\", or a comma-separated string 'tags'."
    )
)
async def list_connections(
    folder_id: Optional[str] = None,                 # keep as str to satisfy Cursor
    parent_id: Optional[str] = None,                 # keep as str to satisfy Cursor
    external_id: Optional[str] = None,
    include_runtime_connections: Optional[str] = None,  # keep as str; parse to bool
    # CHANGED: allow string OR array so MCP schema accepts what the client sends
    includes: Optional[Union[str, List[str]]] = None
) -> Dict[str, Any]:
    """
    List all connections from the Workato workspace with optional filtering.
    """
    try:
        # Debug: log the raw includes type received from MCP
        try:
            logger.debug("list_connections: raw includes type: %s", type(includes).__name__)
        except Exception:
            pass

        # Normalize empty strings to None so parsers don't error on ""
        if isinstance(folder_id, str) and folder_id.strip() == "":
            folder_id = None
        if isinstance(parent_id, str) and parent_id.strip() == "":
            parent_id = None
        if isinstance(include_runtime_connections, str) and include_runtime_connections.strip() == "":
            include_runtime_connections = None
        if isinstance(includes, str) and includes.strip() == "":
            includes = None

        # Parse inputs to the types WorkatoService expects
        try:
            validated_folder_id = parse_optional_int(folder_id, "folder_id", min_value=1)
            validated_parent_id = parse_optional_int(parent_id, "parent_id", min_value=1)
            validated_include_runtime = parse_optional_bool(include_runtime_connections, "include_runtime_connections")

            # CHANGED: robustly parse includes from string or list and enforce allowed values
            validated_includes = parse_str_list(
                includes,
                "includes",
                allowed=["tags"],  # extend this list if Workato adds more include fields
                unique=True
            )

        except ValueError as e:
            logger.error("Invalid parameters: %s", e)
            return {
                "status": "error",
                "message": f"Invalid parameters: {e}",
                "error": str(e),
            }

        workato_service = get_workato_service()
        result = workato_service.list_connections(
            folder_id=validated_folder_id,
            parent_id=validated_parent_id,
            external_id=external_id,
            include_runtime_connections=validated_include_runtime,
            includes=validated_includes  # List[str] or None
        )
        
        logger.info("Retrieved connections list")
        logger.info("Connection count: %s", len(result) if isinstance(result, list) else 'N/A')
        if validated_folder_id:
            logger.info("Filtered by folder: %s", validated_folder_id)
        if validated_includes:
            logger.info("Includes: %s", validated_includes)

        return {
            "status": "success",
            "connections": result
        }
    except Exception as e:
        logger.error("Failed to list connections: %s", str(e))
        return {
            "status": "error",
            "message": f"Failed to list connections: {str(e)}",
            "error": str(e)
        }

@app.tool(
    name="list_lookup_tables",
    description="List lookup tables from Workato with optional pagination. IMPORTANT: Cursor sends primitives as strings, but may also pass numbers. Provide numeric params as numeric strings (e.g., '1') or numbers."
)
async def list_lookup_tables(
    # CHANGED: accept both str and int to satisfy clients that pass either
    page: Union[str, int] = "1",
    per_page: Union[str, int] = "100",
) -> Dict[str, Any]:
    """
    List lookup tables from Workato with optional pagination.

    Args:
        page: Page number (string or int). Defaults to "1"
        per_page: Number of tables per page (string or int). Defaults to "100"

    Returns:
        Dictionary containing lookup table list and metadata
    """
    try:
        # Parse numeric parameters with validation
        try:
            # parse_optional_int already supports str|int|None
            validated_page = parse_optional_int(page, "page", min_value=1)           # unchanged logic
            validated_per_page = parse_optional_int(per_page, "per_page", min_value=1, max_value=100)
        except ValueError as e:
            logger.error("Invalid parameters: %s", e)
            return {
                "status": "error",
                "message": f"Invalid parameters: {e}",
                "error": str(e)
            }

        workato_service = get_workato_service()
        result = workato_service.list_lookup_tables(
            page=validated_page,
            per_page=validated_per_page
        )

        logger.info("Retrieved lookup tables list (count=%s)", len(result) if isinstance(result, list) else "N/A")

        return {
            "status": "success",
            "lookup_tables": result
        }
    except Exception as e:
        logger.exception("Failed to list lookup tables")
        return {
            "status": "error",
            "message": f"Failed to list lookup tables: {str(e)}",
            "error": str(e)
        }

@app.tool(
    name="lookup_table_row",
    description="Look up a row in a lookup table using search criteria."
)
async def lookup_table_row(lookup_table_id: str, lookup_criteria: Dict[str, str]) -> Dict[str, Any]:
    """
    Look up a row in a lookup table using search criteria.
    
    Args:
        lookup_table_id: The ID of the lookup table
        lookup_criteria: Dictionary of column names and values to search by
        
    Returns:
        Dictionary containing the matching row data
    """
    try:
        workato_service = get_workato_service()
        result = workato_service.lookup_table_row(lookup_table_id, lookup_criteria)
        
        logger.info("Found row in lookup table %s", lookup_table_id)
        logger.info("Search criteria: %s", lookup_criteria)
        
        return {
            "status": "success",
            "row_data": result
        }
    except Exception as e:
        logger.error("Failed to lookup row in table %s: %s", lookup_table_id, str(e))
        return {
            "status": "error",
            "message": f"Failed to lookup row in table {lookup_table_id}: {str(e)}",
            "error": str(e)
        }

@app.tool(
    name="list_connectors",
    description="List metadata for specific connectors by application names. IMPORTANT: For 'application_names' parameter, pass as array like ['google_drive', 'service_now']."
)
async def list_connectors(application_names: List[str]) -> Dict[str, Any]:
    """
    List metadata for specific connectors by application names.
    
    Args:
        application_names: List of connector identifiers (e.g., ["google_drive", "service_now"])
        
    Returns:
        Dictionary containing the metadata for the requested connectors
    """
    try:
        # Validate and convert list parameters
        validated_application_names = validate_list_param(application_names, "application_names")
        
        workato_service = get_workato_service()
        result = workato_service.list_connectors(validated_application_names)
        
        logger.info("Retrieved connectors metadata")
        logger.info("Connectors requested: %s", ', '.join(application_names))
        
        return {
            "status": "success",
            "connectors": result
        }
    except Exception as e:
        logger.error("Failed to list connectors: %s", str(e))
        return {
            "status": "error",
            "message": f"Failed to list connectors: {str(e)}",
            "error": str(e)
        }

@app.tool(
    name="list_custom_connectors",
    description="Get custom connectors from the Workato platform by title."
)
async def list_custom_connectors(title: str) -> Dict[str, Any]:
    """
    Get custom connectors from the Workato platform by title.
    
    Args:
        title: The title to search for custom connectors
        
    Returns:
        Dictionary containing custom connector list and metadata
    """
    try:
        workato_service = get_workato_service()
        result = workato_service.list_custom_connectors(title)
        
        logger.info("Retrieved custom connectors with title '%s'", title)
        logger.info("Custom connector count: %s", len(result) if isinstance(result, list) else 'N/A')
        
        return {
            "status": "success",
            "custom_connectors": result
        }
    except Exception as e:
        logger.error("Failed to list custom connectors: %s", str(e))
        return {
            "status": "error",
            "message": f"Failed to list custom connectors: {str(e)}",
            "error": str(e)
        }

@app.tool(
    name="list_project_properties",
    description="List project-level properties that match a specific project ID and prefix."
)
async def list_project_properties(prefix: str, project_id: str) -> Dict[str, Any]:
    """
    List project-level properties that match a specific project ID and prefix.
    
    Args:
        prefix: The prefix to filter properties by (e.g., "salesforce_sync.")
        project_id: The project ID to filter properties by
        
    Returns:
        Dictionary containing the project properties
    """
    try:
        workato_service = get_workato_service()
        result = workato_service.list_project_properties(prefix, project_id)
        
        logger.info("Retrieved project properties with prefix '%s' for project %s", prefix, project_id)
        logger.info("Property count: %s", len(result) if isinstance(result, list) else 'N/A')
        
        return {
            "status": "success",
            "project_properties": result
        }
    except Exception as e:
        logger.error("Failed to list project properties: %s", str(e))
        return {
            "status": "error",
            "message": f"Failed to list project properties: {str(e)}",
            "error": str(e)
        }

@app.tool(
    name="get_project_build",
    description="Get project build details by build ID."
)
async def get_project_build(build_id: str) -> Dict[str, Any]:
    """
    Get project build details by build ID.
    
    Args:
        build_id: The unique ID of the project build to retrieve
        
    Returns:
        Dictionary containing project build details
    """
    try:
        workato_service = get_workato_service()
        result = workato_service.get_project_build(build_id)
        
        logger.info("Retrieved project build %s", build_id)
        logger.info("Build details: %s", result.get('name', 'N/A'))
        
        return {
            "status": "success",
            "project_build": result
        }
    except Exception as e:
        logger.error("Failed to get project build %s: %s", build_id, str(e))
        return {
            "status": "error",
            "message": f"Failed to get project build {build_id}: {str(e)}",
            "error": str(e)
        }

@app.tool(
    name="get_deployment",
    description="Get deployment details by deployment ID."
)
async def get_deployment(deployment_id: str) -> Dict[str, Any]:
    """
    Get deployment details by deployment ID.
    
    Args:
        deployment_id: The unique ID of the deployment to retrieve
        
    Returns:
        Dictionary containing deployment details
    """
    try:
        workato_service = get_workato_service()
        result = workato_service.get_deployment(deployment_id)
        
        logger.info("Retrieved deployment %s", deployment_id)
        logger.info("Deployment details: %s", result.get('name', 'N/A'))
        
        return {
            "status": "success",
            "deployment": result
        }
    except Exception as e:
        logger.error("Failed to get deployment %s: %s", deployment_id, str(e))
        return {
            "status": "error",
            "message": f"Failed to get deployment {deployment_id}: {str(e)}",
            "error": str(e)
        }

@app.tool(
    name="list_eligible_reviewers",
    description="List eligible reviewers for a specific deployment."
)
async def list_eligible_reviewers(deployment_id: str) -> Dict[str, Any]:
    """
    List eligible reviewers for a specific deployment.
    
    Args:
        deployment_id: The unique identifier of the deployment
        
    Returns:
        Dictionary containing eligible reviewer list and metadata
    """
    try:
        workato_service = get_workato_service()
        result = workato_service.list_eligible_reviewers(deployment_id)
        
        logger.info("Retrieved eligible reviewers for deployment %s", deployment_id)
        logger.info("Reviewer count: %s", len(result) if isinstance(result, list) else 'N/A')
        
        return {
            "status": "success",
            "eligible_reviewers": result
        }
    except Exception as e:
        logger.error("Failed to list eligible reviewers for deployment %s: %s", deployment_id, str(e))
        return {
            "status": "error",
            "message": f"Failed to list eligible reviewers for deployment {deployment_id}: {str(e)}",
            "error": str(e)
        }

@app.tool(
    name="list_custom_roles",
    description="List all custom roles in the workspace with pagination."
)
async def list_custom_roles(
    page: Union[str, int] = "1",        # CHANGED: accept str or int; default to "1"
    per_page: Union[str, int] = "100"   # CHANGED: accept str or int; default to "100"
) -> Dict[str, Any]:
    """
    List all custom roles in the workspace with pagination.
    
    Args:
        page: Page number to retrieve (defaults to 1)
        per_page: Number of roles per page (defaults to 100)
        
    Returns:
        Dictionary containing custom role list and metadata
    """
    try:
        # CHANGED: parse pagination params using shared helper
        try:
            validated_page = parse_optional_int(page, "page", min_value=1)                      # CHANGED
            validated_per_page = parse_optional_int(per_page, "per_page", min_value=1, max_value=100)  # CHANGED
        except ValueError as e:
            logger.error("Invalid pagination parameters: %s", e)
            return {
                "status": "error",
                "message": f"Invalid parameters: {e}",
                "error": str(e)
            }

        workato_service = get_workato_service()
        result = workato_service.list_custom_roles(
            page=validated_page,            # CHANGED: pass parsed ints
            per_page=validated_per_page     # CHANGED: pass parsed ints
        )
        
        logger.info("Retrieved custom roles list")
        logger.info("Role count: %s", len(result) if isinstance(result, list) else 'N/A')
        
        return {
            "status": "success",
            "custom_roles": result
        }
    except Exception as e:
        logger.error("Failed to list custom roles: %s", str(e))
        return {
            "status": "error",
            "message": f"Failed to list custom roles: {str(e)}",
            "error": str(e)
        }

@app.tool(
    name="get_member_details",
    description="Get details about a specific workspace member."
)
async def get_member_details(member_id: str) -> Dict[str, Any]:
    """
    Get details about a specific workspace member.
    
    Args:
        member_id: The ID of the member to retrieve details for
        
    Returns:
        Dictionary containing member details
    """
    try:
        workato_service = get_workato_service()
        result = workato_service.get_member_details(member_id)
        
        logger.info("Retrieved member details for %s", member_id)
        logger.info("Member name: %s", result.get('name', 'N/A'))
        
        return {
            "status": "success",
            "member_details": result
        }
    except Exception as e:
        logger.error("Failed to get member details for %s: %s", member_id, str(e))
        return {
            "status": "error",
            "message": f"Failed to get member details for {member_id}: {str(e)}",
            "error": str(e)
        }

@app.tool(
    name="get_member_privileges",
    description="Get role and privileges for a specific workspace member."
)
async def get_member_privileges(member_id: str) -> Dict[str, Any]:
    """
    Get role and privileges for a specific workspace member.
    
    Args:
        member_id: The ID of the member to get privileges for
        
    Returns:
        Dictionary containing member role and privileges
    """
    try:
        workato_service = get_workato_service()
        result = workato_service.get_member_privileges(member_id)
        
        logger.info("Retrieved privileges for member %s", member_id)
        logger.info("Privileges: %s", result.get('role', 'N/A'))
        
        return {
            "status": "success",
            "member_privileges": result
        }
    except Exception as e:
        logger.error("Failed to get privileges for member %s: %s", member_id, str(e))
        return {
            "status": "error",
            "message": f"Failed to get privileges for member {member_id}: {str(e)}",
            "error": str(e)
        }

@app.tool(
    name="get_workato_user_info",
    description="Get information about the authenticated Workato user."
)
async def get_workato_user_info() -> Dict[str, Any]:
    """
    Get information about the authenticated Workato user.
    
    Returns:
        Dictionary containing user information
    """
    try:
        workato_service = get_workato_service()
        result = workato_service.get_user_info()
        
        logger.info("Retrieved authenticated user info")
        logger.info("User name: %s", result.get('name', 'N/A'))
        logger.info("Email: %s", result.get('email', 'N/A'))
        
        return {
            "status": "success",
            "user_info": result
        }
    except Exception as e:
        logger.error("Failed to get user info: %s", str(e))
        return {
            "status": "error",
            "message": f"Failed to get user info: {str(e)}",
            "error": str(e)
        }

@app.tool(
    name="get_export_manifest",
    description="Get export manifest details by manifest ID."
)
async def get_export_manifest(manifest_id: str) -> Dict[str, Any]:
    """
    Get export manifest details by manifest ID.
    
    Args:
        manifest_id: The ID of the export manifest to retrieve
        
    Returns:
        Dictionary containing export manifest details
    """
    try:
        workato_service = get_workato_service()
        result = workato_service.get_export_manifest(manifest_id)
        
        logger.info("Retrieved export manifest %s", manifest_id)
        logger.info("Manifest details: %s", result.get('name', 'N/A'))
        
        return {
            "status": "success",
            "export_manifest": result
        }
    except Exception as e:
        logger.error("Failed to get export manifest %s: %s", manifest_id, str(e))
        return {
            "status": "error",
            "message": f"Failed to get export manifest {manifest_id}: {str(e)}",
            "error": str(e)
        }

@app.tool(
    name="get_event_topic",
    description="Get specific event topic details by topic ID."
)
async def get_event_topic(topic_id: str) -> Dict[str, Any]:
    """
    Get specific event topic details by topic ID.
    
    Args:
        topic_id: The unique ID of the event topic to retrieve
        
    Returns:
        Dictionary containing the details of the event topic
    """
    try:
        workato_service = get_workato_service()
        result = workato_service.get_event_topic(topic_id)
        
        logger.info("Retrieved event topic %s", topic_id)
        logger.info("Topic details: %s", result.get('name', 'N/A'))
        
        return {
            "status": "success",
            "event_topic": result
        }
    except Exception as e:
        logger.error("Failed to get event topic %s: %s", topic_id, str(e))
        return {
            "status": "error",
            "message": f"Failed to get event topic {topic_id}: {str(e)}",
            "error": str(e)
        }

@app.tool(
    name="get_package",
    description="Get package details by package ID."
)
async def get_package(package_id: str) -> Dict[str, Any]:
    """
    Get package details by package ID.
    
    Args:
        package_id: The ID of the package to retrieve
        
    Returns:
        Dictionary containing package details
    """
    try:
        workato_service = get_workato_service()
        result = workato_service.get_package(package_id)
        
        logger.info("Retrieved package %s", package_id)
        logger.info("Package details: %s", result.get('name', 'N/A'))
        
        return {
            "status": "success",
            "package": result
        }
    except Exception as e:
        logger.error("Failed to get package %s: %s", package_id, str(e))
        return {
            "status": "error",
            "message": f"Failed to get package {package_id}: {str(e)}",
            "error": str(e)
        }

if __name__ == "__main__":
    # CHANGED: do not print to stdout. If you want a startup message, log to stderr.
    logger.info("Starting MCP server...")
    # Runs the MCP server over STDIO (what Cursor expects)
    app.run()