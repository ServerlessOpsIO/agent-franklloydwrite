"""What the workflow says: to the person who asked, and on the issue.

Every sentence here is built from fixed words and from identifiers GitHub
gave: a repository's name, a number, a branch, a link. Nothing a person wrote
in an issue or a comment is repeated, and nothing GitHub said in an error.

The two confirmations are exact phrases, shown whole so that they can be
copied. Nothing else is taken as either of them.
"""

from common.spec_implementation import COMMAND, TARGET_SKILL

PHRASE = "Please work on"
# The ways to ask for new work. An issue is the only thing that can be asked for.
USAGE = (f"`{PHRASE} https://github.com/<owner>/<repo>/issues/<number>` or "
         f"`{PHRASE} <owner>/<repo>#<number>`")


def again(slug, issue_number):
    """Return the words that ask for a run's work again."""
    return f"{PHRASE} {slug}#{issue_number}"


def target(slug, spec_dir):
    return f"{slug}:{spec_dir}"


def override_phrase(spec):
    return f"Proceed with {spec} despite the unverified Plan"


def resume_phrase(spec):
    return f"Resume the existing implementation for {spec}"


# --- the Plan checks -------------------------------------------------------------


def plan_reasons(failures, spec_dir, issue_number):
    """Return one sentence for each Plan check that did not pass."""
    basename = spec_dir.rsplit("/", 1)[-1]
    tasks = f"`{spec_dir}/tasks.md`"
    said = {
        ("merged_plan_pull", "no_linked_pull"):
            f"Issue #{issue_number} does not link a pull request for the spec's Plan.",
        ("merged_plan_pull", "not_merged"): "The pull request for the Plan is not merged.",
        ("merged_plan_pull", "wrong_repository"):
            "The linked pull request is not from a branch of this repository.",
        ("merged_plan_pull", "wrong_head"):
            f"The linked pull request is not from the branch `plan/{basename}`.",
        ("merged_plan_pull", "wrong_base"): "The linked pull request was not made against `main`.",
        ("merged_plan_pull", "unreadable"): "The pull request for the Plan could not be read from GitHub just now.",
        ("tasks_on_main", "tasks_missing"): f"{tasks} is not on `main`.",
        ("tasks_on_main", "unreadable"): f"{tasks} could not be read from GitHub just now.",
    }
    return [said.get((failure["check"], failure["reason"]), f"The check `{failure['check']}` did not pass.")
            for failure in failures]


# --- replies in the conversation -------------------------------------------------


def missing_issue():
    return (f"I need one GitHub issue to work on, as its link or as `<owner>/<repo>#<number>`. Ask with {USAGE}. "
            "Nothing was read or changed.")


def ambiguous_issue():
    return ("That names more than one GitHub issue, and I take on one at a time. Ask again and name only the one "
            "you mean. Nothing was read or changed.")


def issue_not_opened(slug, issue_number, temporary):
    """Return that the one issue asked for did not open. Nothing is said about whether it exists."""
    advice = " GitHub reports that it is unavailable for now, so try again in a little while." if temporary else ""
    return f"I could not open issue #{issue_number} in `{slug}`, so I have started nothing.{advice}"


SOURCES = {
    "issue": "the issue names it",
    "related_issue": "its `Related Issue` line names the issue",
    "catalog": "its catalog entry names the issue",
    "pull_request": "a spec or plan pull request linked to the issue changed it",
}


