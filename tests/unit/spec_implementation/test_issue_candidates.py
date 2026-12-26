"""Which GitHub issue a work request names: read from the message alone, before anything is fetched.

Spec 004, FR-001 to FR-006 and FR-008, and the request-body contract
(`specs/004-github-issue-link-handling/contracts/slack-work-request.md`).
"""

import pytest

from common.spec_implementation import resolve

URL = "https://github.com/example/project/issues/42"
OTHER = "https://github.com/example/project/issues/99"
SELECTED = [("example", "project", 42)]


def found(body):
    """The distinct issues a request's body names, as (owner, repository, number)."""
    return [(c.owner, c.repo, c.number) for c in resolve.candidates(body)]


def asked(text):
    """The issues named by a whole message, introducer and all."""
    rest = resolve.assignment(text)
    assert rest is not None, text
    return found(rest)


# --- the introducer -------------------------------------------------------------


@pytest.mark.parametrize("text, rest", [
    (f"Please work on {URL}", URL),
    (f"please WORK on {URL}", URL),
    (f"  Please  work   on\n{URL}  ", URL),
    (f"sdd-implement {URL}", URL),
    ("Please work on", ""),
    ("sdd-implement", ""),
])
def test_both_introducers_lead_a_request_and_the_rest_is_its_body(text, rest):
    assert resolve.is_request(text)
    assert resolve.assignment(text) == rest


@pytest.mark.parametrize("text", [
    URL,                                         # a link alone is not a request
    f"Could you please work on {URL}",           # the phrase must lead the message
    f"I'd like you to look at {URL}",
    f"Please work onward with {URL}",            # a word boundary follows the phrase
    f"Please workon {URL}",
    f"sdd-implementation {URL}",
    f"SDD-IMPLEMENT {URL}",                      # the command is written as it always was
    f"what does sdd-implement do with {URL}?",
    "",
    None,
])
def test_anything_else_is_not_a_request(text):
    assert not resolve.is_request(text)
    assert resolve.assignment(text) is None


# --- the five presentations (FR-001 to FR-004) -----------------------------------


@pytest.mark.parametrize("body", [
    f"<{URL}|Fix the typo>",                     # 1. a labeled Slack link
    f"<{URL}|{OTHER}>",                          # 2. a displayed URL linked elsewhere
    URL,                                         # 3. a bare URL,
    f"<{URL}>",                                  #    in literal angle brackets,
    f"&lt;{URL}&gt;",                            #    and in escaped ones
    f"<{URL}|example/project#99>",               # 4. a displayed reference linked elsewhere
    "example/project#42",                        # 5. a plain reference
])
@pytest.mark.parametrize("introducer", ["Please work on", "sdd-implement"])
def test_each_supported_presentation_selects_the_issue_it_points_at(introducer, body):
    assert asked(f"{introducer} {body}") == SELECTED


@pytest.mark.parametrize("body", [
    f"<{URL}|Fix the typo> when you can, thanks!",
    f"the checkout bug ({URL}) before Friday",
    f"this one:\n{URL}\nplease",
    f"&lt;{URL}|Fix the typo&gt;",
    f"<@U0SOMEONE> said example/project#42 is next",
])
def test_prose_around_a_reference_changes_nothing(body):
    assert found(body) == SELECTED


# --- the destination wins, and a label is never read (FR-002) ---------------------


@pytest.mark.parametrize("body", [
    "<https://github.com/example/project/pull/42|example/project#42>",
    f"<https://github.com/example/project/pull/42|{URL}>",
    f"<https://github.com/example/project|{URL}>",
    f"<https://example.com/elsewhere|{URL}>",
    f"<https://github.com/example/project/issues/42/extra|{URL}>",
    f"<http://github.com/example/project/issues/42|{URL}>",
    f"&lt;https://github.com/example/project/pull/42|example/project#42&gt;",
    "<@U0SOMEONE|example/project#42>",
    "<#C0123|example/project#42>",
])
def test_a_link_to_something_else_is_not_replaced_by_what_its_label_says(body):
    assert found(body) == []


def test_a_label_never_adds_a_second_issue():
    assert found(f"<{URL}|example/project#99> and <{URL}|{OTHER}>") == SELECTED
    # A link that is not an issue, labeled like one, beside a real one: one issue, not two.
    assert found(f"{URL} and <https://github.com/example/project/pull/7|example/project#7>") == SELECTED


# --- a bare URL's shape (FR-003, FR-008) ------------------------------------------


