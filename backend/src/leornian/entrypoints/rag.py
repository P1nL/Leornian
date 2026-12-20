from typing import Annotated

from fastapi import Depends

from leornian.bootstrap.material_policy import available, default_index_mode
from leornian.modules.identity.application import Identity
from leornian.modules.identity.infrastructure import PgIdentityStore
from leornian.modules.knowledge.intake_contracts import MaterialJob
from leornian.modules.knowledge.policy import (
    IndexStatus,
    MaterialCapabilities,
    MaterialIndexRequest,
    MaterialPolicies,
    PolicyPatch,
    PolicySettings,
)


def install(app, database, bearer, settings):
    token_type = Annotated[str, Depends(bearer)]

    @app.get("/v1/rag/settings", response_model=PolicySettings)
    def rag_settings(token: token_type):
        with database.transaction(snapshot=True) as connection:
            actor = Identity(PgIdentityStore(connection)).authenticate(token)
            return MaterialPolicies(connection).read(actor)

    @app.patch("/v1/rag/settings", response_model=PolicySettings)
    def save_rag_settings(token: token_type, data: PolicyPatch):
        with database.transaction() as connection:
            actor = Identity(PgIdentityStore(connection, serialize_actor=True)).authenticate(token)
            return MaterialPolicies(connection).save(actor, data)

    @app.get("/v1/rag/capabilities", response_model=MaterialCapabilities)
    def rag_capabilities(token: token_type):
        with database.transaction(snapshot=True) as connection:
            actor = Identity(PgIdentityStore(connection)).authenticate(token)
            models = {
                role: available(connection, settings, actor, role)
                for role in ("embedding", "ocr", "rerank")
            }
            return MaterialPolicies(connection).capabilities(actor, models)

    @app.get("/v1/rag/status", response_model=IndexStatus)
    def rag_status(token: token_type):
        with database.transaction(snapshot=True) as connection:
            actor = Identity(PgIdentityStore(connection)).authenticate(token)
            return MaterialPolicies(connection).status(actor)

    @app.post("/v1/rag/index-jobs", response_model=MaterialJob, status_code=202)
    def request_index(token: token_type, data: MaterialIndexRequest):
        with database.transaction() as connection:
            auth = Identity(PgIdentityStore(connection, serialize_actor=True))
            actor = auth.authenticate(token)
            return MaterialPolicies(connection).prepare_index(
                actor, auth.digest(token), data, default_index_mode(connection, settings, actor)
            )
