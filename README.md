# Workato MCP Service

This project provides a Model Context Protocol (MCP) server that integrates with the Workato API, allowing AI assistants to interact with Workato workflows, recipes, and data.

## What is MCP?

Model Context Protocol (MCP) is a standard that allows AI assistants to connect to external data sources and tools. This service provides a bridge between AI assistants and the Workato automation platform.

## Prerequisites

Before running this service, you'll need:

- **Python 3.9+** installed on your system
- **Git** for cloning the repository
- **Workato API access** (API token and base URL)
- **AI assistant that supports MCP** (like Claude Desktop, Cursor, or others)

## Installation

### 1. Clone the Repository

```bash
git clone <your-repository-url>
cd worka42
```

### 2. Install Dependencies

The project uses `uv` for dependency management. Install it first if you don't have it:

```bash
# On Windows (PowerShell)
winget install --id=astral-sh.uv

# On macOS
brew install uv

# On Linux
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Then install the project dependencies:

```bash
uv sync
```

### 3. Configure MCP

Create a `mcp.json` file in your project root with your Workato API credentials:

```json
{
  "mcpServers": {
    "workato": {
      "command": "uv",
      "args": ["run", "python", "app/services/mcp_service.py"],
      "env": {
        "WORKATO_API_BASE_URL": "https://www.workato.com/api/",
        "WORKATO_API_TOKEN": "your_workato_api_token_here"
      }
    }
  }
}
```

**⚠️ Important:** Never commit your `mcp.json` file to version control as it contains sensitive API tokens. The file is already added to `.gitignore`.

## Running the MCP Service

### Option 1: Run as MCP Server (Recommended)

The service is designed to run as an MCP server that AI assistants can connect to:

```bash
uv run python app/services/mcp_service.py
```

### Option 2: Run as FastAPI Server

You can also run it as a standalone FastAPI server for testing:

```bash
cd app
uv run uvicorn services.mcp_service:app --reload --host 0.0.0.0 --port 8000
```

## Connecting AI Assistants

### Cursor

1. Open Cursor
2. Press `Cmd/Ctrl + Shift + P` to open command palette
3. Type "MCP: Connect to Server"
4. Select your `mcp.json` file
5. The Workato MCP server will be available in your AI conversations

### Other MCP-Compatible Assistants

Most MCP-compatible assistants will look for the `mcp.json` file in your project directory or allow you to specify its location in their settings.

## Available MCP Tools

Once connected, your AI assistant will have access to these Workato operations:

### Recipe Management
- List recipes with filtering and pagination
- Get recipe details, versions, and health reports
- View recipe jobs and execution history

### Connection Management
- List and manage Workato connections
- View connector metadata and custom connectors

### Data Operations
- Access lookup tables and data tables
- Query and manipulate Workato data

### Project Management
- Manage Workato projects and deployments
- View project properties and builds

### User Management
- List workspace members and their privileges
- Manage user roles and permissions

## Environment Variables

You can configure the service using environment variables:

```bash
export WORKATO_API_BASE_URL="https://www.workato.com/api/"
export WORKATO_API_TOKEN="your_token_here"
export LOG_LEVEL="INFO"
```

## Troubleshooting

### Common Issues

1. **"MCP package not available" error**
   - Make sure you've installed all dependencies: `uv sync`

2. **"Permission denied" when running**
   - Ensure you have execute permissions on the Python files
   - Try running with `uv run python -m app.services.mcp_service`

3. **AI assistant can't connect**
   - Verify your `mcp.json` file is properly formatted
   - Check that the uv command and Python path in `mcp.json` is correct
   - Ensure the MCP service is running

4. **Workato API errors**
   - Verify your API token is valid and has the necessary permissions
   - Check that the API base URL is correct
   - Ensure your Workato account has API access enabled

### Debug Mode

Enable debug logging by setting the environment variable:

```bash
export LOG_LEVEL="DEBUG"
```

## Development

### Project Structure

```
worka42/
├── app/
│   ├── services/
│   │   ├── mcp_service.py      # Main MCP server
│   │   └── workato_service.py  # Workato API client
│   ├── utils/
│   │   ├── logging.py          # Logging configuration
│   │   └── params.py           # Parameter parsing utilities
│   ├── pyproject.toml          # Python project configuration
│   └── uv.lock                 # uv dependency lock file
├── mcp.json                    # MCP configuration (not in git)
├── .gitignore                  # Git ignore rules
└── README.md                   # This file
```

### Adding New MCP Tools

To add new MCP tools, modify `app/services/mcp_service.py` and add new functions with the `@app.tool` decorator:

```python
@app.tool("new_tool_name", "Description of what this tool does")
def new_tool_function(param1: str, param2: int) -> dict:
    # Your tool implementation here
    return {"result": "success"}
```

## Security Notes

- **Never commit API tokens** to version control
- **Use environment variables** for sensitive configuration
- **Validate all inputs** before processing
- **Implement proper authentication** if exposing the service publicly

## Support

For issues related to:
- **MCP Protocol**: Check the [MCP documentation](https://modelcontextprotocol.io/)
- **Workato API**: Refer to [Workato API docs](https://docs.workato.com/)
- **This Service**: Open an issue in the project repository

## License

[Add your license information here]
