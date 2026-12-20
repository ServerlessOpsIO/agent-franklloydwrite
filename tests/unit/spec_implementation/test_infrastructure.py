"""The workflow's infrastructure: off by default, and each part with only what it needs."""

import json
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]
MINE = ("Spec", "ServeSpec", "FollowSpec")


class _Tags(yaml.SafeLoader):
    pass


def _tag(loader, suffix, node):
    if isinstance(node, yaml.ScalarNode):
        value = loader.construct_scalar(node)
    elif isinstance(node, yaml.SequenceNode):
        value = loader.construct_sequence(node, deep=True)
    else:
        value = loader.construct_mapping(node, deep=True)
    return {suffix: value}


_Tags.add_multi_constructor("!", _tag)


@pytest.fixture(scope="module")
def template():
    return yaml.load((ROOT / "template.yaml").read_text(), Loader=_Tags)


@pytest.fixture(scope="module")
def mine(template):
    return {name: resource for name, resource in template["Resources"].items() if name.startswith(MINE)}


def test_the_workflow_is_off_unless_it_is_turned_on_and_fully_set_up(template):
    parameters = template["Parameters"]
    assert parameters["SpecImplementationEnabled"]["Default"] == "false"
    assert parameters["SpecRunnerTag"]["Default"] == ""
    needed = json.dumps(template["Conditions"]["ImplementSpecs"])
    # It acts as the agent's own GitHub App, so it needs that app set up, and nothing of its own.
    for name in ("SpecImplementationEnabled", "PublishToGitHub", "SpecRunnerTag"):
        assert name in needed


def test_the_workflow_has_no_github_app_of_its_own(template, mine):
    text = (ROOT / "template.yaml").read_text() + (ROOT / "cfn-parameters.json").read_text()
    for gone in ("SpecImplementationAppClientId", "SpecImplementationAppPrivateKey", "SpecImplementationAppKeyStore",
                 "SPEC_IMPLEMENTATION_APP_CLIENT_ID", "SPEC_IMPLEMENTATION_APP_KEY_SECRET_ARN"):
        assert gone not in text
    for name in ("ServeSpecRunnerFunction", "FollowSpecImplementationFunction"):
        variables = template["Resources"][name]["Properties"]["Environment"]["Variables"]
        assert "GITHUB_APP_CLIENT_ID" in variables and "GITHUB_APP_KEY_SECRET_ARN" in variables


def test_no_list_of_repositories_or_of_people_is_configured(template):
    text = (ROOT / "template.yaml").read_text() + (ROOT / "cfn-parameters.json").read_text()
    for gone in ("SpecImplementationRepositories", "SpecImplementationPrincipals",
                 "SPEC_IMPLEMENTATION_REPOSITORIES", "SPEC_IMPLEMENTATION_PRINCIPALS"):
        assert gone not in text


def test_every_resource_of_the_workflow_exists_only_where_it_is_on(mine):
    assert len(mine) > 20
    for name, resource in mine.items():
        assert resource.get("Condition") == "ImplementSpecs", name


def test_what_the_rest_of_the_stack_is_given_is_absent_where_it_is_off(template):
    resources = template["Resources"]
    for holder in (resources["AgentRuntime"]["Properties"]["EnvironmentVariables"],
                   resources["AnswerSlackMessageFunction"]["Properties"]["Environment"]["Variables"]):
        for name, value in holder.items():
            if name.startswith("SPEC_"):
                assert value["If"][0] == "ImplementSpecs" and value["If"][2] == {"Ref": "AWS::NoValue"}, name
    for name, resource in resources.items():
        if not name.startswith(MINE) and resource.get("Condition") != "ImplementSpecs":
            for found in _refs(resource):
                assert not found.startswith(MINE) or _guarded(resource, found), (name, found)


def _refs(node):
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "Ref" and isinstance(value, str):
                yield value
            elif key == "GetAtt" and isinstance(value, str):
                yield value.split(".")[0]
            else:
                yield from _refs(value)
    elif isinstance(node, list):
        for item in node:
            yield from _refs(item)


def _guarded(node, name):
    """Say whether every mention of a resource is inside an If on the workflow's condition."""
    def walk(part, inside):
        if isinstance(part, dict):
            if "If" in part and part["If"][0] in ("ImplementSpecs", "ImplementSpecsFromSlack"):
                return walk(part["If"][1], True) and walk(part["If"][2], inside)
            return all(walk(value, inside) for value in part.values()) and (
                inside or name not in (part.get("Ref"), str(part.get("GetAtt", "")).split(".")[0]))
        if isinstance(part, list):
            return all(walk(item, inside) for item in part)
        return True
    return walk(node, False)


