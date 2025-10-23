"""
WorkatoService for MCP server

This class fetches metadata from the Workato API (recipes, connections, objects, users)
using only GET endpoints. Data is used to build LLM-ready context via MCP protocol.
"""

import os
import json
import hashlib
import time
import requests
from typing import Dict, List, Optional, Any
from urllib.parse import urljoin

# Import logger with fallback
try:
    from app.utils.logging import logger
except ImportError:
    import logging
    logger = logging.getLogger(__name__)


class WorkatoService:
    """
    Service class for interacting with Workato API using only GET endpoints.
    
    This service provides methods to fetch metadata about recipes, connections, lookup tables,and users from the Workato platform.
    """
    
    def __init__(self):
        """
        Initialize the WorkatoService.
        
        Requires environment variables:
        - WORKATO_API_BASE_URL: Base URL for the Workato API
        - WORKATO_API_TOKEN: Bearer token for authentication
        """
        self.base_url = os.getenv('WORKATO_API_BASE_URL')
        self.token = os.getenv('WORKATO_API_TOKEN')
        
        if not self.base_url:
            raise ValueError("WORKATO_API_BASE_URL environment variable is required.")
        
        if not self.token:
            raise ValueError("WORKATO_API_TOKEN environment variable is required.")
        
        self.session = requests.Session()
        self.session.headers.update({
            'Authorization': f'Bearer {self.token}',
            'Content-Type': 'application/json',
            'Accept': 'application/json'
        })
        
        # Initialize cache
        from collections import OrderedDict
        self._cache = OrderedDict()
        self.cache_size = 1000  # Maximum number of cache entries
        self._cache_hits = 0
        self._cache_requests = 0
        
        # Cache TTL settings (in seconds)
        self.cache_ttl = {
            'recipes': 300,  # 5 minutes
            'recipe_details': 600,  # 10 minutes
            'connections': 1800,  # 30 minutes
            'lookup_tables': 1800,  # 30 minutes
            'tags': 3600,  # 1 hour
            'members': 3600,  # 1 hour
            'folders': 3600,  # 1 hour
            'projects': 3600,  # 1 hour
            'activity_logs': 300,  # 5 minutes
            'default': 300  # 5 minutes
        }
    
    def _make_request(self, endpoint: str, params: Optional[Dict[str, Any]] = None, json_payload: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """
        Make a GET request to the Workato API.
        
        Args:
            endpoint: API endpoint path
            params: Query parameters
            
        Returns:
            API response as dictionary
            
        Raises:
            requests.RequestException: If the request fails
        """
        url = urljoin(self.base_url, endpoint)
        logger.debug("Making request to %s", url)

        try:
            response = self.session.get(url, params=params, json=json_payload)
            response.raise_for_status()
            return response.json()
        except requests.RequestException as e:
            raise requests.RequestException(f"Workato API request failed: {e}")
    
    def _generate_cache_key(self, endpoint: str, params: Optional[Dict[str, Any]] = None, json_payload: Optional[Dict[str, Any]] = None) -> str:
        """
        Generate a unique cache key for a request.
        
        Args:
            endpoint: API endpoint path
            params: Query parameters
            json_payload: JSON payload (if any)
            
        Returns:
            Unique cache key string
        """
        # Create a deterministic string representation of the request
        key_data = {
            'endpoint': endpoint,
            'params': params or {},
            'json_payload': json_payload or {}
        }
        
        # Convert to JSON string and hash it for a shorter key
        key_string = json.dumps(key_data, sort_keys=True, separators=(',', ':'))
        return hashlib.md5(key_string.encode('utf-8')).hexdigest()
    
    def _get_cache_ttl(self, endpoint: str) -> int:
        """
        Get the appropriate TTL for an endpoint.
        
        Args:
            endpoint: API endpoint path
            
        Returns:
            TTL in seconds
        """
        # Determine endpoint type from the path
        if 'recipes' in endpoint:
            if '/recipes/' in endpoint and endpoint.count('/') >= 2:
                return self.cache_ttl['recipe_details']  # Individual recipe details
            return self.cache_ttl['recipes']  # Recipe lists
        elif 'connections' in endpoint:
            return self.cache_ttl['connections']
        elif 'lookup_tables' in endpoint:
            return self.cache_ttl['lookup_tables']
        elif 'tags' in endpoint:
            return self.cache_ttl['tags']
        elif 'members' in endpoint:
            return self.cache_ttl['members']
        elif 'folders' in endpoint:
            return self.cache_ttl['folders']
        elif 'projects' in endpoint:
            return self.cache_ttl['projects']
        elif 'activity_logs' in endpoint:
            return self.cache_ttl['activity_logs']
        else:
            return self.cache_ttl['default']
    
    def _get_from_cache(self, cache_key: str) -> Optional[Dict[str, Any]]:
        """
        Retrieve data from cache if it exists and is not expired.
        
        Args:
            cache_key: The cache key to look up
            
        Returns:
            Cached data if found and valid, None otherwise
        """
        if cache_key not in self._cache:
            return None
        
        data, timestamp, ttl = self._cache[cache_key]
        
        # Check if cache entry has expired
        if time.time() - timestamp > ttl:
            del self._cache[cache_key]
            logger.debug("Cache entry expired for key: %s", cache_key)
            return None
        
        # Move to end (LRU - Least Recently Used)
        self._cache.move_to_end(cache_key)
        logger.debug("Cache hit for key: %s", cache_key)
        return data
    
    def _put_in_cache(self, cache_key: str, data: Dict[str, Any], ttl: int) -> None:
        """
        Store data in cache with TTL.
        
        Args:
            cache_key: The cache key
            data: Data to cache
            ttl: Time to live in seconds
        """
        # Remove oldest entries if cache is full
        while len(self._cache) >= self.cache_size:
            self._cache.popitem(last=False)  # Remove oldest (first) item
        
        # Store with timestamp and TTL
        self._cache[cache_key] = (data, time.time(), ttl)
        logger.debug("Cached data for key: %s (TTL: %ds)", cache_key, ttl)
    
    def _make_cached_request(self, endpoint: str, params: Optional[Dict[str, Any]] = None, json_payload: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """
        Make a cached request to the Workato API.
        
        Args:
            endpoint: API endpoint path
            params: Query parameters
            json_payload: JSON payload (if any)
            
        Returns:
            API response as dictionary (from cache or fresh request)
        """
        # Generate cache key
        cache_key = self._generate_cache_key(endpoint, params, json_payload)
        
        # Try to get from cache first
        cached_data = self._get_from_cache(cache_key)
        if cached_data is not None:
            logger.debug("Returning cached data for endpoint: %s", endpoint)
            return cached_data
        
        # Cache miss - make fresh request
        logger.debug("Cache miss for endpoint: %s, making fresh request", endpoint)
        fresh_data = self._make_request(endpoint, params, json_payload)
        
        # Cache the fresh data
        ttl = self._get_cache_ttl(endpoint)
        self._put_in_cache(cache_key, fresh_data, ttl)
        
        return fresh_data
    
        
    #recipes
    def list_recipes( 
        self,
        page: Optional[int] = None,
        per_page: Optional[int] = None,
        adapter_names_all: Optional[List[str]] = None,
        adapter_names_any: Optional[List[str]] = None,
        folder_id: Optional[str] = None,
        order: Optional[str] = None,
        running: Optional[bool] = None,
        since_id: Optional[int] = None,
        stopped_after: Optional[str] = None,
        stop_cause: Optional[str] = None,
        updated_after: Optional[str] = None,
        includes: Optional[List[str]] = None,
        exclude_code: Optional[bool] = None
    ) -> Dict[str, Any]:
        """
        Returns a filtered and paginated list of recipes belonging to the user.

        Args:
            page: Page number to retrieve (defaults to 1).
            per_page: Number of recipes per page (defaults to 100, max 100).
            adapter_names_all: A list of adapter names; recipes must use ALL of them.
            adapter_names_any: A list of adapter names; recipes must use AT LEAST ONE of them.
            folder_id: Return only recipes in the specified folder.
            order: Ordering method ('activity' or 'default').
            running: If True, returns only running recipes.
            since_id: Retrieve recipes with IDs lower than this value.
            stopped_after: Exclude recipes stopped after this ISO 8601 timestamp.
            stop_cause: Filter by reason the recipe stopped.
            updated_after: Include recipes updated after this ISO 8601 timestamp.
            includes: A list of additional fields to include in the response (e.g., ["tags"]).
            exclude_code: If True, excludes the recipe code from the response (This can help avoid timeouts or 500 errors when recipes have complex or lengthy code).

        Returns:
            A dictionary containing the recipe list and metadata.
        """
        endpoint = "recipes"
        params = {}

        if page is not None:
            params['page'] = page
        if per_page is not None:
            params['per_page'] = per_page
        if adapter_names_all is not None:
            params['adapter_names_all'] = ",".join(adapter_names_all)
        if adapter_names_any is not None:
            params['adapter_names_any'] = ",".join(adapter_names_any)
        if folder_id is not None:
            params['folder_id'] = folder_id
        if order is not None:
            params['order'] = order
        if running is not None:
            params['running'] = str(running).lower()
        if since_id is not None:
            params['since_id'] = since_id
        if stopped_after is not None:
            params['stopped_after'] = stopped_after
        if stop_cause is not None:
            params['stop_cause'] = stop_cause
        if updated_after is not None:
            params['updated_after'] = updated_after
        if includes is not None:
            params['includes[]'] = includes
        if exclude_code is not None:
            params['exclude_code'] = str(exclude_code).lower()
            
        return self._make_cached_request(endpoint, params=params)
    
    def get_recipe(self, recipe_id: str, includes: Optional[List[str]] = None) -> Dict[str, Any]:
        """
        Gets detailed information about a specific recipe.

        Args:
            recipe_id: The ID of the recipe to retrieve.
            includes: An optional list of additional fields to include (e.g., ["tags"]).
            exclude_code: If True, excludes the recipe code from the response.
            include_code: If True, explicitly includes the recipe code in the response.

        Returns:
            A dictionary containing recipe details.
        """
        endpoint = f"recipes/{recipe_id}"
        params = {}

        if includes is not None:
            params['includes[]'] = includes
            
        return self._make_request(endpoint, params=params)
    
    def get_recipe_versions(self, recipe_id: str, page: Optional[int] = None, per_page: Optional[int] = None) -> List[Dict[str, Any]]:
        """
        Get version history for a specific recipe.

        Args:
            recipe_id: The ID of the recipe.
            page: The page number to retrieve. Defaults to 1.
            per_page: The number of versions per page. Defaults to 100.

        Returns:
            A list of recipe version objects. Note: The API documentation does not 
            provide a sample response, so the return type is assumed to be a list.
        """
        endpoint = f"recipes/{recipe_id}/versions"
        params = {}
        
        if page is not None:
            params['page'] = page
        if per_page is not None:
            params['per_page'] = per_page
            
        return self._make_request(endpoint, params=params)
    
    def get_recipe_version(self, recipe_id: str, version_id: str) -> Dict[str, Any]:
        """
        Retrieves detailed information about a specific recipe version.

        Args:
            recipe_id: The ID of the recipe.
            version_id: The ID of the specific recipe version to retrieve.

        Returns:
            A dictionary containing the details of the recipe version.
        """
        endpoint = f"recipes/{recipe_id}/versions/{version_id}"
        return self._make_request(endpoint)
    
    def get_recipe_health(self, recipe_id: str) -> Dict[str, Any]:
        """
        Retrieve the most recent optimization report for a recipe.
        
        Args:
            recipe_id: The ID of the recipe to get health information for
            
        Returns:
            Dictionary containing recipe health and optimization report
        """
        endpoint = f"recipes/{recipe_id}/health"
        return self._make_request(endpoint)
    
    def list_recipe_jobs(
        self,
        recipe_id: str,
        status: Optional[str] = None,
        offset_job_id: Optional[str] = None,
        prev: Optional[bool] = None,
        rerun_only: Optional[bool] = None
    ) -> Dict[str, Any]:
        """
        Returns aggregated and detailed job information for a specified recipe.

        Args:
            recipe_id: The ID of the recipe.
            status: Filter by status ('succeeded', 'failed', or 'pending').
            offset_job_id: The job ID to use as a pagination cursor.
            prev: If True, returns jobs newer than the offset_job_id. Defaults to False (older jobs).
            rerun_only: If True, returns only jobs that were rerun.

        Returns:
            A dictionary containing job counts and a list of job details.
        """
        endpoint = f"recipes/{recipe_id}/jobs"
        params = {}

        if status is not None:
            params['status'] = status
        if offset_job_id is not None:
            params['offset_job_id'] = offset_job_id
        if prev is not None:
            params['prev'] = str(prev).lower()
        if rerun_only is not None:
            params['rerun_only'] = str(rerun_only).lower()
            
        return self._make_request(endpoint, params=params)
    
    def get_recipe_job(self, recipe_id: str, job_handle: str) -> Dict[str, Any]:
        """
        Returns a single job's metadata.
        
        Args:
            recipe_id: The ID of the recipe
            job_handle: The job handle/ID to retrieve
            
        Returns:
            Dictionary containing job metadata
        """
        endpoint = f"recipes/{recipe_id}/jobs/{job_handle}"
        return self._make_request(endpoint)  
    
      
    #connections
    def list_connections(
        self,
        folder_id: Optional[str] = None,
        parent_id: Optional[str] = None,
        external_id: Optional[str] = None,
        include_runtime_connections: Optional[bool] = None,
        includes: Optional[List[str]] = None
    ) -> List[Dict[str, Any]]:
        """
        Returns all connections and associated data for the authenticated user.

        Args:
            folder_id: Filter connections by a specific folder ID.
            parent_id: Filter by parent connection ID.
            external_id: Filter by the external identifier of the user who owns the connection.
            include_runtime_connections: If True, all runtime user connections are also returned.
            includes: An optional list of additional fields to include (e.g., ["tags"]).

        Returns:
            A list of dictionaries, where each dictionary is a connection.
        """
        endpoint = "connections"
        params = {}

        if folder_id is not None:
            params['folder_id'] = folder_id
        if parent_id is not None:
            params['parent_id'] = parent_id
        if external_id is not None:
            params['external_id'] = external_id
        if include_runtime_connections is True:
            params['include_runtime_connections'] = "true"
        if includes is not None:
            params['includes[]'] = includes
            
        return self._make_request(endpoint, params=params)

    
    #lookup tables
    def list_lookup_tables(self, page: Optional[int] = None, per_page: Optional[int] = None) -> List[Dict[str, Any]]:
        """
        List lookup tables from the Workato platform.

        Args:
            page: The page number to retrieve. Defaults to 1.
            per_page: The number of tables per page. Defaults to 100.

        Returns:
            A list of lookup table objects. Note: The API documentation does not 
            provide a sample response, so the return type is assumed to be a list.
        """
        endpoint = "lookup_tables"
        params = {}
        
        if page is not None:
            params['page'] = page
        if per_page is not None:
            params['per_page'] = per_page
            
        return self._make_request(endpoint, params=params)
    
    def lookup_table_row(self, lookup_table_id: str, lookup_criteria: Dict[str, str]) -> Dict[str, Any]: #test after solve the row id mystery
        """
        Looks up the first row in a lookup table matching the given criteria.

        Args:
            lookup_table_id: The ID of the lookup table.
            lookup_criteria: A dictionary of column names and values to search by.
                            Example: {"code": "US"}

        Returns:
            A dictionary containing the matching row data.
        """
        endpoint = f"lookup_tables/{lookup_table_id}/lookup"
        
        # Format the lookup_criteria into the required by[<col_name>] format
        params = {f"by[{key}]": value for key, value in lookup_criteria.items()}
        
        return self._make_request(endpoint, params=params)
    
    def list_lookup_table_rows(self, lookup_table_id: str, limit: int = 100, offset: int = 0) -> Dict[str, Any]:
        """
        List all rows in a lookup table.
        
        Args:
            lookup_table_id: The ID of the lookup table
            limit: Maximum number of rows to return (default: 100)
            offset: Number of rows to skip (default: 0)
            
        Returns:
            Dictionary containing row list and metadata
        """
        endpoint = f"lookup_tables/{lookup_table_id}/rows"
        params = {
            'limit': limit,
            'offset': offset
        }
        return self._make_request(endpoint, params)
    
    def get_lookup_table_row(self, lookup_table_id: str, row_id: str) -> Dict[str, Any]:#404 Client Error: Not Found - need to check how to find row id
        """
        Get a specific row in a lookup table by row ID.
        
        Args:
            lookup_table_id: The ID of the lookup table
            row_id: The ID of the row to retrieve
            
        Returns:
            Dictionary containing the row data
        """
        endpoint = f"lookup_tables/{lookup_table_id}/rows/{row_id}"
        return self._make_request(endpoint)
    
    
    #connectors
    def list_connectors(self, application_names: List[str]) -> Dict[str, Any]: #403 Forbidden
        """
        Returns metadata for a specific list of connectors.

        Args:
            application_names: A list of connector identifiers (e.g., ["google_drive", "service_now"]).

        Returns:
            A dictionary containing the metadata for the requested connectors.
        """
        endpoint = "integrations"
        
        # Create the payload with a comma-separated string of application names.
        payload = {
            "applications": ",".join(application_names)
        }
        
        return self._make_request(endpoint, json_payload=payload)
    
    def list_custom_connectors(self, title: str) -> Dict[str, Any]: #403 Forbidden
        """
        Get custom connectors from the Workato platform.
        
        Returns:
            Dictionary containing custom connector list and metadata
        """
        endpoint = "custom_connectors/search"
        # Create the JSON payload with the connector title.
        payload = {
            "title": title
        }
            
        return self._make_request(endpoint, json_payload=payload)

    def list_all_connectors(self, page: int = 1, per_page: int = 100) -> Dict[str, Any]:
        """
        Retrieve a paginated list of all connectors (standard and platform) from a non-embedded Workato workspace.
        
        Args:
            page: Page number to retrieve (default: 1)
            per_page: Number of connectors per page (default: 100, max: as per API limits)
            
        Returns:
            Dictionary containing connector list and pagination metadata
        """
        endpoint = "integrations/all"
        params: Dict[str, Any] = {
            'page': page,
            'per_page': per_page
        }
        
        return self._make_request(endpoint, params)

    
    #data tables  
    def list_data_tables(self, page: Optional[int] = None, per_page: Optional[int] = None) -> Dict[str, Any]:#401 Unauthorized
        """
        Returns a list of all data tables in the workspace.

        Args:
            page: Optional page number to fetch.
            per_page: Optional page size (max 100).

        Returns:
            A dictionary containing a list of data tables.
        """
        endpoint = "data_tables"
        params = {}

        if page is not None:
            params['page'] = page
        if per_page is not None:
            params['per_page'] = per_page
            
        return self._make_request(endpoint, params=params)
    
    def get_data_table(self, data_table_id: str) -> Dict[str, Any]: #check what is data table
        """
        Get data table by ID.
        
        Args:
            data_table_id: The ID of the data table to retrieve
            
        Returns:
            Dictionary containing data table details
        """
        endpoint = f"data_tables/{data_table_id}"
        return self._make_request(endpoint)
    
    
    #activity logs
    def get_activity_logs(
        self,
        page_size: Optional[int] = None,
        page_after: Optional[int] = None,
        from_time: Optional[str] = None,
        to_time: Optional[str] = None,
        users_ids: Optional[List[int]] = None,
        include_resource_types: Optional[List[str]] = None,
        exclude_resource_types: Optional[List[str]] = None,
        include_event_types: Optional[List[str]] = None,
        exclude_event_types: Optional[List[str]] = None
    ) -> Dict[str, Any]:
        """
        Retrieves detailed activity audit log records with filtering and pagination.
        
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

        Returns:
            A dictionary containing activity log records and metadata.
            
        Note: All data centers use Pacific Daylight Time (PDT). When specifying timezone in from_time and to_time parameters, the system converts it to and displays it as PDT.
        """
        endpoint = "activity_logs"
        params = {}

        if page_size is not None:
            params['page[size]'] = page_size
        if page_after is not None:
            params['page[after]'] = page_after
        if from_time is not None:
            # 'from' is a reserved keyword in Python, so we use 'from_time' as the argument name.
            params['from'] = from_time
        if to_time is not None:
            params['to'] = to_time
        if users_ids is not None:
            params['users_ids[]'] = users_ids
        if include_resource_types is not None:
            params['include_resource_types[]'] = include_resource_types
        if exclude_resource_types is not None:
            params['exclude_resource_types[]'] = exclude_resource_types
        if include_event_types is not None:
            params['include_event_types[]'] = include_event_types
        if exclude_event_types is not None:
            params['exclude_event_types[]'] = exclude_event_types

        return self._make_request(endpoint, params=params)
    

    #tags
    def list_tags(
        self,
        page: Optional[int] = None,
        per_page: Optional[int] = None,
        title_or_description_contains: Optional[str] = None,
        handles_in: Optional[List[str]] = None,
        author_id_equals: Optional[int] = None,
        recipe_id_equals: Optional[int] = None,
        connection_id_equals: Optional[int] = None,
        only_assigned: Optional[bool] = None,
        sort_by: Optional[List[str]] = None,
        sort_direction: Optional[List[str]] = None,
        includes: Optional[List[str]] = None
    ) -> Dict[str, Any]:
        """
        Retrieves a list of tags, with options for filtering, sorting, and pagination.
        Args:
            page: The page number to retrieve. Defaults to 1.
            per_page: The number of tags per page. Defaults to 100.
            title_or_description_contains: Filters for tags where the title or description contains this string.
            handles_in: Filters for tags with specific handles.
            author_id_equals: Filters for tags created by a specific user ID.
            recipe_id_equals: Filters for tags associated with a specific recipe ID.
            connection_id_equals: Filters for tags associated with a specific connection ID.
            only_assigned: If True, returns only tags that are assigned to an asset.
            sort_by: A list of fields to sort by (e.g., ["title", "assignment_count"]).
            sort_direction: A list of sort directions ("asc" or "desc").
            includes: A list of additional fields to include (e.g., ["author", "assignment_count"]).
        Returns:
            A dictionary containing the tag list and metadata.
        """
        endpoint = "tags"
        params = {}

        # Standard pagination
        if page is not None:
            params['page'] = page
        if per_page is not None:
            params['per_page'] = per_page

        # 'q' filters
        if title_or_description_contains is not None:
            params['q[title_or_description_cont]'] = title_or_description_contains
        if handles_in is not None:
            params['q[handle_in][]'] = handles_in
        if author_id_equals is not None:
            params['q[author_id_eq]'] = author_id_equals
        if recipe_id_equals is not None:
            params['q[recipe_id_eq]'] = recipe_id_equals
        if connection_id_equals is not None:
            params['q[connection_id_eq]'] = connection_id_equals
        if only_assigned is not None:
            params['q[only_assigned]'] = str(only_assigned).lower()

        # Other array-based parameters
        if sort_by is not None:
            params['sort_by[]'] = sort_by
        if sort_direction is not None:
            params['sort_direction[]'] = sort_direction
        if includes is not None:
            params['includes[]'] = includes
            
        return self._make_request(endpoint, params=params)


    #properties
    def list_environment_properties(self, prefix: str) -> Dict[str, Any]:
        """
        Lists environment properties that match a specific prefix.

        Args:
            prefix: The prefix to filter properties by (e.g., "salesforce_sync.").

        Returns:
            A dictionary containing the environment properties.
        """
        endpoint = "properties"
        
        params = {
            'prefix': prefix
        }
        
        return self._make_request(endpoint, params=params)
        
    def list_project_properties(self, prefix: str, project_id: str) -> Dict[str, Any]:  #returned {}
        """
        Lists project-level properties that match a specific project ID and prefix.

        Args:
            prefix: The prefix to filter properties by (e.g., "salesforce_sync.").
            project_id: The project ID to filter properties by.

        Returns:
            A dictionary containing the project properties.
        """
        endpoint = "properties"
        
        params = {
            'prefix': prefix,
            'project_id': project_id
        }
        
        return self._make_request(endpoint, params=params)
    

    #folders
    def list_folders(
        self,
        parent_id: Optional[str] = None,
        page: Optional[int] = None,
        per_page: Optional[int] = None
    ) -> List[Dict[str, Any]]: 
        """
        Lists all folders, optionally filtered by a parent folder.

        Args:
            parent_id: The ID of the parent folder to list subfolders from. Defaults to the root Home folder.
            page: The page number to retrieve. Defaults to 1.
            per_page: The number of folders per page. Defaults to 100.

        Returns:
            A list of dictionaries, where each dictionary is a folder.
        """
        endpoint = "folders"
        params = {}

        if parent_id is not None:
            params['parent_id'] = parent_id
        if page is not None:
            params['page'] = page
        if per_page is not None:
            params['per_page'] = per_page
            
        return self._make_request(endpoint, params=params)
    
    def get_folder_assets(self, folder_id: Optional[int] = None,include_data: Optional[bool] = None) -> Dict[str, Any]:
        """
        Views assets in a folder.

        Args:
            folder_id: The ID of the folder. Defaults to the root folder if not provided.
            include_data: If True, includes data from the list of assets. Defaults to False.

        Returns:
            A dictionary containing the folder's assets.
        """
        endpoint = "export_manifests/folder_assets"
        params = {}

        if folder_id is not None:
            params['folder_id'] = folder_id
        if include_data is not None:
            params['include_data'] = str(include_data).lower()
            
        return self._make_request(endpoint, params=params)


    #projects
    def list_projects(self, page: Optional[int] = None, per_page: Optional[int] = None) -> List[Dict[str, Any]]:
        """
        Lists all projects in the workspace.

        Args:
            page: The page number to retrieve. Defaults to 1.
            per_page: The number of projects per page. Defaults to 100.

        Returns:
            A list of dictionaries, where each dictionary is a project.
        """
        endpoint = "projects"
        params = {}

        if page is not None:
            params['page'] = page
        if per_page is not None:
            params['per_page'] = per_page
            
        return self._make_request(endpoint, params=params)  
    
    def get_project_build(self, build_id: str) -> Dict[str, Any]:
        """
        Retrieves a project build by its unique ID.
        
        Args:
            build_id: The unique ID of the project build to retrieve
            
        Returns:
            Dictionary containing project build details
        """
        endpoint = f"project_builds/{build_id}"
        return self._make_request(endpoint)
    
    
    #deployments
    def get_deployment(self, deployment_id: str) -> Dict[str, Any]: 
        """
        Retrieves a single deployment by its unique ID.
        
        Args:
            deployment_id: The unique ID of the deployment to retrieve
            
        Returns:
            Dictionary containing deployment details
        """
        endpoint = f"deployments/{deployment_id}"
        return self._make_request(endpoint)
    
    def list_deployments(
        self,
        project_id: Optional[str] = None,
        folder_id: Optional[str] = None,
        environment_type: Optional[str] = None,
        state: Optional[str] = None,
        from_time: Optional[str] = None,
        to_time: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """
        Retrieves a list of deployments, with options for filtering.

        Args:
            project_id: Filter deployments associated with this project ID.
            folder_id: Filter deployments associated with this folder ID (e.g., "f660222").
            environment_type: Filter by environment ('sandbox', 'test', 'prod', etc.).
            state: Filter by deployment state ('pending', 'success', 'failed').
            from_time: Filter for deployments created after this ISO 8601 timestamp.
            to_time: Filter for deployments created before this ISO 8601 timestamp.

        Returns:
            A list of deployment objects. Note: The API documentation does not provide a
            sample response, so the return type is assumed to be a list.
        """
        endpoint = "deployments"
        params = {}

        if project_id is not None:
            params['project_id'] = project_id
        if folder_id is not None:
            params['folder_id'] = folder_id
        if environment_type is not None:
            params['environment_type'] = environment_type
        if state is not None:
            params['state'] = state
        if from_time is not None:
            # 'from' is a reserved keyword in Python
            params['from'] = from_time
        if to_time is not None:
            params['to'] = to_time
            
        return self._make_request(endpoint, params=params)

    def list_eligible_reviewers(self, deployment_id: str) -> List[Dict[str, Any]]:
        """
        Retrieves a list of eligible reviewers for a specific deployment.

        Args:
            deployment_id: The unique identifier of the deployment.

        Returns:
            A list of eligible reviewer objects. Note: The API documentation does not
            provide a sample response, so the return type is assumed to be a list.
        """
        endpoint = f"deployments/{deployment_id}/eligible_reviewers"
        return self._make_request(endpoint)
    

    #roles
    def list_custom_roles(self,page: Optional[int] = None,per_page: Optional[int] = None) -> List[Dict[str, Any]]:
        """
        Lists all custom roles in the workspace.

        Args:
            page: The page number to retrieve. Defaults to 1.
            per_page: The number of roles per page. Defaults to 100.

        Returns:
            A list of custom role objects. Note: The API documentation does not provide a
            sample response, so the return type is assumed to be a list.
        """
        endpoint = "roles"
        params = {}

        if page is not None:
            params['page'] = page
        if per_page is not None:
            params['per_page'] = per_page
            
        return self._make_request(endpoint, params=params)
    
    
    #members
    def list_members(self, email_contains: Optional[str] = None) -> Dict[str, Any]:
        """
        Retrieves a list of all users (collaborators) in a workspace.

        Args:
            email_contains: Optional filter for collaborators whose email contains the provided value.

        Returns:
            A dictionary containing a list of members and a total count.
        """
        endpoint = "members"
        params = {}

        if email_contains is not None:
            params['email'] = email_contains
            
        return self._make_request(endpoint, params=params)
    
    def get_member_details(self, member_id: str) -> Dict[str, Any]: #404 Not Found
        """
        Get details about a user you specify.
        
        Args:
            member_id: The ID of the member to retrieve details for
            
        Returns:
            Dictionary containing member details
        """
        endpoint = f"members/{member_id}"
        return self._make_request(endpoint)
    
    def get_member_privileges(self, member_id: str) -> Dict[str, Any]: #404 Not Found
        """
        Get the role and privileges for a workspace user you specify.
        
        Args:
            member_id: The ID of the member to get privileges for
            
        Returns:
            Dictionary containing member role and privileges
        """
        endpoint = f"members/{member_id}/privileges"
        return self._make_request(endpoint)
    
    
    #export manifests
    def get_export_manifest(self, manifest_id: str) -> Dict[str, Any]:  #here and down check what is it
        """
        Retrieves the details of a specific export manifest.

        Args:
            manifest_id: The ID of the export manifest to retrieve.

        Returns:
            A dictionary containing the export manifest details.
        """
        endpoint = f"export_manifests/{manifest_id}"
        return self._make_request(endpoint)


 
    #event streams
    def list_event_topics(
        self,
        name_contains: Optional[str] = None,
        sort_by: Optional[str] = None,
        include_schema: Optional[bool] = None
    ) -> List[Dict[str, Any]]:
        """
        Retrieves a list of event topics, with optional filtering and sorting.

        Args:
            name_contains: Filters topics by a case-sensitive title (supports partial matching).
            sort_by: Defines how to sort results. Options: 'activity', 'name', 'id'.
            include_schema: If True, the schema of each topic is included in the response.

        Returns:
            A list of event topic objects. Note: The API documentation does not
            provide a sample response, so the return type is assumed to be a list.
        """
        endpoint = "event_streams/topics"
        params = {}

        if name_contains is not None:
            params['name'] = name_contains
        if sort_by is not None:
            params['sort'] = sort_by
        if include_schema is not None:
            params['include_schema'] = str(include_schema).lower()
            
        return self._make_request(endpoint, params=params)

    def get_event_topic(self, topic_id: str) -> Dict[str, Any]:
        """
        Retrieves a specific event topic by its ID.

        Args:
            topic_id: The unique ID of the event topic to retrieve.

        Returns:
            A dictionary containing the details of the event topic.
        """
        endpoint = f"event_streams/topics/{topic_id}"
        return self._make_request(endpoint)

    def get_package(self, package_id: str) -> Dict[str, Any]: 
        """
        Retrieves the details of a specific imported or exported package.

        Args:
            package_id: The ID of the package to retrieve.

        Returns:
            A dictionary containing the package details.
        """
        endpoint = f"packages/{package_id}"
        return self._make_request(endpoint)


   #workspace 
    def get_user_info(self) -> Dict[str, Any]:
        """
        Get information about the authenticated user.
        
        Returns:
            Dictionary containing user information
        """
        endpoint = "users/me"
        return self._make_request(endpoint)

