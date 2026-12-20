from uuid import UUID

from psycopg.types.json import Jsonb

from leornian.modules.knowledge.material_contracts import MaterialRef
from leornian.modules.knowledge.materials import Materials
from leornian.shared_kernel.contracts import Contract
from leornian.shared_kernel.errors import BusinessError


class ReaderMark(Contract):
    id: UUID
    locator: MaterialRef


class ReaderMarks:
    def __init__(self, db):
        self.db = db
        self.materials = Materials(db)

    def resolve(self, actor, ref):
        version = self.materials.version(actor, ref.document_id, ref.document_revision)
        return self.materials.read_refs(actor, version.goal_id, "teaching", [ref])[0]

    def save(self, actor, data):
        self.resolve(actor, data.locator)
        ref = data.locator
        self.db.execute(
            "INSERT INTO knowledge.reader_marks(actor_id,id,document_id,revision,locator) "
            "VALUES (%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
            (
                actor.id,
                data.id,
                ref.document_id,
                ref.document_revision,
                Jsonb(ref.model_dump(mode="json")),
            ),
        )
        row = self.db.execute(
            "SELECT locator FROM knowledge.reader_marks WHERE actor_id=%s AND id=%s",
            (actor.id, data.id),
        ).fetchone()
        if row["locator"] != ref.model_dump(mode="json"):
            raise BusinessError("idempotency_conflict", "这条划线已指向另一处。")
        return data

    def list(self, actor, doc, revision):
        self.materials.require_use(actor, doc, revision, "teaching")
        return self.db.execute(
            "SELECT id,locator FROM knowledge.reader_marks WHERE actor_id=%s AND document_id=%s "
            "AND revision=%s ORDER BY (locator->'span'->>'start')::int,id",
            (actor.id, doc, revision),
        ).fetchall()

    def outline(self, actor, doc, revision):
        self.materials.require_use(actor, doc, revision, "teaching")
        return self.db.execute(
            "SELECT DISTINCT ON(section_path) section_path,ordinal,source_page FROM "
            "knowledge.document_blocks WHERE document_id=%s AND document_revision=%s "
            "AND text IS NOT NULL ORDER BY section_path,ordinal",
            (doc, revision),
        ).fetchall()
