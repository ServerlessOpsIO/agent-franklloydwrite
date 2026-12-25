"""The workflow's infrastructure: off by default, and each part with only what it needs."""

import json
from pathlib import Path

import pytest
import yaml

from common.spec_implementation import dispatch, jobs
from src.handlers.FollowSpecImplementation import function as follow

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


# --- one GitHub App (spec 005) ------------------------------------------------------

READY = {"GitHubAppClientId": "Iv23liSHARED", "GitHubAppPrivateKey": "a2V5", "SpecImplementationEnabled": "true",
         "SpecImplementationRepositories": "ExampleOrg/shop", "SpecRunnerTag": "abc123"}
COORDINATORS = ("ServeSpecRunnerFunction",)


def _holds(template, condition, given):
    """Work out one of the template's conditions, as CloudFormation would, for the parameters given."""
    def value(node):
        if not isinstance(node, dict):
            return node
        [(kind, held)] = node.items()
        if kind == "Ref":
            return given[held] if held in given else template["Parameters"][held]["Default"]
        if kind == "Condition":
            return value(template["Conditions"][held])
        if kind == "Equals":
            return value(held[0]) == value(held[1])
        if kind == "Not":
            return not value(held[0])
        if kind == "And":
            return all([value(part) for part in held])
        raise AssertionError(f"a condition uses {kind}, which this test does not know")
    return value(template["Conditions"][condition])


@pytest.mark.parametrize("change, app, workflow", [
    ({}, True, True),
    ({"SpecImplementationEnabled": None}, True, False),          # not given: the default is off
    ({"SpecImplementationEnabled": "false"}, True, False),
    ({"SpecImplementationRepositories": ""}, True, False),
    ({"SpecRunnerTag": ""}, True, False),
    ({"GitHubAppClientId": ""}, False, False),
    ({"GitHubAppPrivateKey": ""}, False, False),
    ({"GitHubAppClientId": "", "GitHubAppPrivateKey": ""}, False, False),
    ({"GitHubAppClientId": None, "GitHubAppPrivateKey": None}, False, False),
])
def test_each_missing_credential_and_each_gate_turns_off_what_it_should(template, change, app, workflow):
    given = {name: value for name, value in {**READY, **change}.items() if value is not None}
    assert _holds(template, "GitHubAppConfigured", given) is app
    assert _holds(template, "ImplementSpecs", given) is workflow


def test_the_one_pair_is_the_only_app_a_deployment_is_given(template):
    parameters = template["Parameters"]
    assert {name for name in parameters if "App" in name} == {"GitHubAppClientId", "GitHubAppPrivateKey"}
    client, key = parameters["GitHubAppClientId"], parameters["GitHubAppPrivateKey"]
    assert (client["Default"], client["AllowedPattern"]) == ("", "^[A-Za-z0-9._-]{0,64}$")
    assert (key["Default"], key["NoEcho"]) == ("", True)
    assert parameters["SpecImplementationEnabled"]["Default"] == "false"
    for name in ("SpecImplementationRepositories", "SpecRunnerTag"):
        assert parameters[name]["Default"] == ""
    text = (ROOT / "template.yaml").read_text()
    for retired in ("SpecImplementationApp", "SPEC_IMPLEMENTATION_APP", "implementation-manifest"):
        assert retired not in text, retired


def test_ci_passes_the_shared_pair_from_where_it_did_and_turns_nothing_on():
    passed = (ROOT / "cfn-parameters.json").read_text()
    assert '"GitHubAppClientId": $vars.X_GITHUB_APP_CLIENT_ID,' in passed
    assert '"GitHubAppPrivateKey": $secrets.X_GITHUB_APP_PRIVATE_KEY_B64,' in passed
    assert "SpecImplementation" not in passed and "SpecRunnerTag" not in passed


def test_the_key_is_in_one_store_and_nowhere_else(template):
    holders = {name for name, resource in template["Resources"].items()
               if "GitHubAppPrivateKey" in json.dumps(resource)}
    assert holders == {"GitHubAppKeyStore"}
    store = template["Resources"]["GitHubAppKeyStore"]
    assert (store["Type"], store["Condition"]) == ("AWS::SecretsManager::Secret", "GitHubAppConfigured")
    assert store["Properties"]["SecretString"] == {"Ref": "GitHubAppPrivateKey"}
    assert "GitHubAppPrivateKey" not in json.dumps(template.get("Outputs", {}))