def unresolved(reason, detail, slug):
    """Return why the spec, the issue or its type could not be established."""
    issue, spec = detail.get("issue"), detail.get("spec")
    numbers = ", ".join(f"#{number}" for number in detail.get("issues") or [])
    sources = detail.get("sources") or {}
    names = ", ".join(f"`specs/{name}` ({' and '.join(SOURCES[source] for source in sources[name])})"
                      for name in detail.get("specs") or [])
    said = {
        "unavailable": "GitHub could not be read just now, so I could not establish the spec and its issue. "
                       "Try again in a little while.",
        "denied": f"GitHub does not give me the access to `{slug}` that this needs, so I could not establish the spec "
                  "and its issue. Whoever looks after my GitHub App there can put that right, and no confirmation "
                  "stands in for it.",
        "no_main": f"`{slug}` has no `main` branch.",
        "not_an_issue": f"#{issue} in `{slug}` is not an issue.",
        "issue_not_found": f"There is no issue #{issue} in `{slug}`.",
        "no_spec_reference": f"I found no spec for issue #{issue}. Any one of these ties them together: "
                             "`Spec: specs/<spec_name>` on the issue or in a comment on it, "
                             f"`Related Issue: #{issue}` in the spec's `spec.md` on `main`, "
                             "the annotation `serverlessops.io/spec-issue` in the spec's `catalog-info.yaml` on `main`, "
                             "or a pull request linked to the issue and merged to `main` from one of the repository's "
                             "`spec/` or `plan/` branches.",
        "conflicting_specs": f"Issue #{issue} is tied to more than one spec: {names}. It must be tied to one.",
        "spec_not_found": f"`{spec}` has no `spec.md` on `main` of `{slug}`.",
        "no_related_issue": f"No issue names `{spec}`, and its `spec.md` names none. Add `Related Issue: "
                            "#<number>` to it, or name the spec in the issue.",
        "conflicting_issues": f"`{spec}` is tied to more than one issue: {numbers}. It must be tied to one.",
        "no_issue_type": f"Issue #{issue} has no issue type. The branch is named after it, so give the issue one.",
        "invalid_issue_type": f"The type of issue #{issue} cannot be made into a branch name.",
    }
    return f"{said.get(reason, 'The spec and its issue could not be established.')} I have changed nothing."


def _existing(existing):
    parts = [f"the branch `{existing['branch']}`"] if existing.get("branch") else []
    parts += [f"the pull request {url}" for url in existing.get("pulls") or []]
    return " and ".join(parts)


def awaiting_consent(spec, spec_dir, issue_number, failures, existing, needed, changed):
    """Return what is outstanding, each with its reason first and then the exact words that answer it."""
    lines = []
    if changed:
        lines.append("What I found has changed since I asked, so I am asking again.")
    if "override" in needed:
        lines.append(f"The Plan phase for `{spec}` appears unfinished:")
        lines += [f"- {reason}" for reason in plan_reasons(failures, spec_dir, issue_number)]
    if "resume" in needed:
        lines.append(f"An implementation of `{spec}` already exists and has stopped: {_existing(existing)}.")
    lines.append("Nothing has been changed. I will go on only if you say exactly:")
    if "override" in needed:
        lines.append(f"- `{override_phrase(spec)}`")
    if "resume" in needed:
        lines.append(f"- `{resume_phrase(spec)}`")
    if len(needed) > 1:
        lines.append("Both are needed, each in a message of its own.")
    return "\n".join(lines)


def queued(spec, branch_name, issue_number, plan_verified, resumed, on_issue=False):
    """Return that the work has a place in the queue. on_issue: whether the issue has its start already."""
    first = (f"The existing implementation of `{spec}` is queued to go on, on the branch `{branch_name}`."
             if resumed else
             f"The implementation of `{spec}` is queued, on the branch `{branch_name}`, for issue #{issue_number}.")
    plan = "" if plan_verified else " Its Plan phase is unverified; you told me to proceed."
    then = ("I will report on the issue as the work goes on." if on_issue else
            f"That is not on the issue yet. I will record it on #{issue_number} first and then say so here, before any "
            "work is done.")
    return f"{first}{plan} {then}"


def in_progress(spec, state):
    return f"An implementation of `{spec}` is already under way (`{state}`). I have not begun another."


def blocked(step, reason, existing):
    """Return why existing work stops a request, with what exists."""
    what = _existing(existing) or "existing work"
    if reason == "not_owned":
        return (f"I will not go on: {what} already exists and this workflow did not make it. I have not "
                "written to it. Remove or rename it, or finish that work by hand.")
    if reason == "diverged":
        return (f"I will not go on: {what} has changed since this workflow last wrote to it, and what is there "
                "does not match what I recorded. I have not written to it.")
    return f"I will not go on: it stopped at `{step}` (`{reason}`), with {what} as it is."


