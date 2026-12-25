"""Where a target repository's own skill does its work, in the `sdd-implement` workflow.

The agent starts this in a sandbox of its own, once for each attempt, and
takes everything it says as the word of a process that ran a repository's
code. It publishes nothing: it proposes changes, one finished group of tasks
at a time, and waits to be told that each was published before the skill goes
on.

work.py is the attempt from start to finish. checkpoint.py is the checkout:
what is in it, what changed, and which tasks are marked done. forward.py is
the way out. Nothing here imports anything of the agent.
"""
