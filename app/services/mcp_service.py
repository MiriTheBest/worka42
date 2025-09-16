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

# Import utilities
from app.utils.params import parse_optional_int, parse_optional_bool, parse_str_list
from app.utils.logging import logger
from app.utils.response_helpers import success_response, paginated_response, log_operation_success, handle_tool_error


from app.services.workato_service import WorkatoService

# Create router for FastAPI
router = APIRouter()

# MCP app (must be a single instance used by all @app.tool decorators)
from mcp.server.fastmcp import FastMCP
app = FastMCP("workato")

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
                logger.warning("Could not load config from %s: %s", config_path, e)

        _workato_service = WorkatoService()

    return _workato_service


@app.tool(
    name="get_recipe",
    description=(
        "Get detailed information about a specific recipe by ID. "
        "For 'includes', you may pass an array (['tags']) or a string ('tags' or \"['tags']\"). "
        "Leave empty to include nothing."
    )
)
async def get_recipe(
    recipe_id: str,
    includes: Optional[Union[str, List[str]]] = None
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
        # Only 'tags' is supported by Workato for recipe includes today; extend if needed.
        validated_includes = parse_str_list(includes, "includes", allowed=["tags"], unique=True)

        workato_service = get_workato_service()
        result = workato_service.get_recipe(recipe_id, includes=validated_includes)

        log_operation_success("get recipe", f"recipe {recipe_id} (name={result.get('name')})")

        # Optional: strip large fields to keep response small
        recipe = dict(result)
        if "code" in recipe:
            recipe.pop("code", None)

        return success_response(
            data={"recipe": recipe},
            message=f"Successfully retrieved recipe {recipe_id}"
        )
    except Exception as e:
        return handle_tool_error("get recipe", e, f"recipe {recipe_id}")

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
        
        count = len(result) if isinstance(result, list) else 0
        log_operation_success("get recipe versions", f"recipe {recipe_id}", count)
        
        return success_response(
            data={
                "versions": result,
                "count": count
            },
            message=f"Successfully retrieved {count} versions for recipe {recipe_id}"
        )
    except Exception as e:
        return handle_tool_error("get recipe versions", e, f"recipe {recipe_id}")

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

        log_operation_success("get recipe health", f"recipe {recipe_id} (status={result.get('status', 'N/A')})")

        return success_response(
            data={"health_report": result},
            message=f"Successfully retrieved health report for recipe {recipe_id}"
        )
    except Exception as e:
        return handle_tool_error("get recipe health", e, f"recipe {recipe_id}")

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

        count = result.get('count', 0)
        context = f"recipe {recipe_id} (count: {count})"
        if status:
            context += f" [filtered by status: {status}]"
        log_operation_success("list recipe jobs", context)

        return success_response(
            data={"jobs": result},
            message=f"Successfully retrieved {count} jobs for recipe {recipe_id}"
        )
    except Exception as e:
        return handle_tool_error("list recipe jobs", e, f"recipe {recipe_id}")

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

        log_operation_success("get recipe job", f"job {job_handle} for recipe {recipe_id}")

        return success_response(
            data={"job": result},
            message=f"Successfully retrieved job {job_handle} for recipe {recipe_id}"
        )
    except Exception as e:
        return handle_tool_error("get recipe job", e, f"job {job_handle} for recipe {recipe_id}")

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

        log_operation_success("get lookup table row", f"row {row_id} from table {lookup_table_id}")

        return success_response(
            data={"row_data": result},
            message=f"Successfully retrieved row {row_id} from lookup table {lookup_table_id}"
        )
    except Exception as e:
        return handle_tool_error("get lookup table row", e, f"row {row_id} from table {lookup_table_id}")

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

        count = len(result.get('data', [])) if isinstance(result, dict) else len(result)
        log_operation_success("list lookup table rows", f"table {lookup_table_id}", count)

        return success_response(
            data={"rows": result},
            message=f"Successfully retrieved {count} rows from lookup table {lookup_table_id}"
        )
    except Exception as e:
        return handle_tool_error("list lookup table rows", e, f"table {lookup_table_id}")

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

        items = result.get('data', []) if isinstance(result, dict) else result
        count = len(items)
        log_operation_success("list all connectors", f"page {page}", count)

        return paginated_response(
            items=items,
            page=page,
            per_page=per_page,
            total=result.get('total') if isinstance(result, dict) else None,
            metadata={"connectors": result}
        )
    except Exception as e:
        return handle_tool_error("list all connectors", e)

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

        items = result.get('data', []) if isinstance(result, dict) else result
        count = len(items)
        log_operation_success("list data tables", f"page {page}", count)

        return paginated_response(
            items=items,
            page=page or 1,
            per_page=per_page or 100,
            total=result.get('total') if isinstance(result, dict) else None,
            metadata={"data_tables": result}
        )
    except Exception as e:
        return handle_tool_error("list data tables", e)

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

        log_operation_success("get data table", f"table {data_table_id} (name={result.get('name', 'N/A')})")

        return success_response(
            data={"data_table": result},
            message=f"Successfully retrieved data table {data_table_id}"
        )
    except Exception as e:
        return handle_tool_error("get data table", e, f"table {data_table_id}")

@app.tool(
    name="get_activity_logs",
    description="Get detailed activity audit log records with filtering and pagination. Retrieves detailed information on activities within a specific environment. You can use query parameters to filter the activity audit log by resource types, such as recipes and connections, or event types, such as creating or deleting recipes."
)
async def get_activity_logs(
    page_size: Union[str, int] = "20",
    page_after: Union[str, int] = "0",     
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
    
    Retrieves detailed information on activities within a specific environment. You can use query parameters to filter the activity audit log by resource types, such as recipes and connections, or event types, such as creating or deleting recipes.
    
    The response includes two primary elements:
    - data: An array of objects, each representing a log entry
    - total: The total number of log entries returned
    
    Each log entry contains:
    - workspace: Workspace ID, name, email, and environment
    - user: User ID, name, and email  
    - details: Additional information about the request (IP address, user agent, activity description)
    - resource: Resource involved (ID, name, type, email, email_confirmed_at)
    
    Args:
        page_size: Number of results per page (default: 20, max: 100)
        page_after: Starting point for the next set of results based on the last result of the current page
        from_time: Start of time range in ISO 8601 format (YYYY-MM-DDTHH:mm:ss.SSSZ)
        to_time: End of time range in ISO 8601 format (YYYY-MM-DDTHH:mm:ss.SSSZ)
        users_ids: Filter logs to include activities performed by specified user IDs
        include_resource_types: Filter logs to include activities related to specified resource types
        exclude_resource_types: Exclude activities related to specified resource types
        include_event_types: Filter logs to include activities of specified event types
        exclude_event_types: Exclude activities of the specified event types
        
    Note: All data centers use Pacific Daylight Time (PDT). When specifying timezone in from_time and to_time parameters, the system converts it to and displays it as PDT.
    """
    try:
        try:
            validated_page_size = parse_optional_int(page_size, "page_size", min_value=1, max_value=100)  
            validated_page_after = parse_optional_int(page_after, "page_after", min_value=0)              
        except ValueError as e:
            return handle_tool_error("get activity logs", e, "parameter validation")

        # Validate and convert list parameters using parse_str_list
        validated_include_resource_types = parse_str_list(include_resource_types, "include_resource_types", unique=True)
        validated_exclude_resource_types = parse_str_list(exclude_resource_types, "exclude_resource_types", unique=True)
        validated_include_event_types = parse_str_list(include_event_types, "include_event_types", unique=True)
        validated_exclude_event_types = parse_str_list(exclude_event_types, "exclude_event_types", unique=True)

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

        count = len(result.get('data', [])) if isinstance(result, dict) else len(result)
        log_operation_success("get activity logs", f"page_size {page_size}", count)

        return success_response(
            data={"activity_logs": result},
            message=f"Successfully retrieved {count} activity logs"
        )
    except Exception as e:
        return handle_tool_error("get activity logs", e)


@app.tool(
    name="list_tags",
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
    handles_in: Optional[Union[str, List[str]]] = None,         
    author_id_equals: Optional[Union[str, int]] = None,
    recipe_id_equals: Optional[Union[str, int]] = None,
    connection_id_equals: Optional[Union[str, int]] = None,
    only_assigned: Optional[Union[str, bool]] = None,
    sort_by: Optional[Union[str, List[str]]] = None,             
    sort_direction: Optional[Union[str, List[str]]] = None,      
    includes: Optional[Union[str, List[str]]] = None             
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
            return handle_tool_error("list tags", e, "parameter validation")

        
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

            validated_includes = parse_str_list(includes, "includes", unique=True)
        except ValueError as e:
            return handle_tool_error("list tags", e, "list parameter validation")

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
        
        # Handle both list and dict response shapes
        tag_count = (
            len(result.get('data', []))
            if isinstance(result, dict) else
            len(result) if isinstance(result, list) else
            0
        )

        log_operation_success("list tags", f"count: {tag_count}")

        return success_response(
            data={"tags": result},
            message=f"Successfully retrieved {tag_count} tags"
        )
    except Exception as e:
        return handle_tool_error("list tags", e)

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

        count = len(result) if isinstance(result, list) else 0
        log_operation_success("list environment properties", f"prefix '{prefix}'", count)

        return success_response(
            data={"properties": result},
            message=f"Successfully retrieved {count} environment properties with prefix '{prefix}'"
        )
    except Exception as e:
        return handle_tool_error("list environment properties", e, f"prefix '{prefix}'")

@app.tool(
    name="list_folders",
    description="List folders with optional parent folder filtering and pagination."
)
async def list_folders(
    parent_id: Optional[str] = None,
    page: Union[str, int] = "1",
    per_page: Union[str, int] = "100"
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
        try:
            validated_page = parse_optional_int(page, "page", min_value=1)                   
            validated_per_page = parse_optional_int(per_page, "per_page", min_value=1, max_value=100)  
        except ValueError as e:
            return handle_tool_error("list folders", e, "parameter validation")

        workato_service = get_workato_service()
        result = workato_service.list_folders(
            parent_id=parent_id,
            page=validated_page,
            per_page=validated_per_page
        )

        items = result if isinstance(result, list) else []
        count = len(items)
        context = f"page {validated_page}"
        if parent_id:
            context += f", parent folder {parent_id}"
        log_operation_success("list folders", context, count)

        return paginated_response(
            items=items,
            page=validated_page,
            per_page=validated_per_page,
            total=None,  # Workato API doesn't provide total count for folders
            metadata={"folders": result, "parent_id": parent_id}
        )
    except Exception as e:
        return handle_tool_error("list folders", e)

@app.tool(
    name="get_folder_assets",
    description="View assets in a specific folder."
)
async def get_folder_assets(
    folder_id: Optional[str] = None,  
    include_data: Optional[str] = None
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
 
        try:
            validated_folder_id = parse_optional_int(folder_id, "folder_id", min_value=1)
            validated_include_data = parse_optional_bool(include_data, "include_data")
        except ValueError as e:
            return handle_tool_error("get folder assets", e, "parameter validation")

        workato_service = get_workato_service()
        result = workato_service.get_folder_assets(
            folder_id=validated_folder_id,
            include_data=validated_include_data
        )

        count = len(result.get('data', [])) if isinstance(result, dict) else len(result)
        folder_context = validated_folder_id or 'root'
        log_operation_success("get folder assets", f"folder {folder_context}", count)

        return success_response(
            data={"assets": result},
            message=f"Successfully retrieved {count} assets for folder {folder_context}"
        )
    except Exception as e:
        return handle_tool_error("get folder assets", e)

@app.tool(
    name="list_projects",
    description="List all projects in the workspace with pagination."
)
async def list_projects(
    page: Union[str, int] = "1", 
    per_page: Union[str, int] = "100"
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
        try:
            validated_page = parse_optional_int(page, "page", min_value=1)
            validated_per_page = parse_optional_int(per_page, "per_page", min_value=1, max_value=100)
        except ValueError as e:
            return handle_tool_error("list projects", e, "parameter validation")

        workato_service = get_workato_service()
        result = workato_service.list_projects(
            page=validated_page,
            per_page=validated_per_page 
        )

        items = result if isinstance(result, list) else []
        count = len(items)
        log_operation_success("list projects", f"page {validated_page}", count)

        return paginated_response(
            items=items,
            page=validated_page,
            per_page=validated_per_page,
            total=None,  # Workato API doesn't provide total count for projects
            metadata={"projects": result}
        )
    except Exception as e:
        return handle_tool_error("list projects", e)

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

        count = len(result) if isinstance(result, list) else 0
        log_operation_success("list deployments", f"filters applied", count)

        return success_response(
            data={"deployments": result},
            message=f"Successfully retrieved {count} deployments"
        )
    except Exception as e:
        return handle_tool_error("list deployments", e)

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

        count = result.get('total', 0) if isinstance(result, dict) else len(result) if isinstance(result, list) else 0
        log_operation_success("list members", f"email filter: {email_contains or 'none'}", count)

        return success_response(
            data={"members": result},
            message=f"Successfully retrieved {count} members"
        )
    except Exception as e:
        return handle_tool_error("list members", e)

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

        count = len(result) if isinstance(result, list) else 0
        log_operation_success("list event topics", f"name filter: {name_contains or 'none'}", count)

        return success_response(
            data={"event_topics": result},
            message=f"Successfully retrieved {count} event topics"
        )
    except Exception as e:
        return handle_tool_error("list event topics", e)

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
    adapter_names_all: Optional[Union[str, List[str]]] = None,
    adapter_names_any: Optional[Union[str, List[str]]] = None,
    folder_id: Optional[str] = None,
    order: Optional[str] = None,
    running: Optional[bool] = None,
    since_id: str = "",
    stopped_after: Optional[str] = None,
    stop_cause: Optional[str] = None,
    updated_after: Optional[str] = None,
    includes: Optional[Union[str, List[str]]] = None,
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
        validated_includes = parse_str_list(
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

        # Parse size + complexity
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
            running=running,
            since_id=validated_since_id,
            stopped_after=stopped_after,
            stop_cause=stop_cause,
            updated_after=updated_after,
            includes=validated_includes,
            exclude_code=validated_exclude_code,
        )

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

        log_operation_success("get recipe version", f"version {version_id} for recipe {recipe_id}")

        return success_response(
            data={"recipe_version": result},
            message=f"Successfully retrieved version {version_id} for recipe {recipe_id}"
        )
    except Exception as e:
        return handle_tool_error("get recipe version", e, f"version {version_id} for recipe {recipe_id}")

@app.tool(
    name="list_connections",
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

        count = len(result) if isinstance(result, list) else 0
        context = f"folder {validated_folder_id}" if validated_folder_id else "all folders"
        if validated_includes:
            context += f", includes: {validated_includes}"
        log_operation_success("list connections", context, count)

        return success_response(
            data={"connections": result},
            message=f"Successfully retrieved {count} connections"
        )
    except Exception as e:
        return handle_tool_error("list connections", e)

@app.tool(
    name="list_lookup_tables",
    description="List lookup tables from Workato with optional pagination. IMPORTANT: Cursor sends primitives as strings, but may also pass numbers. Provide numeric params as numeric strings (e.g., '1') or numbers."
)
async def list_lookup_tables(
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
            validated_page = parse_optional_int(page, "page", min_value=1)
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

        count = len(result) if isinstance(result, list) else 0
        log_operation_success("list lookup tables", f"page {validated_page}", count)

        return success_response(
            data={"lookup_tables": result},
            message=f"Successfully retrieved {count} lookup tables"
        )
    except Exception as e:
        return handle_tool_error("list lookup tables", e)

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

        log_operation_success("lookup table row", f"table {lookup_table_id}")

        return success_response(
            data={"row_data": result},
            message=f"Successfully found row in lookup table {lookup_table_id}"
        )
    except Exception as e:
        return handle_tool_error("lookup table row", e, f"table {lookup_table_id}")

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
        # Validate and convert list parameters using parse_str_list
        validated_application_names = parse_str_list(application_names, "application_names", unique=True)
        
        workato_service = get_workato_service()
        result = workato_service.list_connectors(validated_application_names)

        count = len(result) if isinstance(result, list) else 0
        log_operation_success("list connectors", f"applications: {', '.join(application_names)}", count)

        return success_response(
            data={"connectors": result},
            message=f"Successfully retrieved {count} connectors"
        )
    except Exception as e:
        return handle_tool_error("list connectors", e)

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

        count = len(result) if isinstance(result, list) else 0
        log_operation_success("list custom connectors", f"title '{title}'", count)

        return success_response(
            data={"custom_connectors": result},
            message=f"Successfully retrieved {count} custom connectors with title '{title}'"
        )
    except Exception as e:
        return handle_tool_error("list custom connectors", e, f"title '{title}'")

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
    page: Union[str, int] = "1",
    per_page: Union[str, int] = "100"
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
        try:
            validated_page = parse_optional_int(page, "page", min_value=1)
            validated_per_page = parse_optional_int(per_page, "per_page", min_value=1, max_value=100)
        except ValueError as e:
            return handle_tool_error("list custom roles", e, "parameter validation")

        workato_service = get_workato_service()
        result = workato_service.list_custom_roles(
            page=validated_page,
            per_page=validated_per_page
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
    logger.info("Starting MCP server...")
    # Runs the MCP server over STDIO (what Cursor expects)
    app.run()