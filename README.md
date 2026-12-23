# ToolGrade

Grade how well AI agents can actually use your MCP server, in your own CI.

**Status: building in public.** The CLI can connect to an MCP server, local or
remote, show a table of its tools, and check hand-written test cases against
them. It can't grade a server yet; the roadmap below shows what's done.

## Install

Requires Python 3.11 or newer. From a clone of this repo:

```
pip install -e .
toolgrade --version
```

## Usage

Show a server's tools, with their required arguments and descriptions, by
passing the command that starts it. This example needs Node.js:

```
toolgrade list npx -y @modelcontextprotocol/server-everything
```

Or pass the URL of a server that is already running over streamable HTTP:

```
toolgrade list https://learn.microsoft.com/api/mcp
```

Servers that require a login aren't supported yet.

If the server is slow to respond, raise the 30-second limit by putting
`--timeout 120` right after `list`.

### Check test cases

Test cases live in a YAML file you write by hand:

```yaml
- intent: What is 5 plus 4?
  expected_tool: add
  arguments:
    a: 5
    b: 4
```

Check them against a server's real tools and schemas:

```
toolgrade check tests/cases/demo.yaml python tests/servers/demo.py
```

This catches unknown tools, wrong argument names, and values that don't fit the
schema. ToolGrade can't run the cases against a model yet.

### Safety

When you pass a command, ToolGrade runs it on your machine with no sandbox, so
only use it with servers you trust.

## Why

Existing benchmarks rank models. ToolGrade is meant to grade the server: given
your tool names, descriptions, and schemas, does an agent pick the right tool,
pass valid arguments, and recover when a call fails?

## Planned design

1. **Discover:** connect to an MCP server and list its tools.
2. **Generate:** turn tool schemas into editable YAML test cases.
3. **Run:** give a model the cases and record every tool call in a trace.
4. **Score:** apply deterministic checks first, and use an LLM judge only for
   what can't be checked exactly.
5. **Report:** post the grade on the pull request and fail CI on regression.

## Roadmap

- [x] Phase 0: Package skeleton and CLI
- [x] Phase 1: Connect to servers and list their tools
- [ ] Phase 2: Generate test cases from schemas
- [ ] Phase 3: Agent run loop and traces
- [ ] Phase 4: Scoring and judge calibration
- [ ] Phase 5: Fault injection
- [ ] Phase 6: Reports and GitHub Action
- [ ] Phase 7: Public leaderboard

## License

[MIT](LICENSE)