def paused(spec, pull):
    return (f"The pull request for `{spec}` is open ({pull}), and its required checks were still pending after six "
            f"hours, so I stopped looking. It is not reported ready for review. To have me follow it again, say "
            f"exactly: \"{resume_phrase(spec)}\"")


def resumed(spec, pull):
    return (f"I am following the pull request for `{spec}` again ({pull}). I will say on the issue, and here, when "
            "its required checks have passed.")


def not_outstanding():
    return "Nothing is waiting for that confirmation."


def awaiting_requester(spec):
    """Return that a question about the same work is somebody else's to answer. Who they are is not said."""
    return (f"Someone else asked for `{spec}` before you, and I am waiting for their answer to a question about it. "
            "Only they can answer it. I have changed nothing.")


def not_requester():
    return "Only the person who asked for this implementation can confirm it."


# --- told outside a reply --------------------------------------------------------

STEPS = {
    "repository": "making sure of the repository",
    "branch": "making the branch", "start_comment": "recording the start on the issue",
    "commits": "pushing task commits", "pull_request": "the pull request",
    "pr_opened_comment": "recording the pull request on the issue",
    "ready_comment": "reporting it ready for review on the issue",
    "checks": "reading the pull request's required checks", "push": "pushing a commit",
    "commit": "making a commit", "checkpoint": "checking the command's changes",
    "validate": "the command's own validation", "correction": "a correction",
    "skill": "finding the repository's command", "checkout": "fetching the repository",
    "launch": "starting the work", "isolation": "keeping the work apart from everything else",
    "invoke": "starting the command", "implement": "the command's work", "session": "the command's work",
    "prerequisites": "what the command needs before it starts", "publish": "handing over the command's changes",
}
REASONS = {
    "denied": "GitHub does not give me the access it needs",
    "refused": "GitHub refused it", "unreadable": "GitHub could not confirm it",
    "unconfirmed": "GitHub could not confirm it", "missing_command": f"`{TARGET_SKILL}` is not in the repository",
    "attempt_unavailable": "it could not be started here", "time_limit": "the time for it ran out",
    "interrupted": "it was cut off before it was done",
    "diverged": "the branch is not as this workflow left it", "not_owned": "this workflow did not make it",
    "lease_lost": "another worker took the run over", "in_progress": "another worker was already doing it",
    "another_repository": "its name is now another repository's",
    "unobservable": "GitHub would not let me read them", "missing": "it is no longer there",
    "closed": "it is closed",
    # what keeps an attempt from being made here
    "not_installed": "what keeps the work apart is not installed here",
    "not_available": "the work cannot be kept apart from everything else here",
    "checkout_unavailable": "the repository's files could not be fetched",
    "checkout_unreadable": "the repository's files could not be unpacked",
    "checkout_too_large": "the repository is too large to work on here", "too_large": "it is too large",
    "missing_job": "the work it was started for is gone", "no_job": "the work it was started for is gone",
    "skill_missing": f"`{TARGET_SKILL}` is not in the repository",
    "command_not_loaded": f"`{TARGET_SKILL}` was found and could not be loaded",
    "not_started": f"`{TARGET_SKILL}` did not start", "not_invoked": f"`{TARGET_SKILL}` was not started",
    "failed": "it ended with an error",
    # what is wrong with the changes it proposed
    "no_changes": "it changed nothing", "nothing_changed": "it changed nothing",
    "nothing_pushed": "nothing was pushed", "bad_artifact": "the changes could not be read",
    "too_many_files": "it changed too many files at once",
    "unsupported_file": "it made something that is not a plain file",
    "forbidden_path": "it changed a path that may not be changed",
    "protected_path": "it changed a path this deployment protects",
    "workflow_file": "it changed the repository's own automation, under `.github/`",
    "rejected": "the changes were not accepted", "stale_result": "it was done for an earlier state of the branch",
    "stale_parent": "it was done for an earlier state of the branch",
    "validation_failed": "it did not pass", "tests_failed": "its tests failed",
    "not_authorized": "nothing asked for it any more",
    "bad_reference": "it does not say what it corrects", "tasks_claimed": "it marked tasks it was not asked to do",
    # what is wrong with the tasks
    "tasks_missing": "the spec's `tasks.md` is missing", "no_task_baseline": "the spec's `tasks.md` is missing",
    "tasks_unfinished": "not every planned task is done", "not_complete": "not every planned task is done",
    "task_ids_changed": "the planned tasks were changed", "task_unmarked": "a finished task was marked unfinished",
    "task_evidence_mismatch": "the tasks marked done are not the ones it reported",
    "no_task_attribution": "it does not say which task the changes are for",
    # pushing
    "push_unconfirmed": "GitHub could not confirm the last push",
    "no_acknowledgement": "I could not confirm that they were published",
    "wrong_acknowledgement": "I could not confirm that they were published",
    "head_changed": "the branch moved on", "not_as_opened": "the pull request is not as it was opened",
    # a review request
    "unauthorized": "the person who asked may not ask for it", "edited": "the request was changed",
    "withdrawn": "the request was taken back", "superseded": "a later request took its place",
    "unverifiable": "GitHub could not confirm who asked",
}


