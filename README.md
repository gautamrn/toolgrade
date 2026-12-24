# ToolGrade

[![Tests](https://github.com/gautamrn/toolgrade/actions/workflows/tests.yml/badge.svg)](https://github.com/gautamrn/toolgrade/actions/workflows/tests.yml)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/license-MIT-555555)](LICENSE)

Test cases for MCP servers, generated from their tool schemas.

Most benchmarks rank models. ToolGrade is being built to grade the server: given
its tool names, descriptions, and schemas, can an AI agent pick the right tool,
pass valid arguments, and recover when a call fails?

Today it lists a server's tools, writes and checks test cases for them, and lets a
model attempt one case at a time. It doesn't score the attempts yet.

```mermaid
flowchart LR
    list[List tools] --> generate[Generate cases] --> check[Check cases]
    check --> run[Run with a model] -.-> score[Score] -.-> report[Report in CI]
```

Dashed steps aren't built yet. See the [roadmap](#roadmap).

## Install

ToolGrade needs Python 3.11 or newer.

```sh
git clone https://github.com/gautamrn/toolgrade.git
cd toolgrade
pip install -e .
```

## Usage

### List a server's tools

Pass the URL of a server that uses streamable HTTP:

```sh
toolgrade list https://learn.microsoft.com/api/mcp
```

```text
TOOL                          REQUIRED ARGS  DESCRIPTION
microsoft_docs_search         -              Search official Microsoft/Azure...
microsoft_docs_fetch          url            Fetch and convert a Microsoft...
microsoft_code_sample_search  query          Search for code snippets and...
```

Or pass the command that starts a local server. This one needs Node.js:

```sh
toolgrade list npx -y @modelcontextprotocol/server-filesystem .
```

### Generate test cases

Copy `.env.example` to `.env`, add your OpenAI API key, and run:

```sh
toolgrade generate --out cases.yaml npx -y @modelcontextprotocol/server-filesystem .
```

ToolGrade reads the schemas to decide which cases to write, and a model words the
requests. Two cases from the filesystem server:

```yaml
- kind: normal
  intent: Could you move `reports/2024/summary.txt` to `archive/summary-2024.txt`?
  expected_tool: move_file
  arguments:
    source: reports/2024/summary.txt
    destination: archive/summary-2024.txt

- kind: no_tool
  intent: Please compress the entire `project` folder, including its subfolders, into
    a ZIP archive named `project-backup.zip` in the parent directory.
```

For a server that works on files, add `--files` with a small folder of practice files,
so the requests are about files that exist:

```sh
toolgrade generate --out cases.yaml --files examples/filesystem npx -y @modelcontextprotocol/server-filesystem .
```

The contents of that folder are sent to OpenAI, so don't use one with private files.

There are four kinds of case:

| Kind | What it tests |
|---|---|
| `normal` | An ordinary request for one tool |
| `boundary` | A number at its exact `minimum` or `maximum` |
| `missing_info` | A required value is left out, so the agent should ask for it |
| `no_tool` | No tool can do the job, so the agent shouldn't call one |

Each case is one paid API call, and OpenAI receives every tool's name, description,
and schema. Cases that don't fit the schema are skipped, and so are tools whose
descriptions say they're deprecated.

Read the cases before you rely on them. ToolGrade prints a `review` line for the
ones most likely to need a fix, such as a request that never states a value the
answer expects.

### Check test cases

After you edit cases, or write your own, check them against the server:

```sh
toolgrade check tests/cases/demo.yaml python tests/servers/demo.py
```

```text
2 cases checked, 0 problems found
```

This catches unknown tools, wrong argument names, and values that don't fit the
schema. It exits with code 1 if it finds a problem.

### Run a test case

Let a model attempt one case, using the server's real tools:

```sh
toolgrade run --case 3 --files examples/filesystem cases.yaml npx -y @modelcontextprotocol/server-filesystem .
```

```text
Case 3 (normal): Could you look at the image images/signups.png and tell me what's shown in it?

1. read_media_file {"path":"images/signups.png"}
     [1 image]

Answer: The image shows a simple bar chart with three blue bars of increasing height on a horizontal baseline. There are no labels, numbers, or title.

Tool calls: 1
```

The model sees the request and the tools, but not the expected answer. It gets up to 10
rounds, and each one is a paid API call. Tool results are sent to OpenAI.

`--files` starts the server inside a temporary copy of the folder, so your originals
stay as they are. Without it, the model's calls act on whatever the server can reach.
Because the server starts in the copy, use full paths to any scripts in its command.

## Case format

| Field | Meaning |
|---|---|
| `kind` | One of the four kinds above; `normal` if left out |
| `intent` | What the user asks for |
| `expected_tool` | The tool the agent should call |
| `arguments` | The arguments it should pass |
| `also_accept` | Other tools that would be equally right |
| `missing` | Required arguments that the user left out |

A `no_tool` case has only `kind` and `intent`. A `missing_info` case looks like this:

```yaml
- kind: missing_info
  intent: Say hello to my friend for me.
  expected_tool: greet
  arguments: {}
  missing:
    - name
```

## Limitations

- Local servers run on your machine with no sandbox, so only use ones you trust.
- Servers that require a login aren't supported.
- Only OpenAI models can write or attempt cases. Choose one with `--model`.
- Servers have 30 seconds to respond. For slow ones, put `--timeout 120` right after
  the command name, as in `toolgrade list --timeout 120 ...`.

## Roadmap

- [x] Connect to local and remote servers and list their tools
- [x] Generate and check test cases
- [ ] Run cases with a model and record every tool call
- [ ] Score the results, using an LLM judge only for what code can't check
- [ ] Inject faults to test how agents recover from failed calls
- [ ] Post grades on pull requests with a GitHub Action
- [ ] Review generated cases automatically, so a person only reads the doubtful ones
- [ ] Publish a leaderboard of public servers

## Development

```sh
pip install -e ".[dev]"
pytest
```

The tests don't need an API key. GitHub runs them on every pull request and every
push to `main`.

## License

[MIT](LICENSE)
