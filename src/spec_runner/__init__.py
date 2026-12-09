"""The runner: the target repository's own skill, run in a container of its own.

It is given one job by the broker, works on a copy of the repository that is
thrown away afterwards, and proposes changes. It holds no GitHub or AWS
credential and publishes nothing. See common/spec_implementation/__init__.py.
"""