def _environment(resource):
    properties = resource["Properties"]
    return properties.get("EnvironmentVariables") or properties.get("Environment", {}).get("Variables", {})


def test_only_the_agent_and_the_two_coordinators_are_given_the_app(template):
    resources = template["Resources"]
    shared = {"GITHUB_APP_CLIENT_ID": {"Ref": "GitHubAppClientId"},
              "GITHUB_APP_KEY_SECRET_ARN": {"Ref": "GitHubAppKeyStore"}}
    # The agent has it wherever the app is configured, whether or not the workflow is on.
    agent = _environment(resources["AgentRuntime"])
    for name, value in shared.items():
        assert agent[name] == {"If": ["GitHubAppConfigured", value, {"Ref": "AWS::NoValue"}]}, name
    # The coordinators exist only where the workflow is on, which the app is part of.
    for function in COORDINATORS:
        given = _environment(resources[function])
        assert {name: given.get(name) for name in shared} == shared, function
        assert resources[function]["Condition"] == "ImplementSpecs"
    # Nothing else names it: not the Slack functions, not the runner's roles, task or log.
    naming = {name for name, resource in resources.items()
              if name != "GitHubAppKeyStore"
              and any(held in json.dumps(resource) for held in ("GitHubAppClientId", "GitHubAppKeyStore"))}
    assert naming == {"AgentRuntime", "AgentExecutionRole", *COORDINATORS}
    assert {name for name, resource in resources.items()
            if any(f'"{held}"' in json.dumps(resource) for held in shared)} == {"AgentRuntime", *COORDINATORS}


def _statements(node, inside=None):
    """Yield every policy statement in a resource, with the condition of the If it is in, if any."""
    if isinstance(node, dict):
        if "Effect" in node:
            yield node, inside
        elif "If" in node:
            yield from _statements(node["If"][1], node["If"][0])
            yield from _statements(node["If"][2], inside)
        else:
            for value in node.values():
                yield from _statements(value, inside)
    elif isinstance(node, list):
        for item in node:
            yield from _statements(item, inside)


@pytest.mark.parametrize("holder, inside", [
    ("AgentExecutionRole", "GitHubAppConfigured"), *((name, None) for name in COORDINATORS)])
def test_each_may_read_that_one_secret_by_name_and_is_told_so_once(template, holder, inside):
    granted = [(statement, condition) for statement, condition in _statements(template["Resources"][holder])
               if "GitHubAppKeyStore" in _refs(statement)]
    [(statement, condition)] = granted
    assert (statement["Effect"], statement["Action"]) == ("Allow", "secretsmanager:GetSecretValue")
    assert condition == inside
    named = statement["Resource"] if isinstance(statement["Resource"], list) else [statement["Resource"]]
    assert {"Ref": "GitHubAppKeyStore"} in named and all(set(one) == {"Ref"} for one in named)


def test_the_agent_checks_a_sender_only_where_the_workflow_is_on(template):
    [(statement, condition)] = [
        held for held in _statements(template["Resources"]["AgentExecutionRole"])
        if "SpecImplementationIngressSecret" in _refs(held[0])]
    assert condition == "ImplementSpecs" and statement["Action"] == "secretsmanager:GetSecretValue"
    assert list(_refs(statement["Resource"])) == ["SpecImplementationIngressSecret"]


# --- the agent does the work (spec 006) -----------------------------------------------


def _reading(template, holder, secret):
    """Return the one statement that lets a resource read a secret, and the condition it is under."""
    [found] = [held for held in _statements(template["Resources"][holder]) if secret in _refs(held[0])]
    return found


def test_the_agent_finds_what_is_due_and_nothing_wider(template):
    [(statement, condition)] = [held for held in _statements(template["Resources"]["AgentExecutionRole"])
                                if "/index/due" in json.dumps(held[0])]
    assert (statement["Action"], condition) == ("dynamodb:Query", "ImplementSpecs")
    assert statement["Resource"] == {"Sub": "${SpecImplementationTable.Arn}/index/due"}


