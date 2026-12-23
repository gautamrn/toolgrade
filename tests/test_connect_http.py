import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

from toolgrade.cli import main

DEMO_SERVER = Path(__file__).parent / "servers" / "demo.py"


@pytest.fixture
def unused_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


@pytest.fixture
def http_server_url(unused_port):
    process = subprocess.Popen([sys.executable, str(DEMO_SERVER), str(unused_port)])
    try:
        _wait_until_listening(unused_port)
        yield f"http://127.0.0.1:{unused_port}/mcp"
    finally:
        process.terminate()
        process.wait()


def _wait_until_listening(port, timeout=15):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            socket.create_connection(("127.0.0.1", port), timeout=1).close()
            return
        except OSError:
            time.sleep(0.1)
    pytest.fail(f"demo server did not listen on port {port} within {timeout}s")


def test_list_prints_tools_from_an_http_server(http_server_url, capsys):
    exit_code = main(["list", http_server_url])

    assert exit_code == 0
    _, add, greet = capsys.readouterr().out.splitlines()
    assert add.startswith("add")
    assert greet.startswith("greet")


def test_unreachable_url_is_reported_without_leaking_credentials(unused_port, capsys):
    url = f"http://user:hunter2@127.0.0.1:{unused_port}/mcp?api_key=s3cret"

    exit_code = main(["list", url])

    output = capsys.readouterr()
    assert exit_code == 1
    assert output.out == ""
    assert output.err.startswith(
        f"error: MCP connection to '127.0.0.1:{unused_port}' failed: "
    )
    assert len(output.err.splitlines()) == 1
    assert "hunter2" not in output.err
    assert "s3cret" not in output.err


def test_options_after_a_url_are_rejected(capsys):
    with pytest.raises(SystemExit) as exit_info:
        main(["list", "http://127.0.0.1/mcp", "--timeout", "5"])

    assert exit_info.value.code == 2
    assert "before the URL" in capsys.readouterr().err
