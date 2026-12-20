from leornian.modules.knowledge.policy import MaterialPolicies
from leornian.platform.models import UserModels
from leornian.shared_kernel.errors import BusinessError


def available(connection, settings, actor, role):
    try:
        UserModels(connection, settings).binding(actor, role, require_private=True)
        return True
    except BusinessError as error:
        if error.code != "model_unavailable":
            raise
        return False


def default_index_mode(connection, settings, actor):
    policy = MaterialPolicies(connection).read(actor).policy
    mode = policy.index_mode
    if mode != "auto":
        return mode
    if policy.retrieval == "lexical":
        return "lexical"
    return "hybrid" if available(connection, settings, actor, "embedding") else "lexical"
