# ToolGrade

Grade how well AI agents can actually use your MCP server, in your own CI.

**Status: building in public.** The CLI can connect to an MCP server, local or
remote, show a table of its tools, and generate and check test cases for them.
It can't grade a server yet; the roadmap below shows what's done.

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

### Generate test cases

ToolGrade reads the server's schemas to decide which cases it needs, then asks an
OpenAI model to word them:

| Kind | What it tests |
|---|---|
| `normal` | One ordinary request per tool |
| `boundary` | A number at its exact `minimum` or `maximum` |
| `missing_info` | The user leaves out a required value, so the agent should ask |
| `no_tool` | No tool can do what the user wants, so the agent shouldn't call one |

Tools whose descriptions say they're deprecated get no cases of their own, and
generated cases don't accept them as a right answer.

Copy `.env.example` to `.env`, add your API key, and run:

```
toolgrade generate --out cases.yaml python tests/servers/demo.py
```

This makes one paid API call per case and sends OpenAI every tool's name,
description, and schema. Cases that don't fit the schema are skipped.

Read the rest before relying on them: a case can fit the schema and still be a
poor test. ToolGrade prints a `review` line when a request never states a value
that the answer expects. Some of those are fine, such as "Markdown files" becoming
`*.md`. It also prints one for every `no_tool` case, because code can't prove that
no tool would work.

### Check test cases

Test cases live in a YAML file that you can edit or write by hand:

```yaml
- intent: What is 5 plus 4?
  expected_tool: add
  arguments:
    a: 5
    b: 4
```

If two tools are equally right for a request, list the others so an agent isn't
marked wrong for picking one of them:

```yaml
- intent: Find the customer whose email is sam@example.com.
  expected_tool: find_customer
  arguments:
    email: sam@example.com
  also_accept:
    - search_customers
```

To test that an agent asks instead of guessing, mark what the user left out:

```yaml
- kind: missing_info
  intent: Say hello to my friend for me.
  expected_tool: greet
  arguments: {}
  missing:
    - name
```

To test that an agent admits it can't help, describe something no tool can do:

```yaml
- kind: no_tool
  intent: Delete old.txt.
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
- [x] Phase 2: Generate test cases from schemas
- [ ] Phase 3: Agent run loop and traces
- [ ] Phase 4: Scoring and judge calibration
- [ ] Phase 5: Fault injection
- [ ] Phase 6: Reports and GitHub Action
- [ ] Phase 7: Public leaderboard

## License

[MIT](LICENSE)
