# The spec runner: one container for each job of the sdd-implement workflow.
# It runs a target repository's own /specify-implement skill on a copy of the
# repository. See src/spec_runner/__init__.py.
#
# The build context is the repository root, as for the agent's image. Fargate
# runs it as Linux arm64 (template.yaml, SpecRunnerTaskDefinition).
FROM public.ecr.aws/docker/library/python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app

# What a skill can count on besides Python: git, make and jq. The runner's
# network reaches nothing, so a tool that is not in the image cannot be
# fetched when a job runs. A skill that needs one reports that; nothing is
# widened for it.
RUN apt-get update \
    && apt-get install --yes --no-install-recommends git make jq ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# The Claude Agent SDK brings the Claude Code program it runs.
COPY src/spec_runner/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir --requirement /tmp/requirements.txt \
    && rm -rf /root/.cache /tmp/requirements.txt

COPY src/spec_runner/__init__.py src/spec_runner/runner.py src/spec_runner/checkpoint.py /app/spec_runner/

# The SDK's program will not run without asking as root, and keeps its working
# files in the user's home folder. A job's checkout goes under /work.
RUN useradd --create-home --uid 1000 runner \
    && mkdir /work \
    && chown runner /work
USER runner
WORKDIR /work
ENV TMPDIR=/work

# No port is opened: the runner only makes calls, to the broker.
CMD ["python", "-m", "spec_runner.runner"]