def test_the_runner_s_role_allows_nothing(mine):
    role = mine["SpecRunnerTaskRole"]["Properties"]
    assert set(role) == {"AssumeRolePolicyDocument"}
    definition = mine["SpecRunnerTaskDefinition"]["Properties"]
    assert definition["TaskRoleArn"] == {"GetAtt": "SpecRunnerTaskRole.Arn"}
    [container] = definition["ContainerDefinitions"]
    assert "Secrets" not in container and "Environment" not in container  # nothing is baked into a task


def test_the_runner_s_network_has_no_way_out(template, mine):
    kinds = {resource["Type"] for resource in template["Resources"].values()}
    for never in ("AWS::EC2::InternetGateway", "AWS::EC2::NatGateway", "AWS::EC2::Route",
                  "AWS::EC2::EgressOnlyInternetGateway", "AWS::EC2::VPCPeeringConnection"):
        assert never not in kinds, never
    for name in ("SpecRunnerSubnetA", "SpecRunnerSubnetB"):
        assert mine[name]["Properties"]["MapPublicIpOnLaunch"] is False
    assert "SecurityGroupIngress" not in mine["SpecRunnerSecurityGroup"]["Properties"]
    assert mine["SpecRunnerApi"]["Properties"]["EndpointConfiguration"]["Type"] == "PRIVATE"
    services = sorted(json.dumps(resource["Properties"]["ServiceName"]).split(".")[-1].strip('"}')
                      for resource in mine.values() if resource["Type"] == "AWS::EC2::VPCEndpoint")
    assert services == ["api", "dkr", "execute-api", "logs", "s3"]  # the registry, logs, artifacts, the broker


def _allowed(function):
    return json.dumps(function["Properties"]["Policies"])


def test_only_the_dispatcher_starts_runners_and_only_the_broker_holds_the_model_key(mine):
    follow, serve = mine["FollowSpecImplementationFunction"], mine["ServeSpecRunnerFunction"]
    assert "ecs:RunTask" in _allowed(follow) and "ecs:RunTask" not in _allowed(serve)
    assert "AnthropicApiKeyStore" in _allowed(serve) and "AnthropicApiKeyStore" not in _allowed(follow)
    assert "Events" not in follow["Properties"]  # the dispatcher has no address anyone can call
    for function in (follow, serve):
        allowed = _allowed(function)
        for never in ('"*"', "iam:Create", "ecs:*", "s3:*", "dynamodb:*", "secretsmanager:*", "dynamodb:Scan"):
            assert never not in allowed, never


def test_the_tick_is_every_five_minutes_and_is_the_rule_the_function_acts_on(mine):
    rule = mine["SpecImplementationTickRule"]["Properties"]
    assert rule["ScheduleExpression"] == "rate(5 minutes)" and "Input" not in json.dumps(rule)
    named = mine["FollowSpecImplementationFunction"]["Properties"]["Environment"]["Variables"][
        "SPEC_IMPLEMENTATION_TICK_RULE_ARN"]["Sub"]
    assert named.endswith(":rule/${AWS::StackName}-spec-tick") and rule["Name"] == {"Sub": "${AWS::StackName}-spec-tick"}
    permission = mine["SpecImplementationTickPermission"]["Properties"]
    assert permission["SourceArn"] == {"GetAtt": "SpecImplementationTickRule.Arn"}


def test_artifacts_expire_and_records_are_kept(mine):
    [rule] = mine["SpecImplementationArtifacts"]["Properties"]["LifecycleConfiguration"]["Rules"]
    assert rule["Status"] == "Enabled" and rule["ExpirationInDays"] <= 7
    table = mine["SpecImplementationTable"]
    assert table["DeletionPolicy"] == "Retain"
    [index] = table["Properties"]["GlobalSecondaryIndexes"]
    assert index["IndexName"] == "due" and [key["AttributeName"] for key in index["KeySchema"]] == ["due", "due_at"]


def test_the_function_is_packaged_with_what_it_imports():
    wanted = (ROOT / "src/handlers/FollowSpecImplementation/requirements.txt").read_text().split()
    for name in ("src/common/", "aws_lambda_powertools", "pyjwt", "cryptography", "slack_sdk"):
        assert name in wanted
