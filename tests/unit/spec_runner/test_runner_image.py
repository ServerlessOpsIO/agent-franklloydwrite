"""What the runner's image holds: the SDK the agent uses, the runner, and nothing of the coordinator."""

import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
RUNNER = ROOT / "src" / "spec_runner"


def test_the_runner_has_the_sdk_at_the_version_the_agent_uses():
    pinned = re.search(r'^claude-agent-sdk = "==([^"]+)"', (ROOT / "Pipfile").read_text(), re.MULTILINE).group(1)
    wanted = [line for line in (RUNNER / "requirements.txt").read_text().splitlines()
              if line and not line.startswith("#")]
    assert wanted == [f"claude-agent-sdk=={pinned}"]


def test_the_runner_imports_nothing_the_image_lacks():
    """The standard library, itself and the SDK. Not the coordinator's code, and nothing that talks to AWS or GitHub."""
    for path in RUNNER.glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            names = []
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0:
                names = [node.module]
            for name in names:
                top = name.split(".")[0]
                assert top in sys.stdlib_module_names or top == "claude_agent_sdk", f"{path.name} imports {name}"


def test_the_image_is_built_from_the_runner_alone_and_does_not_run_as_root():
    dockerfile = (RUNNER / "Dockerfile").read_text()
    copied = [line for line in dockerfile.splitlines() if line.startswith("COPY ")]
    assert copied and all("src/spec_runner/" in line for line in copied), copied
    assert "src/common" not in dockerfile and "src/agent" not in dockerfile
    assert dockerfile.index("USER runner") < dockerfile.index("CMD ")
    assert "EXPOSE" not in dockerfile
    ignored = (ROOT / ".dockerignore").read_text().splitlines()
    assert "!src/spec_runner" in ignored


def test_the_runner_reads_no_credential_but_its_job_s_token():
    source = (RUNNER / "runner.py").read_text() + (RUNNER / "checkpoint.py").read_text()
    assert set(re.findall(r'"([A-Z][A-Z_]+)"', source.split("def main():")[1].split("\n\n")[0])) == {
        "BROKER_URL", "JOB_TOKEN", "MODEL_ID"}
    assert source.count("os.environ") == 2  # read once, in main, and the token is then taken out of it
    for never in ("boto3", "AWS_", "GITHUB_TOKEN", "GH_TOKEN", "api.github.com", "git push", '"push"'):
        assert never not in source, never
