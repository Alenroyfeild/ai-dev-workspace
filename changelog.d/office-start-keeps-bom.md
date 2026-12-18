Fixed: `ws start` now keeps the leading UTF-8 BOM of a JSON client file it merges into (hooks and MCP settings), so the file is not changed for editors that expect it while the workspace is started.
