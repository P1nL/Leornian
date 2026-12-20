import json
from uuid import uuid4

from psycopg.types.json import Jsonb

from leornian.agent_runtime.contracts import RoleSpec
from leornian.agent_runtime.gateway import (
    ChatCompletionsGateway,
    ModelProtocolError,
    parse_decision,
    validate_tools,
)
from leornian.agent_runtime.repository import Runs
from leornian.agent_runtime.usage_view import receipt_tokens, token_cost
from leornian.modules.identity.application import Identity
from leornian.modules.identity.infrastructure import PgIdentityStore
from leornian.platform.model_contracts import (
    WorkspaceModelTest,
    WorkspaceModelTestCall,
    WorkspaceModelTestResult,
)
from leornian.platform.models import UserModels
from leornian.shared_kernel.errors import BusinessError

TOOLS = ("learning_get_context",)


def prepare_stage(connection, actor, test_id, binding, gateway, stage, messages):
    tools = () if stage == "structured_output" else TOOLS
    role = RoleSpec(
        messages=messages,
        allowed_tools=tools,
        require_initial_tool=stage == "tool_selection",
        json_output=stage == "structured_output",
        context_manifest={"course_tool_mode": True},
    )
    policy = gateway.policy(role)
    wire = gateway.request(
        role.messages,
        require_tool=role.require_initial_tool,
        allowed_tools=tools,
        json_output=role.json_output,
        policy=policy,
    )
    operation = test_id if stage == "structured_output" else uuid4()
    Runs(connection).prepare_operation(
        actor.id, operation, gateway.endpoint, wire, policy,
        {
            "model_binding": binding,
            "operation": "workspace-model-test.v1",
            "test_id": str(test_id),
            "stage": stage,
        },
    )
    return operation


def workspace_view(models, actor, row, binding):
    try:
        models.validate_binding(actor, binding)
        current = True
    except BusinessError:
        current = False
    return WorkspaceModelTest(
        id=row["id"], profile_id=row["request"]["profile_id"],
        model_id=row["request"]["model_id"], current=current,
        status=row["status"], result=row["result"], error_code=row["error_code"],
        created_at=row["created_at"], completed_at=row["completed_at"],
    )


def submit_workspace(database, settings, token, key, data):
    with database.transaction() as connection:
        identity = Identity(PgIdentityStore(connection, serialize_actor=True))
        actor = identity.authenticate(token)
        models = UserModels(connection, settings)
        request = data.model_dump(mode="json")
        previous = connection.execute(
            "SELECT * FROM platform.model_connection_tests WHERE actor_id=%s AND command_key=%s",
            (actor.id, key),
        ).fetchone()
        if previous:
            if previous["request"] != request or not previous["workspace_operation"]:
                raise BusinessError("idempotency_conflict", "Model test key changed.")
            call = Runs(connection).operation(previous["workspace_operation"])
            return workspace_view(models, actor, previous, call.context_manifest["model_binding"])
        binding = models.workspace_probe_binding(actor, data.profile_id, data.model_id)
        gateway = ChatCompletionsGateway(models.resolve_chat(actor, binding))
        test_id = uuid4()
        result = WorkspaceModelTestResult(protocol=binding["protocol"])
        prepare_stage(
            connection, actor, test_id, binding, gateway, "structured_output",
            [{"role": "user", "content": 'Return exactly the JSON object {"ok": true}.'}],
        )
        row = connection.execute(
            "INSERT INTO platform.model_connection_tests"
            "(id,actor_id,workspace_operation,session_digest,command_key,request,result) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING *",
            (test_id, actor.id, test_id, identity.digest(token), key, Jsonb(request),
             Jsonb(result.model_dump(mode="json"))),
        ).fetchone()
        return workspace_view(models, actor, row, binding)


def workspace_tests(database, settings, token, test_id=None):
    with database.transaction(snapshot=True) as connection:
        actor = Identity(PgIdentityStore(connection)).authenticate(token)
        models = UserModels(connection, settings)
        rows = connection.execute(
            "SELECT t.*, c.context_manifest->'model_binding' AS binding "
            "FROM platform.model_connection_tests t JOIN runtime.external_calls c "
            "ON c.operation_ref=t.workspace_operation AND c.actor_id=t.actor_id "
            "WHERE t.actor_id=%s AND (%s::uuid IS NULL OR t.id=%s) "
            "ORDER BY t.created_at DESC,t.id DESC LIMIT 100",
            (actor.id, test_id, test_id),
        ).fetchall()
        if test_id and not rows:
            raise BusinessError("not_found", "Workspace model test not found.")
        return [workspace_view(models, actor, row, row["binding"]) for row in rows]


