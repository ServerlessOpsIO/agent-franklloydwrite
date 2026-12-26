"""The tools of the skill `sdd-implement`: how a person's request reaches the workflow.

The model reads what a person wrote and decides whether it asks for work, and
for which issue. It then calls one of two tools, with the owner, the
repository and the issue's number as values of their own. Everything else is
settled here and in the workflow, whatever the model was told or believes:

- who is asking is taken from the assertion the Slack ingress signed, and from
  nothing else in the payload. Any verified member of the workspace may ask;
- the issue must be one they named themselves, in this message or a recent one
  of theirs in this conversation (`own_words`). What others wrote, and what
  Slack attached, never supplies it. The words looked at are the signed ones;
- one message hands over once.

Some answers go back to the model, which then asks the person: the values make
no sense, or the person did not name that issue. Every other answer is the
workflow's, or a refusal of one who cannot be verified. That text is the whole
reply the person gets, word for word: the model's own words are not sent, and
neither a failure of the model nor of keeping the conversation takes it away.
A fault in the workflow is raised once the model is done (`settle`), so that
nobody is told of an outcome there was not.

This module exists for a message only where the workflow is turned on. In a
conversation the workflow only reads GitHub, with a token that can only read,
and writes the run's record.
"""

import time

import common.spec_implementation as si
import implementation
import loader
from common.spec_implementation import identity, logs, nudge, own_words, resolve

NOT_VERIFIED_TEXT = ("I take on work only when I can verify who is asking, and here I cannot. "
                     "I have read and changed nothing.")
NO_WORDS_TEXT = ("I take on work only from a message whose own words reach me verified, and here they did not. "
                 "I have read and changed nothing.")

# What the model is told when a call came to nothing. It answers the person itself.
ALREADY = "Not done. The workflow has already replied to this message. Call nothing more."
MALFORMED = ("Not done, and nothing was read. That is not an issue on GitHub: give the owner, the repository's name "
             "and the issue's number, each by itself. If you do not have all three, ask the person for what is missing.")
NOT_NAMED = ("Not done, and nothing was read. This person has not named that issue in their own recent messages here. "
             "Ask them which issue they mean: its repository and its number.")
REPLIED = ("The workflow has replied. This goes to the person as it is, in place of your reply. "
           "Call nothing more.\n\n{text}")
FAULT = "That failed because of a fault. The person is told so. Call nothing more."

KEY_WORDS = "sendersWords"  # where the agent's state keeps what verified senders wrote
WORDS_KEPT = 20             # of one conversation, whoever wrote them

DUE_NOW = ("queued", "resumed")  # answers that leave a run with something to do at once

QUESTIONS = {
    "stopped_work": "whether to go on with an implementation that exists and has stopped",
    "pending_checks": "whether to follow a pull request again whose checks were pending too long",
}