def test_the_agent_can_tell_the_schedule_s_wake_up_and_knows_what_is_protected(template):
    given = _environment(template["Resources"]["AgentRuntime"])
    for name, value in {"SPEC_IMPLEMENTATION_WAKEUP_SECRET_ARN": "SpecImplementationWakeupSecret",
                        "SPEC_IMPLEMENTATION_PROTECTED_PATHS": "SpecImplementationProtectedPaths"}.items():
        assert given[name] == {"If": ["ImplementSpecs", {"Ref": value}, {"Ref": "AWS::NoValue"}]}, name
    statement, condition = _reading(template, "AgentExecutionRole", "SpecImplementationWakeupSecret")
    assert condition == "ImplementSpecs" and statement["Resource"] == {"Ref": "SpecImplementationWakeupSecret"}


def test_the_agent_reads_the_slack_token_only_where_it_tells_requesters_in_slack(template):
    given = _environment(template["Resources"]["AgentRuntime"])["SLACK_BOT_TOKEN_SECRET_ARN"]
    assert given == {"If": ["ImplementSpecsFromSlack", {"Ref": "SlackBotTokenStore"}, {"Ref": "AWS::NoValue"}]}
    statement, condition = _reading(template, "AgentExecutionRole", "SlackBotTokenStore")
    assert condition == "ImplementSpecsFromSlack" and statement["Resource"] == {"Ref": "SlackBotTokenStore"}
    assert statement["Action"] == "secretsmanager:GetSecretValue"


def test_a_session_lives_long_enough_for_an_attempt_only_where_there_are_any(template):
    held = template["Resources"]["AgentRuntime"]["Properties"]["LifecycleConfiguration"]
    condition, on, off = held["MaxLifetime"]["If"]
    assert condition == "ImplementSpecs" and off == 1800 and held["IdleRuntimeSessionTimeout"] == 300
    assert jobs.JOB_SECONDS + dispatch.TICK_SECONDS + 600 < on <= 8 * 60 * 60  # the most AgentCore allows


def test_a_wake_up_and_a_person_are_signed_for_with_different_secrets(template):
    resources = template["Resources"]
    assert "SpecImplementationIngressSecret" in _refs(resources["AnswerSlackMessageFunction"])
    assert "SpecImplementationWakeupSecret" not in _refs(resources["AnswerSlackMessageFunction"])
    for function in COORDINATORS:
        assert "SpecImplementationIngressSecret" not in _refs(resources[function])


def test_the_schedule_can_wake_this_agent_and_do_nothing_else(template):
    function = template["Resources"]["FollowSpecImplementationFunction"]["Properties"]
    statements = [statement for statement, _ in _statements(function)]
    assert {statement["Action"]: statement["Resource"] for statement in statements} == {
        "secretsmanager:GetSecretValue": {"Ref": "SpecImplementationWakeupSecret"},
        "bedrock-agentcore:InvokeAgentRuntime": [
            {"GetAtt": "AgentRuntime.AgentRuntimeArn"},
            {"Sub": "${AgentRuntime.AgentRuntimeArn}/runtime-endpoint/*"}]}
    assert set(function["Environment"]["Variables"]) == {
        "SPEC_IMPLEMENTATION_ENABLED", "SPEC_IMPLEMENTATION_TICK_RULE_ARN", "SPEC_IMPLEMENTATION_WAKEUP_SECRET_ARN",
        "AGENT_RUNTIME_ARN"}
    assert "Events" not in function  # it has no address anyone can call


def test_a_wake_up_is_waited_for_and_never_repeated(template):
    function = template["Resources"]["FollowSpecImplementationFunction"]["Properties"]
    assert function["EventInvokeConfig"]["MaximumRetryAttempts"] == 0
    assert dispatch.TICK_SECONDS < follow.WAIT_SECONDS < function["Timeout"] < 5 * 60


# --- the workflow's own resources ---------------------------------------------------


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
    assert wanted == ["-e", "src/common/", "aws_lambda_powertools", "boto3"]
