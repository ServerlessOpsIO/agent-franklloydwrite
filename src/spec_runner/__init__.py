"""The runner of the `sdd-implement` workflow: where a target repository's own skill does its work.

It runs in a container of its own, one for each job, in a network that reaches
nothing but the workflow's broker. It is given a job's token and the broker's
address, and no GitHub or AWS credential. It:

1. asks the broker for its job and fetches the one commit the job pinned;
2. starts the repository's own `/specify-implement`, and nothing in its place;
3. hands back what the skill changed, one finished group of tasks at a time,
   and waits for the coordinator to say each was published before the skill
   goes on;
4. reports that all of it is done and validated, or what stopped it.

It makes no commit that anyone will see and publishes nothing: the coordinator
checks what it proposes and does the publishing.

runner.py is the job from start to finish. checkpoint.py is the checkout: what
is in it, what changed, and which tasks are marked done.
"""
