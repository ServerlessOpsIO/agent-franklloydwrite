"""Marks the tests that start the real sandbox, and skips them where there is none.

They need Linux, and Bubblewrap that may make namespaces and mount a process
table. A Mac has neither, and nor does an ordinary container. In a disposable
container on Linux arm64, as the image is:

    podman run --security-opt label=disable --security-opt unmask=ALL ...
"""

import sys

import pytest

import sandbox
from common.spec_implementation import Blocked


def _available():
    if sys.platform != "linux" or sandbox.shutil.which(sandbox.BWRAP) is None:
        return False
    try:
        sandbox.check()
    except Blocked as blocked:
        return blocked.reason != "not_available"  # one that starts and does not hold is to be seen
    return True


real = pytest.mark.skipif(not _available(), reason="needs Linux, and Bubblewrap that may make namespaces")
