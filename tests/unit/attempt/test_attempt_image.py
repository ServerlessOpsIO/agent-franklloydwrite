"""What the untrusted side is made of: the standard library, itself and the SDK, and no way to a credential."""

import ast
import sys
from pathlib import Path

ATTEMPT = Path(__file__).resolve().parents[3] / "src" / "agent" / "attempt"


def test_an_attempt_imports_nothing_of_the_agent():
    """It is run from its own folder, with the rest of the agent out of sight."""
    for path in ATTEMPT.glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            names = []
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0:
                names = [node.module]
            for name in names:
                top = name.split(".")[0]
                assert top in sys.stdlib_module_names or top == "claude_agent_sdk", f"{path.name} imports {name}"


def test_an_attempt_looks_for_no_credential_and_reads_no_environment():
    source = "".join(path.read_text() for path in ATTEMPT.glob("*.py") if path.name != "probe.py")
    assert "os.environ" not in source  # only the look around reads it, for the names in it
    for never in ("getenv", "boto3", "AWS_", "GITHUB_TOKEN", "GH_TOKEN", "api.github.com", "git push"):
        assert never not in source, never