def _why(reason):
    """Return why something stopped. A reason with no words of its own, as a repository's command may give, is named."""
    if str(reason).startswith("open_"):
        return f"what keeps the work apart does not hold here (`{reason}`)"
    return REASONS.get(reason, f"`{reason}`")


def _confirmed(names):
    return f" Confirmed before that: {', '.join(STEPS.get(name, name) for name in names)}." if names else \
        " Nothing had been written before that."


def notice(code, detail):
    """Return the text of something the requester is told where they asked."""
    spec, branch_name = detail.get("spec"), detail.get("branch")
    if code == "started":
        return (f"The work on `{spec}` has started: that is now recorded on issue #{detail.get('issue')}. It goes to "
                f"the branch `{branch_name}`, and I will say here when its pull request is open.")
    if code == "blocked":
        step, reason = detail.get("step"), detail.get("reason")
        source = " The repository's command reported it." if detail.get("source") == "skill" else ""
        return (f"The implementation of `{spec}` has stopped at {STEPS.get(step, f'`{step}`')}: "
                f"{_why(reason)}.{source}{_confirmed(detail.get('confirmed') or [])} "
                f"To go on after it is put right, ask again with `{detail.get('again') or PHRASE + ' <issue>'}`.")
    if code == "pr_opened":
        unreported = "" if detail.get("reported") else " I could not record that on the issue yet; I will try again."
        return (f"A pull request is open for `{spec}`: {detail.get('pull')}. I am following its required checks, "
                f"and it is not yet ready for review.{unreported}")
    if code == "ready":
        optional = detail.get("optional_failures") or []
        also = (f" Checks that are not required failed, and I left them as they are: {_names(optional)}."
                if optional else "")
        return (f"The pull request for `{spec}` is ready for review: {detail.get('pull')}. Its required checks "
                f"passed, or none are required.{also} I have not merged it and will not.")
    if code == "withdrawn":
        return (f"The pull request for `{spec}` is not ready for review for now: {detail.get('pull')}. A correction "
                "was pushed to it, so its readiness is withdrawn until the correction is verified. I will say here "
                "when it is ready again.")
    if code == "checks_pending":
        return (f"The required checks of the pull request for `{spec}` ({detail.get('pull')}) have been pending "
                f"for {detail.get('hours')} hours. I have stopped looking and have not reported it ready. To have "
                f"me follow it again, say exactly: \"{resume_phrase(spec)}\"")
    if code == "check_unresolved":
        unreported = "" if detail.get("reported") else " I could not record that on the issue yet."
        return (f"The required check `{_one_line(detail.get('check'))}` still fails on the pull request for "
                f"`{spec}` ({detail.get('pull')}), and the one automatic correction is used up. I will not try "
                f"again by myself, and the pull request is not ready for review.{unreported}")
    if code == "closed":
        how = "merged" if detail.get("merged") else "closed"
        return (f"The pull request for `{spec}` ({detail.get('pull')}) was {how} by someone, so I have stopped "
                "following it.")
    if code == "directive_failed":
        return (f"I could not carry out the review request in comment {detail.get('comment')} on the pull request "
                f"for `{spec}` ({detail.get('pull')}): {_why(detail.get('reason'))}. "
                "Nothing was changed for it.")
    if code == "milestone_unreported":
        return (f"I could not record `{detail.get('milestone')}` on the issue for `{spec}` "
                f"({_why(detail.get('reason'))}). The work itself goes on, and I will "
                "try the issue again.")
    return f"`{spec}`: `{code}`."


