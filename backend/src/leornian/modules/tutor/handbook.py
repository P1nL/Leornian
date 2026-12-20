"""Versioned, route-local teaching strategies and their evidence references."""

from datetime import UTC, datetime
from uuid import UUID, uuid4

from psycopg.types.json import Jsonb

from leornian.modules.tutor.handbook_contracts import HandbookChange, HandbookDelta
from leornian.shared_kernel.errors import BusinessError


def contains_quote(evidence, quote):
    return any(
        key != "turn_id" and isinstance(value, str) and quote in value
        for key, value in evidence.items()
    )


class Handbooks:
    """The caller locks the confirmed plan before mutating its handbook."""

    def __init__(self, connection, actor, course):
        self.db = connection
        self.plan = actor.id, course["plan_id"]
        self.scope = *self.plan, course["id"]
        row = connection.execute(
            "SELECT * FROM tutor.handbook_versions WHERE actor_id=%s AND plan_id=%s "
            "ORDER BY version DESC LIMIT 1", self.plan,
        ).fetchone()
        self.version = row["version"] if row else 0
        self.enabled = row["enabled"] if row else True
        same_revision = row and row["revision_id"] == course["id"]
        self.entries = row["entries"] if same_revision else []
        self.updated_at = row["updated_at"] if same_revision else None

    def _save(self, entries, *, command=None, key=None, operation=None):
        row = self.db.execute(
            "INSERT INTO tutor.handbook_versions "
            "(actor_id,plan_id,revision_id,version,enabled,entries,command_key,command,operation_id)"
            " VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING version,updated_at",
            (*self.scope, self.version + 1, self.enabled, Jsonb(entries), key,
             Jsonb(command) if command else None, operation),
        ).fetchone()
        self.entries = entries
        self.version, self.updated_at = row["version"], row["updated_at"]

    def latest_job(self):
        return self.db.execute(
            "SELECT state,error_code FROM tutor.handbook_jobs "
            "WHERE actor_id=%s AND plan_id=%s AND revision_id=%s "
            "ORDER BY created_at DESC,id DESC LIMIT 1", self.scope,
        ).fetchone()

    def snapshot_entries(self, version):
        if version == self.version:
            return self.entries
        row = self.db.execute(
            "SELECT entries FROM tutor.handbook_versions WHERE actor_id=%s AND plan_id=%s "
            "AND revision_id=%s AND version=%s", (*self.scope, version),
        ).fetchone()
        return row["entries"] if row else []

    def observe(self, digest, kind, ref, node_key):
        # Changing a vote immediately withdraws the old evidence, even when paused.
        if kind == "feedback":
            self.db.execute(
                "UPDATE tutor.handbook_signals SET superseded=true WHERE actor_id=%s "
                "AND revision_id=%s AND kind='feedback' AND ref=%s AND NOT superseded",
                (self.scope[0], self.scope[2], ref),
            )
        if not self.enabled:
            return
        signal = self.db.execute(
            "INSERT INTO tutor.handbook_signals(id,actor_id,plan_id,revision_id,node_key,kind,ref) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING RETURNING id",
            (uuid4(), *self.scope, node_key, kind, ref),
        ).fetchone()
        if not signal:
            return
        pending = self.db.execute(
            "SELECT id FROM tutor.handbook_signals WHERE actor_id=%s AND plan_id=%s "
            "AND revision_id=%s AND job_id IS NULL AND NOT superseded ORDER BY observed_at,id",
            self.scope,
        ).fetchall()
        if kind == "teaching" and len(pending) < 4:
            return
        self.queue(digest, pending)

    def queue(self, digest, pending):
        # Coalesce boundaries that arrive before the worker claims the batch.
        job = self.db.execute(
            "INSERT INTO tutor.handbook_jobs(id,actor_id,plan_id,revision_id,session_digest) "
            "VALUES (%s,%s,%s,%s,%s) ON CONFLICT(actor_id,plan_id,revision_id) "
            "WHERE state='queued' DO UPDATE SET session_digest=excluded.session_digest "
            "RETURNING id", (uuid4(), *self.scope, digest),
        ).fetchone()
        self.db.execute(
            "UPDATE tutor.handbook_signals SET job_id=%s WHERE id=ANY(%s)",
            (job["id"], [item["id"] for item in pending]),
        )

    def signals(self, *, job_id=None, ids=None):
        condition = "job_id=%s" if job_id else "id=ANY(%s)"
        return self.db.execute(
            "SELECT id,kind,ref,node_key FROM tutor.handbook_signals WHERE actor_id=%s "
            "AND plan_id=%s AND revision_id=%s AND NOT superseded AND " + condition +
            " ORDER BY observed_at,id", (*self.scope, job_id or ids),
        ).fetchall()

    def edit(self, key, change: HandbookChange, visible):
        command = change.model_dump(mode="json")
        replay = self.db.execute(
            "SELECT plan_id,command FROM tutor.handbook_versions WHERE actor_id=%s "
            "AND command_key=%s", (self.scope[0], key),
        ).fetchone()
        if replay:
            if replay["plan_id"] != self.plan[1] or replay["command"] != command:
                raise BusinessError("idempotency_conflict", "该请求已用于其他修改。")
            return
        if change.revision_id != self.scope[2] or change.expected_version != self.version:
            raise BusinessError("stale_version", "路线或手册已更新，请重新读取后核对。")
        if change.action in {"enable", "disable"}:
            self.enabled = change.action == "enable"
            if not self.enabled:
                self.db.execute(
                    "UPDATE tutor.handbook_jobs SET state='stale',error_code='memory_disabled' "
                    "WHERE actor_id=%s AND plan_id=%s AND state='queued'", self.plan,
                )
                self.db.execute(
                    "UPDATE tutor.handbook_signals SET superseded=true WHERE actor_id=%s "
                    "AND plan_id=%s AND job_id IS NULL AND NOT superseded", self.plan,
                )
        else:
            entry_id = str(change.entry_id)
            if entry_id not in visible:
                raise BusinessError("not_found", "这条记录已失效或不可用。")
            item = next(entry for entry in self.entries if entry["id"] == entry_id)
            item.update(origin="learner", updated_at=datetime.now(UTC).isoformat())
            if change.action == "remove":
                item["removed"] = True
            else:
                item["text"] = change.text
        self._save(self.entries, key=key, command=command)

    def apply(self, job_id, delta: HandbookDelta, signals, visible):
        """Apply a complete validated delta. A correction always outranks model advice."""
        items = {item["id"]: item for item in self.entries}
        active = {key: items[key] for key in visible}
        for target in delta.retire:
            item = active.get(str(target))
            if not item or item["origin"] != "model":
                raise ValueError("Only a supplied model suggestion may be retired.")
            del items[str(target)]
            del active[str(target)]
        slots = {(item["kind"], item["node_key"]): item for item in active.values()}
        dismissed = {item["text"].casefold() for item in items.values() if item.get("removed")}
        seen = set()
        for update in delta.updates:
            slot = update.kind, update.node_key
            if slot in seen or "\x00" in update.text:
                raise ValueError("Provide one valid suggestion per topic and node.")
            seen.add(slot)
            quotes = {}
            for citation in update.sources:
                if citation.index > len(signals):
                    raise ValueError("Unknown observation.")
                signal = signals[citation.index - 1]
                if not contains_quote(signal["evidence"], citation.quote):
                    raise ValueError("The cited passage is absent from the observed evidence.")
                if update.node_key is not None and signal["node_key"] != update.node_key:
                    raise ValueError("The cited passage belongs to another node.")
                passages = quotes.setdefault(str(signal["id"]), [])
                if citation.quote not in passages:
                    passages.append(citation.quote)
            previous = slots.get(slot)
            if previous and previous["origin"] == "learner":
                continue
            if update.text.casefold() in dismissed or any(
                item["text"].casefold() == update.text.casefold() for item in active.values()
            ):
                continue
            entry_id = previous["id"] if previous else str(uuid4())
            items[entry_id] = active[entry_id] = {
                "id": entry_id, "kind": update.kind, "node_key": update.node_key,
                "text": update.text, "origin": "model", "updated_at": datetime.now(UTC).isoformat(),
                "signal_ids": list(quotes), "quotes": quotes,
            }
        entries = list(items.values())
        if entries != self.entries:
            self._save(entries, operation=job_id)

    def visible_signals(self, entries):
        ids = {UUID(ref) for item in entries for ref in item["signal_ids"]}
        return self.signals(ids=list(ids)) if ids else []