class Implementing:
    """What the skill needs for one message: who is asking, what they wrote, and what came of it."""

    def __init__(self, payload, session_id, state, org="", now=None):
        self.org = org
        self.reply = None      # the text that is the whole reply, once there is one
        self.fault = None      # what the workflow failed with, if it did
        self.last = None       # (tool, outcome code) of the last call
        self.requester = None
        try:
            self.requester = identity.verify(payload, session_id, identity.secret(),
                                             time.time() if now is None else now)
        except identity.Unverified:
            pass
        self.words = self._keep(state)
        self.waiting = self._look()

    def _keep(self, state):
        """Add what the sender wrote to what the conversation keeps, and return all they wrote themselves."""
        kept = list(state.get(KEY_WORDS) or [])
        if self.requester is None:
            return []
        if self.requester.said is not None:
            kept = (kept + [{"principal": self.requester.principal, "said": self.requester.said}])[-WORDS_KEPT:]
            state.set(KEY_WORDS, kept)
        return [entry["said"] for entry in kept if entry["principal"] == self.requester.principal]

    def _look(self):
        """Return what waits for this sender's answer, or None when that could not be looked up."""
        if self.requester is None:
            return []
        try:
            return [item for item, _ in implementation.workflow().store.waiting(self.requester.principal)]
        except Exception as error:  # a conversation about something else must not fail for this
            logs.outcome("waiting_not_read", error=type(error).__name__)
            return None

    # --- what the model is told ---------------------------------------------------

    @property
    def skills(self):
        return (loader.ACTIONS[si.COMMAND],)

    def context(self):
        """Return what the model is told with this message."""
        told = [f"Your own GitHub organization is {self.org}. It is the owner that is meant when a person who asks "
                f"for an issue names a repository and no owner."] if self.org else []
        if self.waiting is None:
            told.append("Whether a question of the implementation workflow is waiting for this person could not be "
                        "looked up.")
        elif not self.waiting:
            told.append("No question of the implementation workflow is waiting for the person who wrote this message.")
        else:
            told.append("These questions of the implementation workflow are waiting for the person who wrote this "
                        "message:")
            for item in self.waiting:
                here = item.get("reply_context") == self.requester.reply_context
                told.append(f"- {item['repository']}, issue {item['issue_number']} ({item['spec_dir']}): "
                            f"{QUESTIONS[item['kind']]}. Asked {'in this conversation' if here else 'elsewhere'}.")
        return "# IMPLEMENTING AN ISSUE\n\n" + "\n".join(told)

    def log(self):
        """Return the request's log fields: the route, the tool and the outcome. No text, and no issue."""
        if self.last is None:
            return {}
        return {"route": si.COMMAND, "tool": self.last[0], "outcome": self.last[1]}

    # --- the tools ----------------------------------------------------------------

    def tools(self):
        return {"start_implementation": self.start_implementation,
                "resume_implementation": self.resume_implementation}

    def start_implementation(self, owner: str, repo: str, issue_number: int) -> str:
        """Ask the workflow to implement one GitHub issue, whole and now. Use only when the person asked for that, and named the issue themselves.

        Args:
            owner: The owner of the repository on GitHub. When the person left it out, your own organization.
            repo: The repository's name, without its owner.
            issue_number: The issue's number.
        """
        return self._call("start_implementation", owner, repo, issue_number)

    def resume_implementation(self, owner: str, repo: str, issue_number: int) -> str:
        """Tell the workflow that the person plainly said yes to its question about an implementation that exists. Use only for a question you were told is waiting for them.

        Args:
            owner: The owner of the repository the question is about.
            repo: The repository's name, without its owner.
            issue_number: The number of the issue the question is about.
        """
        return self._call("resume_implementation", owner, repo, issue_number)

    def _call(self, tool, owner, repo, issue_number):
        if self.reply is not None or self.fault is not None:
            return ALREADY  # and what came of the first call stays what is logged
        starting = tool == "start_implementation"
        try:
            request = resolve.named(owner, repo, issue_number)
        except resolve.Invalid:
            return self._told(tool, "malformed", MALFORMED)
        if self.requester is None:
            return self._replied(tool, "not_verified", NOT_VERIFIED_TEXT)
        if self.requester.said is None:
            return self._replied(tool, "not_verified", NO_WORDS_TEXT)
        if starting and not own_words.names(self.words, owner, repo, issue_number, self.org):
            return self._told(tool, "not_named", NOT_NAMED)
        try:
            workflow = implementation.workflow()
            outcome = (workflow.request if starting else workflow.resume)(request, self.requester)
        except Exception as fault:
            self.last, self.fault = (tool, "error"), fault
            return FAULT
        if outcome.code in DUE_NOW:
            nudge.send()  # so that it is begun now. Without it, the schedule finds it
        return self._replied(tool, outcome.code, outcome.text)

    def _told(self, tool, code, text):
        self.last = (tool, code)
        return text

    def _replied(self, tool, code, text):
        self.last, self.reply = (tool, code), text
        return REPLIED.format(text=text)

    @property
    def settled(self):
        """Whether the person's reply no longer depends on what the model says."""
        return self.reply is not None or self.fault is not None