# --- on the issue ----------------------------------------------------------------


def start_comment(spec_dir, branch_name, failures, issue_number):
    """Return the issue comment that records the start, before the command is started."""
    lines = [f"Implementation of `{spec_dir}` is starting on the branch `{branch_name}`.",
             "",
             f"The repository's `{TARGET_SKILL}` does the work. Each finished task group is pushed as one "
             "commit, and a pull request is opened when all of it is pushed. Nothing is merged."]
    if failures:
        lines += ["", "The Plan phase is unverified, and the person who asked chose to proceed:"]
        lines += [f"- {reason}" for reason in plan_reasons(failures, spec_dir, issue_number)]
    return "\n".join(lines)


def pr_opened_comment(spec_dir, branch_name, url, commits):
    """Return the issue comment that links the open pull request. It does not say the work is finished."""
    return "\n".join([
        f"A pull request is open for `{spec_dir}`: {url}",
        "",
        f"All planned tasks are pushed to `{branch_name}`, in {commits} commit{'' if commits == 1 else 's'}. "
        "Its required checks are being followed, and I will say here when they have passed. Nothing is merged."])


def _names(names):
    return ", ".join(f"`{_one_line(name)}`" for name in names)


def _short(sha):
    return f"`{str(sha or '')[:7]}`"


def ready_comment(spec_dir, branch_name, url, detail):
    """Return the issue comment that says the pull request is ready for review. It does not say merged."""
    required = detail.get("required") or []
    checks = (f"Its required checks passed at {_short(detail.get('head'))}: {_names(required)}." if required else
              f"No checks are required for `main`, as read at {_short(detail.get('head'))}.")
    lines = [f"The implementation of `{spec_dir}` is ready for review: {url}", "",
             f"All planned tasks are pushed to `{branch_name}`. {checks}"]
    if detail.get("optional_failures"):
        lines += ["", "Checks that are not required failed. They were left as they are and are not in the way: "
                      f"{_names(detail['optional_failures'])}."]
    lines += ["", "Nothing is merged: that is for a person to do."]
    return "\n".join(lines)


def readiness_pending_comment(spec_dir, url, detail):
    """Return the issue comment that takes readiness back for a new head."""
    return "\n".join([
        f"The pull request for `{spec_dir}` changed after it was reported ready for review: {url}", "",
        f"A correction was pushed, and its head is now {_short(detail.get('head'))}. It is not ready for review "
        "until the required checks have passed for that commit. I will say here when they have."])


