#!/usr/bin/env python3
"""
MCP Server Wrapper Script

This script ensures the MCP server runs with the correct Python environment
and dependencies, regardless of how the user has set up their environment.
"""

import sys
import os
import subprocess
from pathlib import Path

def main():
    # Get the directory where this script is located
    script_dir = Path(__file__).parent.absolute()
    mcp_service_path = script_dir / "app" / "services" / "mcp_service.py"
    
    # Add the script directory to Python path so 'app' package can be found
    python_path = str(script_dir)
    if 'PYTHONPATH' in os.environ:
        python_path = f"{python_path}{os.pathsep}{os.environ['PYTHONPATH']}"
    
    # Set up environment with proper Python path
    env = os.environ.copy()
    env['PYTHONPATH'] = python_path
    
    print(f"DEBUG: Setting PYTHONPATH to: {python_path}")
    
    # Check if we're in a uv environment
    if os.path.exists(script_dir / ".venv"):
        # Use uv to run the MCP service
        cmd = ["uv", "run", "python", str(mcp_service_path)]
    else:
        # Fallback to direct python execution
        cmd = [sys.executable, str(mcp_service_path)]
    
    # Run the MCP service
    try:
        subprocess.run(cmd, cwd=str(script_dir), env=env)
    except KeyboardInterrupt:
        print("\nMCP server stopped.")
    except Exception as e:
        print(f"Error running MCP server: {e}")
        sys.exit(1)

if __name__ == "__main__":
    main()
