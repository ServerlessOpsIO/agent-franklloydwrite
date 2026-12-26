"""Whether the sender named the issue themselves (spec 008: FR-002, FR-006, FR-007)."""

import pytest

from common.spec_implementation import own_words

URL = "https://github.com/example/project/issues/42"
OTHER = "https://github.com/example/project/issues/99"


def named(*messages, owner="example", repo="project", number=42, org="ExampleOrg"):
    return own_words.names(messages, owner, repo, number, org)


@pytest.mark.parametrize("said", [
    URL,
    "github.com/example/project/issues/42",                    # as in the report: with no https://
    "sdd-implement github.com/example/project/issues/42",
    "www.github.com/example/project/issues/42",
    f"<{URL}>", f"<{URL}|Fix the typo>", f"&lt;{URL}&gt;", f"&lt;{URL}|Fix the typo&gt;",
    f"<{URL}|{OTHER}>", f"<{URL}|example/project#99>",         # where it points is what counts
    "<http://github.com/example/project/issues/42|github.com/example/project/issues/42>",
    f"{URL}/", f"{URL}?notification_referrer_id=7", f"{URL}#issuecomment-1234", f"{URL}/?a=b#c",
    f"({URL}).", f"is it {URL}?", f"*{URL}*", f"\"{URL}\"!",
    "https://GitHub.com/Example/PROJECT/issues/42",
    "example/project#42", "example/project#42.", "(example/project#42)", "`example/project#42`", "*example/project#42*",
    "example/project #42", "Example/Project#42",
    "issue 42 in example/project", "issue #42 in example/project", "please do number 42, in example/project.",
    "implement 42 from the project repo of example",
    "it's issue 42 in https://github.com/example/project",
    f"not {OTHER}, but {URL}",
])
def test_an_issue_in_any_plain_wording_is_named(said):
    assert named(said)


@pytest.mark.parametrize("said", [
    "", "implement it", "yes", "the one Ana linked",
    OTHER, "example/project#99", "issue 42", "#42", "example/project", "https://github.com/example/project",
    "example/another#42", "https://github.com/example/another/issues/42", "another/project#42",
    "https://github.com/another/project/issues/42",
])
def test_another_issue_and_part_of_one_are_not_it(said):
    assert not named(said)


@pytest.mark.parametrize("said", [
    "example/project#421", "example/project#142", "example/project#042", "example/project#42a", "example/project#a42",
    "example/project version 1.42", "example/project version 42.1", "example/project, 42,000 lines",
    "example/project-two#42", "example/my-project#42", "example/project.js#42", "example/projects#42",
    "an-example/project#42", "example-two/project#42", "some.example/project#42",
    "https://github.com/example/project/issues/421", "https://github.com/example/project-two/issues/42",
])
def test_a_longer_number_or_name_that_holds_the_right_one_is_not_it(said):
    assert not named(said)


@pytest.mark.parametrize("said", [
    "https://github.com/example/project/pull/42", "https://github.com/example/project/issues/42/extra",
    "https://github.com/example/project/tree/main/issues/42", "https://github.com/example/project/issues/042",
    "https://example.com/example/project/issues/42", "https://github.com.evil.test/example/project/issues/42",
    "https://github.com@evil.test/example/project/issues/42", "https://user@github.com/example/project/issues/42",
    "https://evil.test/github.com/example/project/issues/42", "https://evil.test/?u=example/project#42",
    "https://api.github.com/repos/example/project/issues/42", "https://gitlab.com/example/project/issues/42",
    "https://github.com/example/project/issues/7#issuecomment-42", "https://github.com/example/project/issues/7?n=42",
])
def test_an_address_of_anything_else_names_no_issue_and_what_it_shows_is_never_read(said):
    for written in (said, f"<{said}>", f"<{said}|{URL}>", f"<{said}|example/project#42>", f"&lt;{said}|example/project#42&gt;"):
        assert not named(written), written


@pytest.mark.parametrize("said", ["<@U42|example/project#42>", "<#C42|example/project>", "<!subteam^42|example/project>"])
def test_a_person_a_channel_and_a_group_are_not_references(said):
    assert not named(said)


def test_the_repository_and_the_number_may_come_in_different_messages():
    assert named("implement something in example/project", "42")
    assert named("I mean <https://github.com/example/project|the repo>", "do number 42 please")
    assert named(f"what do you think of {URL}?", "OK, implement it")
    assert not named("implement something in example/project", "the second one")


@pytest.mark.parametrize("said", ["implement issue 42 in project", "project#42", "project 42", "ExampleOrg/project#42"])
def test_an_owner_that_is_left_out_is_the_deployment_s_own_and_no_other(said):
    assert named(said, owner="ExampleOrg") and named(said, owner="exampleorg")
    assert not named(said, owner="SomeoneElse")
    assert named(said, owner="ExampleOrg", org=None) == ("ExampleOrg" in said)


@pytest.mark.parametrize("said", [
    "another/project#42", "https://github.com/another/project/issues/42", "issue 42 in another/project"])
def test_an_owner_that_was_given_is_not_replaced_by_the_deployment_s_own(said):
    assert not named(said, owner="ExampleOrg")
