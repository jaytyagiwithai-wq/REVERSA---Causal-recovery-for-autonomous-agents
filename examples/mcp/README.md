# MCP recovery demo

This directory contains a dependency-free MCP stdio server that performs real
filesystem operations inside a confined directory.

Run the complete scenario:

```bash
python examples/mcp/demo_client.py
```

The demonstration uses `policy.json` to stage `write_text` and configure
`restore_text` as its compensation. `fail_after_write` changes the file and
then returns an MCP tool error, modeling a service that applied a request but
lost the success response.

No model, API key, or network connection is required.