@pytest.mark.parametrize("url", [
    URL + "/",
    URL + "?notification_referrer_id=abc&x=1",
    URL + "#issuecomment-1234",
    URL + "/?a=b#issuecomment-1",
    URL + "?",
    "https://GitHub.com/Example/Project/issues/42",
    "HTTPS://github.com/example/project/issues/42",
])
def test_one_slash_a_query_a_fragment_and_case_do_not_change_the_issue(url):
    for body in (url, f"<{url}>", f"<{url}|label>", f"&lt;{url}&gt;"):
        assert [(o.lower(), r.lower(), n) for o, r, n in found(body)] == SELECTED, body


@pytest.mark.parametrize("url", [
    URL + "//",
    URL + "/extra",
    URL + "/comments",
    URL + ".extra",
    URL + "extra",
    "https://github.com/example/project/issues/042",
    "https://github.com/example/project/issues/0",
    "https://github.com/example/project/issues/12345678901",
    "https://github.com/example/project/issues/",
    "https://github.com/example/project/issues",
    "https://github.com/example/project/pull/42",
    "https://github.com/example/project/issue/42",
    "https://github.com/example/issues/42",
    "https://github.com/example/project/tree/main/issues/42",
    "https://github.com//project/issues/42",
    "https://github.com/example/../issues/42",
    "https://github.com/example/./issues/42",
    "https://github.com/-example/project/issues/42",
    "https://github.com/" + "e" * 40 + "/project/issues/42",
    "https://github.com/example/" + "p" * 101 + "/issues/42",
    "https://github.com/example/pro%6Aect/issues/42",
    "http://github.com/example/project/issues/42",
    "https://www.github.com/example/project/issues/42",
    "https://api.github.com/repos/example/project/issues/42",
    "https://github.com.evil.test/example/project/issues/42",
    "https://github.com@evil.test/example/project/issues/42",
    "https://user@github.com/example/project/issues/42",
    "https://user:pass@github.com/example/project/issues/42",
    "https://github.com:443/example/project/issues/42",
    "https://github.com:8443/example/project/issues/42",
    "https://evil.test/github.com/example/project/issues/42",
    "https://evil.test/?u=https://github.com/example/project/issues/42",
    "https://evil.test/#example/project#42",
    "https://gitlab.com/example/project/issues/42",
    "ftp://github.com/example/project/issues/42",
    "xhttps://github.com/example/project/issues/42",
])
def test_a_url_of_any_other_shape_names_no_issue_and_nothing_inside_it_is_read(url):
    for body in (url, f"<{url}>", f"<{url}|example/project#42>", f"&lt;{url}&gt;", f"see {url} please"):
        assert found(body) == [], body


@pytest.mark.parametrize("body", [
    f"{URL}.",
    f"{URL}. Thanks",
    f"({URL})",
    f"{URL}, then tell me",
    f"{URL}!",
    f"is it {URL}?",
    f"\"{URL}\"",
    f"{URL}).",
])
def test_punctuation_that_ends_a_sentence_is_not_part_of_a_bare_url(body):
    assert found(body) == SELECTED


def test_a_period_ends_the_sentence_but_more_path_is_another_address():
    # The pair the tasks name (T003): only the first is issue 42.
    assert found(f"Please look. {URL}.") == SELECTED
    assert found(f"{URL}.extra") == []
    assert asked(f"Please work on {URL}.") == SELECTED
    assert asked(f"Please work on {URL}.extra") == []


# --- the plain reference (FR-004) -------------------------------------------------


@pytest.mark.parametrize("body", [
    "example/project#42",
    "example/project#42.",
    "example/project#42. extra",
    "example/project#42.extra",
    "example/project#42, please",
    "(example/project#42)",
    "example/project#42!",
    "example/project#42?",
    "it is example/project#42",
    "`example/project#42`",
    "*example/project#42*",
])
def test_a_plain_reference_stands_alone_and_may_end_a_sentence(body):
    assert found(body) == SELECTED


@pytest.mark.parametrize("body", [
    "example/project#42extra",
    "example/project#42_x",
    "example/project#042",
    "example/project#0",
    "example/project#12345678901",
    "example/project#",
    "example/project #42",
    "example/project# 42",
    "#42",
    "project#42",
    "issue #42 in example/project",
    "a/example/project#42",
    "x.example/project#42",
    "me@example/project#42",
    "example/project/sub#42",
    "example/..#42",
    "example/.#42",
    "-example/project#42",
    "example/project#42/files",
    "example/project#42#43",
    "example/project:specs/004-github-issue-link-handling",
    "specs/004-github-issue-link-handling/spec.md",
    "specs/004-github-issue-link-handling",
    "example/project/specs/004#42",
])
def test_part_of_a_longer_token_a_bare_number_and_a_spec_path_are_not_references(body):
    assert found(body) == []


