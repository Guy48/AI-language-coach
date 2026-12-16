"""Business logic. The REST API and the MCP server both call these functions.

Every function takes an open session and leaves committing to the caller, so several calls
can succeed or fail together.
"""
