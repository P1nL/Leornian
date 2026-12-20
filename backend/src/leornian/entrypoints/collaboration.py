from typing import Annotated
from uuid import UUID

from fastapi import Depends

from leornian.agent_runtime.collaboration import (
    Collaboration,
    CollaborationDefaults,
    CollaborationState,
    CollaborationUpdate,
    SessionKey,
    Surface,
)
from leornian.modules.identity.application import Identity
from leornian.modules.identity.infrastructure import PgIdentityStore


def install(app, database, bearer):
    token_type = Annotated[str, Depends(bearer)]

    def preferences(connection, token):
        actor = Identity(PgIdentityStore(connection)).authenticate(token)
        return Collaboration(connection, actor.id)

    @app.get("/v1/collaboration/defaults", response_model=CollaborationDefaults)
    def collaboration_defaults(token: token_type):
        with database.transaction(snapshot=True) as connection:
            return preferences(connection, token).defaults()

    @app.put("/v1/collaboration/defaults", response_model=CollaborationDefaults)
    def save_collaboration_defaults(data: CollaborationDefaults, token: token_type):
        with database.transaction() as connection:
            return preferences(connection, token).save_defaults(data)

    @app.get("/v1/collaboration/sessions/{session_id}", response_model=CollaborationState)
    def collaboration_state(session_id: SessionKey, surface: Surface, token: token_type):
        with database.transaction(snapshot=True) as connection:
            return preferences(connection, token).get(session_id, surface)

    @app.patch("/v1/collaboration/sessions/{session_id}", response_model=CollaborationState)
    def change_collaboration(
        session_id: SessionKey, surface: Surface, data: CollaborationUpdate, token: token_type,
    ):
        with database.transaction() as connection:
            return preferences(connection, token).save(session_id, surface, data)

    @app.delete("/v1/collaboration/sessions/{session_id}", status_code=204)
    def end_collaboration(session_id: SessionKey, generation: UUID, token: token_type):
        with database.transaction() as connection:
            preferences(connection, token).end(session_id, generation)
