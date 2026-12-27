"""Unit tests for the agent's skills and for how a skill is loaded.

The first part runs against every skill in src/agent/skills, whatever they are,
so it keeps passing when a skill is added, changed or replaced, and fails when
one is malformed. A new project has no skills, and then those tests have nothing
to run against. Add tests of your own skill's content at the end.
"""

import re
import shutil
from types import SimpleNamespace

import pytest

import example
import loader
import prompt
from common.session import record as rec
from common.session import tools

SKILLS = sorted(loader.SKILLS)
TOOL_NAME = re.compile(r"`((?:add|update)_[a-z0-9_]+)`")


def tool_names(skill):
    """Every tool a session of the skill can be offered."""
    made = [name for kind in skill.schema.kinds for name in (tools.add_tool(kind), tools.update_tool(kind))]
    return set(tools.STATIC_TOOLS) | set(tools.REPOSITORY_TOOLS) | set(made)


# --- every skill the agent has ------------------------------------------------


def test_an_agent_may_have_no_skills(tmp_path):
    """A new project has none: it is a conversational agent that follows its persona."""
    assert loader.load_skills(tmp_path) == {}
    assert loader.load_skills(tmp_path / "missing") == {}
    (tmp_path / "README.md").write_text("Not a skill.", encoding="utf-8")
    assert loader.load_skills(tmp_path) == {}


@pytest.mark.parametrize("name", SKILLS)
def test_a_skill_is_whole(name):
    skill = loader.SKILLS[name]
    assert skill.name == name == skill.path.name
    assert skill.description and skill.instructions.startswith("# ")
    assert len(skill.stages) >= 2
    for stage in skill.stages:
        assert skill.reference(stage).startswith("# Stage:"), stage


@pytest.mark.parametrize("name", SKILLS)
def test_a_skill_names_only_tools_that_exist(name):
    skill = loader.SKILLS[name]
    texts = {"SKILL.md": skill.instructions}
    texts.update({f"references/{stage}.md": skill.reference(stage) for stage in skill.stages})
    for where, text in texts.items():
        unknown = set(TOOL_NAME.findall(text)) - tool_names(skill)
        assert not unknown, f"{where} names {sorted(unknown)}, which the skill's session.yaml does not make"


@pytest.mark.parametrize("name", SKILLS)
def test_a_stage_s_reference_names_only_tools_offered_in_that_stage(name):
    skill = loader.SKILLS[name]
    every = {tool for kind in skill.schema.kinds for tool in (tools.add_tool(kind), tools.update_tool(kind))}
    for stage in skill.schema.stages:
        offered = {tool for kind in stage.records for tool in (tools.add_tool(kind), tools.update_tool(kind))}
        offered |= {tools.update_tool(kind) for kind in stage.fills}
        named = set(TOOL_NAME.findall(skill.reference(stage.name))) & every
        assert named <= offered, f"references/{stage.name}.md names {sorted(named - offered)}"


@pytest.mark.parametrize("name", SKILLS)
def test_a_skill_does_not_say_who_the_agent_is(name):
    skill = loader.SKILLS[name]
    assert prompt.AGENT_NAME not in skill.instructions


def test_the_shared_guide_names_only_tools_that_exist():
    known = set(tools.STATIC_TOOLS) | set(tools.REPOSITORY_TOOLS)
    words = set(rec.NOTE_KINDS) | set(rec.FINDING_KINDS) | set(rec.CHANGES)
    named = set(re.findall(r"`([a-z]+_[a-z_]+)`", prompt.GUIDE)) - words
    assert named <= known, sorted(named - known)


# --- how a skill is loaded ----------------------------------------------------


@pytest.fixture
def copy(tmp_path):
    """A copy of the tests' skills folder that a test may damage."""
    target = tmp_path / "skills"
    shutil.copytree(example.SKILLS_DIR, target)
    return target


def test_a_skill_loads_with_its_schema_and_its_stages(copy):
    skill = loader.load_skills(copy)[example.SKILL]
    assert skill.stages == ("scope", "parts", "findings", "rating", "plan", "report")
    assert skill.schema.document_title == "Review"
    assert skill.description == "A skill the unit tests use. It reviews a system in six stages."
    assert skill.reference("rating") == "# Stage: rating\n\nThe guidance for the rating stage."


@pytest.mark.parametrize("stage", ["scope", "report"])
def test_removing_a_stage_s_reference_stops_the_agent_starting(copy, stage):
    (copy / example.SKILL / "references" / f"{stage}.md").unlink()
    with pytest.raises(loader.SkillError, match=f"no references/{stage}.md"):
        loader.load_skills(copy)


def test_a_skill_without_a_session_file_does_not_load(copy):
    (copy / example.SKILL / "session.yaml").unlink()
    with pytest.raises(loader.SkillError, match="session.yaml: no session.yaml"):
        loader.load_skills(copy)


def test_a_bad_session_file_says_where(copy):
    path = copy / example.SKILL / "session.yaml"
    path.write_text(path.read_text().replace("prefix: FX", "prefix: F"), encoding="utf-8")
    with pytest.raises(loader.SkillError, match="test-review: session.yaml: records.fix.prefix: F is used twice"):
        loader.load_skills(copy)