# --- one issue, however often and however it is written (FR-006, FR-008) -----------


def test_the_same_issue_written_many_ways_is_one_issue():
    body = (f"{URL} or {URL}/ or <{URL}?a=1|the ticket> or {URL}#issuecomment-9 or "
            f"https://github.com/Example/PROJECT/issues/42 or Example/Project#42 or &lt;{URL}&gt;")
    assert found(body) == SELECTED  # the first spelling is the one kept


def test_different_issues_are_each_counted_once_in_the_order_written():
    body = f"example/project#42, {OTHER}, <https://github.com/other/thing/issues/42|it>, example/project#42"
    assert found(body) == [("example", "project", 42), ("example", "project", 99), ("other", "thing", 42)]


def test_the_same_number_in_another_repository_is_another_issue():
    assert len(found("example/project#42 example/other#42 another/project#42")) == 3


# --- a request is for one issue (FR-005, FR-006) -----------------------------------


def test_one_issue_makes_a_request_for_it_and_nothing_else_in_the_message_matters():
    request = resolve.parse(f"Please work on <{URL}|example/project#99>, not specs/another or example/project:specs/another")
    assert (request.owner, request.repo, request.issue_number, request.spec_dir) == ("example", "project", 42, None)
    assert request.slug == "example/project"


@pytest.mark.parametrize("text", [
    "Please work on",
    "Please work on the checkout",
    "Please work on specs/004-github-issue-link-handling/spec.md",
    "sdd-implement example/project:specs/checkout-flow",
    "Please work on <https://github.com/example/project/pull/42|example/project#42>",
    "sdd-implement #42",
])
def test_no_issue_is_missing_and_a_spec_is_not_an_issue(text):
    with pytest.raises(resolve.Missing):
        resolve.parse(text)


@pytest.mark.parametrize("text", [
    f"Please work on {URL} and {OTHER}",
    f"Please work on <{URL}|one> or example/other#42",
    "sdd-implement example/project#1 example/project#2",
])
def test_more_than_one_issue_is_ambiguous(text):
    with pytest.raises(resolve.Ambiguous):
        resolve.parse(text)


def test_missing_and_ambiguous_are_both_not_a_request_that_can_be_acted_on():
    assert issubclass(resolve.Missing, resolve.Invalid) and issubclass(resolve.Ambiguous, resolve.Invalid)
    with pytest.raises(resolve.Invalid):
        resolve.parse(URL)  # no introducer: not a request at all


# --- what a candidate carries (data-model.md) --------------------------------------


def test_a_span_records_how_the_reference_was_written():
    body = f"<{URL}|Fix the typo> {OTHER}/ &lt;{URL}&gt; example/project#7 <https://example.com|x>"
    spans = resolve.spans(body)
    assert [(s.representation, s.destination, s.label) for s in spans] == [
        ("labeled_link", URL, "Fix the typo"),
        ("bare_url", OTHER + "/", None),
        ("wrapped_url", URL, None),
        ("shorthand", None, None),
        ("labeled_link", "https://example.com", "x"),
    ]
    assert [s.candidate.number if s.candidate else None for s in spans] == [42, 99, 42, 7, None]
    assert body[spans[0].start:spans[0].end] == f"<{URL}|Fix the typo>"
    assert body[spans[3].start:spans[3].end] == "example/project#7"
    assert spans[0].candidate.key == ("example", "project", 42)
    assert resolve.candidates("Example/Project#42")[0].key == ("example", "project", 42)


@pytest.mark.parametrize("owner", ["ExampleOrg", "Acme", "someone-else"])
def test_what_a_message_names_does_not_depend_on_whose_repository_it_is(owner):
    # Spec 007: there is no list of repositories. Zero, one and two are told apart the same way for any owner.
    assert resolve.parse(f"Please work on {owner}/shop#7").slug == f"{owner}/shop"
    with pytest.raises(resolve.Missing):
        resolve.parse(f"Please work on {owner}/shop:specs/checkout-flow")
    with pytest.raises(resolve.Ambiguous):
        resolve.parse(f"Please work on {owner}/shop#7 and Other/shop#7")
