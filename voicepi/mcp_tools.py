"""Hermes MCP entry point. Every call is bound to a current VoicePi turn."""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

from mcp.server.fastmcp import FastMCP

server = FastMCP("VoicePi")


def call(tool: str, scope: str, **args):
    request = urllib.request.Request(
        os.environ.get("VOICEPI_MCP_URL", "http://127.0.0.1:8797") + "/internal/tool",
        json.dumps({"tool": tool, "scope": scope, "args": args}, ensure_ascii=False).encode(),
        {"Content-Type": "application/json", "Authorization": "Bearer " + os.environ["VOICEPI_MCP_KEY"]},
    )
    try:
        with urllib.request.urlopen(request, timeout=31) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        return json.loads(exc.read(5000))
    except (OSError, ValueError) as exc:
        return {"error": f"VoicePi capability call failed ({type(exc).__name__})"}


@server.tool()
def available_sources(run_scope: str) -> dict:
    """List selected local sources and capabilities available for this user turn."""
    return call("available_sources", run_scope)


@server.tool()
def search_sources(run_scope: str, query: str, alternative_queries: list[str] | None = None) -> dict:
    """Search indexed uploaded files. Alternative paraphrases help discover secondary sources."""
    return call("search_sources", run_scope, query=query, alternative_queries=alternative_queries)


@server.tool()
def read_source(run_scope: str, collection: str, page_id: str, offset: int = 0) -> dict:
    """Read an indexed passage and its location. Use collection and page ID from search results."""
    return call("read_source", run_scope, collection=collection, page_id=page_id, offset=offset)


@server.tool()
def inspect_visual(run_scope: str, collection: str, source: str, page: int = 1, question: str = "") -> dict:
    """Inspect an original PDF page, selected PPTX slide image, DOCX embedded image, or PNG/JPEG/WebP."""
    return call("inspect_visual", run_scope, collection=collection, source=source, page=page, question=question)


@server.tool()
def calculate(run_scope: str, expression: str) -> dict:
    """Evaluate arithmetic and return the calculated result with a citable execution receipt."""
    return call("calculate", run_scope, expression=expression)


@server.tool()
def search_public(run_scope: str, query: str) -> dict:
    """Find public URLs if public-source access is enabled. Open a result to obtain evidence."""
    return call("search_public", run_scope, query=query)


@server.tool()
def open_public_url(run_scope: str, url: str, question: str = "") -> dict:
    """Read relevant text from a public HTTPS page or PDF if public-source access is enabled."""
    return call("open_public_url", run_scope, url=url, question=question)


@server.tool()
def inspect_github(run_scope: str, repository: str, path: str = "", revision: str = "") -> dict:
    """List a public GitHub repository or inspect a file at an exact commit. Use owner/repository."""
    return call("inspect_github", run_scope, repository=repository, path=path, revision=revision)


@server.tool()
def run_python(run_scope: str, code: str) -> dict:
    """Run short Python in the disconnected namespace if enabled. The selected upload is /inputs/input.
    The adjacent /inputs/manifest.json has its filename and digest. Print the relevant result.
    """
    return call("run_python", run_scope, code=code)


@server.tool()
def query_sqlite(run_scope: str, select: str) -> dict:
    """Query the registered read-only SQLite data source with one SELECT and return a receipt."""
    return call("query_sqlite", run_scope, select=select)


@server.tool()
def create_artifact(run_scope: str, name: str, content: str) -> dict:
    """Create a requested downloadable text, Markdown, CSV, TSV, JSON, or Python artifact."""
    return call("create_artifact", run_scope, name=name, content=content)


@server.tool()
def search_gmail(run_scope: str, subject: str) -> dict:
    """Search authorized Gmail subject headers. Returns bounded selections for this turn."""
    return call("search_gmail", run_scope, subject=subject)


@server.tool()
def read_gmail(run_scope: str, selected_message: str) -> dict:
    """Read the body and list attachment names for an authorized Gmail selection."""
    return call("read_gmail", run_scope, selected_message=selected_message)


@server.tool()
def read_gmail_attachment(run_scope: str, selected_message: str, filename: str) -> dict:
    """Read a named attachment or ZIP in an authorized Gmail selection and return source evidence."""
    return call("read_gmail_attachment", run_scope, selected_message=selected_message, filename=filename)


if __name__ == "__main__":
    server.run(transport="stdio")