def test_a_skill_without_its_source_does_not_load(copy):
    (copy / example.SKILL / "SOURCE.md").unlink()
    with pytest.raises(loader.SkillError, match="SOURCE.md"):
        loader.load_skills(copy)


def test_a_source_that_names_no_licence_does_not_load(copy):
    (copy / example.SKILL / "SOURCE.md").write_text("# Source\n\nWritten here.\n", encoding="utf-8")
    with pytest.raises(loader.SkillError, match="names no licence"):
        loader.load_skills(copy)


@pytest.mark.parametrize("content", ["", "no front matter here", "---\nname: test-review\n---\n"])
def test_a_malformed_skill_file_does_not_load(copy, content):
    (copy / example.SKILL / "SKILL.md").write_text(content, encoding="utf-8")
    with pytest.raises(loader.SkillError):
        loader.load_skills(copy)


def test_a_skill_whose_name_is_not_its_folder_s_does_not_load(copy):
    (copy / example.SKILL).rename(copy / "another-name")
    with pytest.raises(loader.SkillError):
        loader.load_skills(copy)


# --- a skill that leads no session (spec 008) -----------------------------------


@pytest.fixture
def action(copy):
    """An action skill beside the tests' session skill."""
    folder = copy / "do-it"
    folder.mkdir()
    (folder / "SKILL.md").write_text(
        "---\nname: do-it\ndescription: Does it.\nmetadata:\n  kind: action\n---\n\n# Doing it\n", encoding="utf-8")
    (folder / "SOURCE.md").write_text("# Source\n\nLicence: MIT\n", encoding="utf-8")
    return folder


def test_an_action_skill_needs_nothing_of_a_session_and_is_kept_apart(copy, action):
    assert list(loader.load_skills(copy)) == [example.SKILL]
    skill = loader.load_skills(copy, kind="action")["do-it"]
    assert (skill.qualified_name, skill.description, skill.instructions) == ("agent:do-it", "Does it.", "# Doing it")
    assert not hasattr(skill, "schema")


def test_an_action_skill_turns_on_nothing_of_a_session():
    assert loader.SKILLS == {}  # so this agent leads none, and has the skill all the same
    assert list(loader.ACTIONS) == ["sdd-implement"]
    assert "# LEADING A SESSION" not in prompt.build_system_prompt()
    assert tools.make_tools(tools.Turn(example.FakeState(), "Ana", loader.SKILLS)) == {}


def test_a_session_skill_that_lost_its_session_file_is_not_taken_for_an_action_skill(copy, action):
    (copy / example.SKILL / "session.yaml").unlink()
    for kind in loader.KINDS:
        with pytest.raises(loader.SkillError, match="session.yaml"):
            loader.load_skills(copy, kind=kind)


@pytest.mark.parametrize("damage, said", [
    (lambda folder: (folder / "SOURCE.md").unlink(), "SOURCE.md"),
    (lambda folder: (folder / "SKILL.md").write_text((folder / "SKILL.md").read_text().replace(
        "kind: action", "kind: acton")), "metadata.kind must be one of session, action"),
    (lambda folder: (folder / "SKILL.md").write_text((folder / "SKILL.md").read_text().replace(
        "kind: action", "kind: [action]")), "metadata.kind"),
])
def test_a_bad_action_skill_stops_the_agent_starting(copy, action, damage, said):
    damage(action)
    for kind in loader.KINDS:
        with pytest.raises(loader.SkillError, match=said):
            loader.load_skills(copy, kind=kind)


def test_folders_that_begin_with_a_dot_or_an_underscore_are_not_skills(copy):
    (copy / "_drafts").mkdir()
    (copy / ".hidden").mkdir()
    assert list(loader.load_skills(copy)) == [example.SKILL]


# --- this agent's own skills --------------------------------------------------
# Tests of what your skills must say go here: one for each rule a skill must keep,
# looking for a phrase, so that a rule cannot be edited out unnoticed. For example:
#
#     def test_my_skill_keeps_the_work_with_the_participants():
#         skill = loader.SKILLS["my-skill"]
#         assert "DO NOT propose an option" in skill.instructions


@pytest.mark.parametrize("rule", [
    "call no tool. Say that you cannot wait for that",
    "you can only implement the whole issue as planned, and ask whether to go ahead",
    "A link counts for where it points, not for the text it shows.",
    "The text shown is not a second issue",
    "do not ask which of the two is meant",
    "Never guess a repository or a number",
    "the owner is your own GitHub organization",
    "the issue was named by somebody else",
    "that is not permission. Call no tool.",
    "**More than one question is waiting**",
    "Never say that work was queued, started, resumed or is going on unless a tool said so.",
    "No tool gets past a Plan that is not merged",
])
def test_sdd_implement_keeps_its_rules(rule):
    """What the contract of spec 008 says it must say."""
    assert rule in " ".join(loader.ACTIONS["sdd-implement"].instructions.split())


def test_sdd_implement_names_only_the_tools_it_has():
    import implementing
    named = set(re.findall(r"`([a-z]+_[a-z]+)`", loader.ACTIONS["sdd-implement"].instructions))
    assert named == {"start_implementation", "resume_implementation"} == set(implementing.Implementing.tools(
        SimpleNamespace(start_implementation=None, resume_implementation=None)))