def call_summary(connection, call):
    row = connection.execute(
        "SELECT usage,recorded_at,dispatched_at FROM runtime.external_calls WHERE id=%s",
        (call.id,),
    ).fetchone()
    tokens = receipt_tokens(row["usage"])
    rates = call.policy_snapshot.get("token_rates")
    amount = None
    if rates and call.status == "result_recorded":
        amount = token_cost(tokens, (
            rates["input"], rates.get("read", rates["input"]),
            rates.get("write", rates["input"]), rates["output"],
        ))
    names = {"cached_input": "cached"}
    return WorkspaceModelTestCall(
        id=call.id, stage=call.context_manifest["stage"], status=call.status,
        elapsed_seconds=(row["recorded_at"] - row["dispatched_at"]).total_seconds()
        if row["recorded_at"] and row["dispatched_at"] else None,
        usage={names.get(k, k) + "_tokens": v for k, v in tokens.items()} or None,
        cost=amount, currency=rates["currency"] if amount is not None else None,
    ).model_dump(mode="json")


def next_stage(call):
    stage = call.context_manifest["stage"]
    decision = parse_decision(
        call.response_body, native_wire=call.request.get("_wire_protocol"),
    )
    if stage == "structured_output":
        payload = json.loads(decision.content or "null")
        if decision.tools or payload != {"ok": True} or payload["ok"] is not True:
            raise ValueError("invalid_probe_output")
        return "tool_selection", [{
            "role": "user",
            "content": "Call learning_get_context once with {}. Then reply with only the "
                       "exact value of probe_code from the tool result.",
        }]
    if stage == "tool_selection":
        validate_tools(decision, TOOLS, request=call.request)
        if len(decision.tools) != 1:
            raise ValueError("missing_probe_tool")
        # Synthetic result only. No learner tools or course data are accessed.
        return "tool_roundtrip", [
            *call.request["messages"], decision.assistant_message,
            {"role": "tool", "tool_call_id": decision.tools[0].id,
             "content": json.dumps({"probe_code": uuid4().hex[:12]})},
        ]
    expected = json.loads(call.request["messages"][-1]["content"])["probe_code"]
    if decision.tools or (decision.content or "").strip() != expected:
        raise ValueError("invalid_tool_roundtrip")
    return None


def observe_rejection(result, call):
    try:
        error = json.loads(call.response_body)["error"]
        if error["code"] not in ("unsupported_parameter", "unsupported_value"):
            return
        param = error["param"]
    except (KeyError, TypeError, ValueError):
        return
    if param == "stream" and result["streaming"] != "observed":
        result["streaming"] = "unsupported"
    elif param == "response_format" and call.context_manifest["stage"] == "structured_output":
        result["structured_output"] = "unsupported"
    elif param in ("tools", "tool_choice") and "tools" in call.request:
        result[call.context_manifest["stage"]] = "unsupported"


def finish_workspace_stage(connection, row, call, receipt, gateway, settings, late):
    result = row["result"]
    result["calls"] = [item for item in result["calls"] if item["id"] != str(call.id)]
    result["calls"].append(call_summary(connection, call))
    status, code = "unknown", "external_result_unknown"
    if call.status == "failed_known" and not late:
        status, code = "failed", "provider_rejected"
        observe_rejection(result, call)
    elif call.status == "result_recorded" and not late:
        try:
            actor = Identity(PgIdentityStore(connection, lock_session=True)).authenticate_digest(
                row["session_digest"]
            )
            binding = call.context_manifest["model_binding"]
            UserModels(connection, settings).validate_binding(actor, binding)
            if receipt.response_streamed is True:
                result["streaming"] = "observed"
            following = next_stage(call)
            result[call.context_manifest["stage"]] = "observed"
            Runs(connection).applied(call.id)
            if following:
                operation = prepare_stage(
                    connection, actor, row["id"], binding, gateway, *following,
                )
                connection.execute(
                    "UPDATE platform.model_connection_tests SET workspace_operation=%s,"
                    "status='queued',published_at=NULL,deadline_at=NULL,result=%s WHERE id=%s",
                    (operation, Jsonb(result), row["id"]),
                )
                return
            status, code = "succeeded", None
        except BusinessError:
            status, code = "cancelled", "configuration_or_session_changed"
        except (ValueError, TypeError, ModelProtocolError):
            status, code = "failed", "invalid_probe_response"
    connection.execute(
        "UPDATE platform.model_connection_tests SET status=%s,error_code=%s,result=%s,"
        "completed_at=now() WHERE id=%s",
        (status, code, Jsonb(result), row["id"]),
    )