def blocker_comment(spec_dir, branch_name, url, detail, asking=None):
    """Return the issue comment that says what stands in the way of readiness.

    asking is the words that ask for the work again.
    """
    reason, head = detail.get("reason"), _short(detail.get("head"))
    if reason == "unresolved":
        check = _names([detail.get("check")])
        how = ("after one automatic correction" if not detail.get("failure") else
               "and the one automatic correction could not be made")
        return "\n".join([
            f"The required check {check} fails on the pull request for `{spec_dir}` at {head}, {how}: {url}", "",
            "I will not try to correct it again by myself, and the pull request is not ready for review. When the "
            "check has passed, I will say so here."])
    if reason == "unobservable":
        return "\n".join([
            f"I cannot read the required checks of `main`, or their results at {head}, for the pull request for "
            f"`{spec_dir}`: {url}", "",
            "So I do not know whether it is ready for review, and I have not reported it ready. I have stopped "
            f"following it. When that is put right, ask again with `{asking or PHRASE + ' <issue>'}`."])
    return "\n".join([
        f"The branch `{branch_name}` or the pull request for `{spec_dir}` is no longer as this workflow left it at "
        f"{head}: {url}", "",
        "Someone else changed it. I have not taken that change over, I have not reported the pull request ready, "
        "and I have stopped following it."])


def milestone_comment(kind, run, detail=None):
    """Return the text of one milestone on the run's issue."""
    detail = detail or {}
    if kind == "pr_opened":
        return pr_opened_comment(run.spec_dir, run.branch["name"], run.pr["url"], len(run.commits))
    if kind == "ready_for_review":
        return ready_comment(run.spec_dir, run.branch["name"], run.pr["url"], detail)
    if kind == "readiness_pending":
        return readiness_pending_comment(run.spec_dir, run.pr["url"], detail)
    if kind == "blocker":
        return blocker_comment(run.spec_dir, run.branch["name"], run.pr["url"], detail,
                               again(run.repository, run.issue_number))
    raise ValueError(kind)


# --- on the branch ---------------------------------------------------------------

SUBJECT_TASKS = 4


def _one_line(value, limit=100):
    return " ".join(str(value).split())[:limit]


def commit_message(spec_dir, issue_number, task_ids, reference=None, follow_up=False):
    """Return the message of one published commit: the tasks, or the check or comment, it is for."""
    tasks = ", ".join(task_ids)
    shown = tasks if len(task_ids) <= SUBJECT_TASKS else \
        f"{', '.join(task_ids[:SUBJECT_TASKS])} and {len(task_ids) - SUBJECT_TASKS} more"
    if reference:
        (kind, value), = reference.items()
        value = _one_line(value)
        if kind == "check":
            subject, trailer = f"Correct {spec_dir} for the check {value}", f"Check: {value}"
        else:
            subject, trailer = f"Apply review comment {value} to {spec_dir}", f"Review-Comment: {value}"
    elif follow_up:
        subject, trailer = f"Follow up {shown} of {spec_dir}", f"Tasks: {tasks}"
    else:
        subject, trailer = f"Implement {shown} of {spec_dir}", f"Tasks: {tasks}"
    return f"{subject}\n\n{trailer}\nSpec: {spec_dir}\nRefs #{issue_number}"


# --- on the pull request ---------------------------------------------------------


def pull_title(spec_dir, issue_number):
    return f"Implement {spec_dir} (#{issue_number})"


def pull_body(run):
    """Return the pull request's description: what it implements, for which issue, and its commits' tasks."""
    lines = [f"Implements `{run.spec_dir}` for #{run.issue_number}.",
             "",
             "| Commit | For |",
             "|---|---|"]
    for held in run.commits:
        reference = held.get("correction_reference") or {}
        what = ", ".join(held.get("task_ids") or []) or ", ".join(f"{kind} {value}" for kind, value in reference.items())
        lines.append(f"| `{held['created_sha'][:7]}` | {what}{' (follow-up)' if held.get('follow_up') else ''} |")
    evidence = run.plan_evidence or {}
    lines += ["",
              f"The repository's `{TARGET_SKILL}` did the work on `{run.branch['name']}`, one commit for each task "
              "group."]
    if not (evidence.get("merge_result") == "pass" and evidence.get("tasks_result") == "pass"):
        lines.append("The Plan phase was unverified when this began, and the person who asked chose to proceed.")
    lines += ["",
              f"Opened by the `{COMMAND}` workflow, which follows the required checks and does not merge.",
              "",
              f"Refs #{run.issue_number}"]
    return "\n".join(lines)
