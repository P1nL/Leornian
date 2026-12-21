"""Text edits in a learner-selected location. Revisions refer to bytes on disk."""

import hashlib
import os
import stat
from pathlib import Path, PurePosixPath
from tempfile import NamedTemporaryFile
from uuid import UUID, uuid4

from pydantic import Field

from leornian.shared_kernel.contracts import Contract
from leornian.shared_kernel.errors import BusinessError

TEXT_LIMIT = 2_000_000
RESERVED = {".git", ".hg", ".svn"}
_PRIVATE = RESERVED | {
    ".ssh", ".gnupg", ".aws", ".azure", ".kube", ".docker", ".npmrc", ".pypirc",
    ".netrc", "_netrc", ".gitconfig", ".git-credentials", "credentials", "credentials.json",
    "id_rsa", "id_ed25519", "secrets.json", ".secrets", ".env",
}


def private_path(path: Path) -> bool:
    for part in path.parts:
        name = part.casefold()
        if (name in _PRIVATE or name.startswith(".env.")
                or name.endswith((".key", ".pem", ".pfx", ".p12", ".kdbx"))):
            return True
    return False


class OpenLocation(Contract):
    path: str = Field(min_length=1, max_length=4096)
    create: bool = False


class FileEntry(Contract):
    name: str
    path: str
    directory: bool


class LocalTree(Contract):
    path: str
    entries: list[FileEntry]
    git: bool


class LocalText(Contract):
    path: str
    content: str
    revision: str


class LocalChange(Contract):
    path: str
    before: str | None
    current: str
    changed: bool
    restored: bool


class LocalEdit(Contract):
    path: str = Field(min_length=1, max_length=2048)
    content: str = Field(max_length=TEXT_LIMIT)
    expected_revision: str | None
    command_id: UUID


def _identity(path: Path):
    info = path.stat()
    return str(info.st_dev), str(info.st_ino)


def _revision(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _read(path: Path) -> bytes:
    if not path.is_file():
        raise BusinessError("not_found", "请重新选择当前作品中的文件。")
    with path.open("rb") as handle:
        data = handle.read(TEXT_LIMIT + 1)
    if len(data) > TEXT_LIMIT or b"\x00" in data:
        raise BusinessError("invalid_request", "请使用预览或专业工具打开该文件。")
    return data


def _text(data: bytes) -> str:
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise BusinessError("invalid_request", "请先选择 UTF-8 文本文件。") from None


def canonical_location(raw: str, *, create: bool) -> Path:
    location = Path(raw)
    if (not location.is_absolute() or raw.startswith(("//", "\\\\")) or "\x00" in raw
            or location == Path(location.anchor) or ".." in location.parts
            or any(part.lower() in RESERVED for part in location.parts)):
        raise BusinessError("invalid_request", "请选择本机磁盘内的文件或项目目录。")
    if create:
        parent = location.parent.resolve(strict=True)
        if not parent.is_dir() or any(part.lower() in RESERVED for part in parent.parts):
            raise BusinessError("invalid_request", "请选择普通目录作为作品的上级目录。")
        if location.exists() or location.is_symlink():
            raise BusinessError("stale_version", "该位置已有内容，请打开已有作品。")
        return parent / location.name
    location = location.resolve(strict=True)
    if (not (location.is_file() or location.is_dir()) or location == Path(location.anchor)
            or any(part.lower() in RESERVED for part in location.parts)):
        raise BusinessError("invalid_request", "请指定项目目录或普通文件。")
    return location


def picked_location(raw: str, *, create=False) -> dict:
    """Keep the selected device identity private to the pending local operation."""
    try:
        path = canonical_location(raw, create=create)
        if private_path(path):
            raise BusinessError("precondition_failed", "请选择用于本次协作的普通文件或目录。")
        target = path.parent if create else path
        info = target.stat()
        selected = {"path": str(path), "identity": [str(info.st_dev), str(info.st_ino)]}
        if stat.S_ISREG(info.st_mode):
            selected["version"] = [info.st_size, info.st_mtime_ns]
        return selected
    except OSError:
        raise BusinessError("stale_version", "所选位置已变化，请重新选择。") from None


def read_only_inputs(paths: list[str]) -> dict[str, list[str]]:
    """Bind a supplementary command input to the selected directory on this device."""
    roots = {}
    for raw in paths:
        path = canonical_location(raw, create=False)
        if path != Path(raw) or not path.is_dir() or private_path(path):
            raise BusinessError("precondition_failed", "请选择本机普通文件夹作为只读输入。")
        roots[str(path)] = list(_identity(path))
    return roots


class LocalFiles:
    def __init__(
        self, connection, actor_id: UUID, work_id: UUID, *, writing=False, for_model=False,
    ):
        self.connection = connection
        self.actor_id = actor_id
        self.work_id = work_id
        self.for_model = for_model
        row = connection.execute(
            "SELECT * FROM execution.local_works WHERE actor_id=%s AND id=%s "
            + ("FOR UPDATE" if writing else ""),
            (actor_id, work_id),
        ).fetchone()
        if not row:
            raise BusinessError("not_found", "请先打开对应的本地作品。")
        self.location = Path(row["location"])
        if for_model and private_path(self.location):
            raise BusinessError("precondition_failed", "该位置包含本地私密配置，不能用于模型协作。")
        self.directory = row["is_directory"]
        self.root = self.location if self.directory else self.location.parent
        try:
            valid = (self.location.resolve(strict=True) == self.location and
                     _identity(self.location) == (row["device_id"], row["file_id"]))
        except OSError:
            valid = False
        if not valid:
            raise BusinessError("source_not_current", "本地作品已移动或替换，请重新打开。")

    @staticmethod
    def register(connection, actor_id: UUID, location: Path, *, create=False):
        location_key = os.path.normcase(str(location))
        if create:
            if connection.execute(
                "SELECT id FROM execution.local_works WHERE actor_id=%s AND location_key=%s",
                (actor_id, location_key),
            ).fetchone():
                raise BusinessError("stale_version", "原作品已移动，请先解除旧的本地关联。")
            try:
                location.mkdir(exist_ok=False)
            except FileExistsError:
                raise BusinessError("stale_version", "该位置已有内容，请打开已有作品。") from None
        device, file_id = _identity(location)
        row = connection.execute(
            "INSERT INTO execution.local_works AS current_work "
            "(id,actor_id,location,location_key,device_id,file_id,is_directory) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (actor_id,location_key) "
            "DO UPDATE SET location=excluded.location WHERE "
            "(current_work.device_id,current_work.file_id,current_work.is_directory)="
            "(excluded.device_id,excluded.file_id,excluded.is_directory) RETURNING id",
            (uuid4(), actor_id, str(location), location_key, device, file_id, location.is_dir()),
        ).fetchone()
        if not row:
            raise BusinessError(
                "stale_version", "同一位置的作品已被替换，请在原作品中解除本地关联后重新打开。",
            )
        return row["id"]

    @staticmethod
    def detach(connection, actor_id: UUID, work_id: UUID):
        connection.execute(
            "DELETE FROM execution.local_works WHERE id=%s AND actor_id=%s",
            (work_id, actor_id),
        )
        connection.execute(
            "UPDATE execution.work_changes SET before_text=NULL WHERE work_id=%s AND actor_id=%s",
            (work_id, actor_id),
        )

    def resolve(self, name: str, *, folder=False) -> Path:
        if not name and folder and self.directory:
            return self.root
        parts = PurePosixPath(name).parts
        if (not parts or name != "/".join(parts) or name.startswith("/")
                or "\\" in name or ":" in name or "\0" in name
                or any(part.lower() in RESERVED or part in {".", ".."}
                       or part.endswith((" ", ".")) for part in parts)):
            raise BusinessError("invalid_request", "请选择作品内的相对路径。")
        file = self.root.joinpath(*parts)
        if self.for_model and private_path(file):
            raise BusinessError("precondition_failed", "请使用不含本地私密配置的项目文件。")
        if not self.directory and file != self.location:
            raise BusinessError("not_found", "该文件在当前作品范围之外。")
        if file.resolve() != file or not file.resolve().is_relative_to(self.root):
            raise BusinessError("precondition_failed", "链接目标不属于当前可编辑内容。")
        if file.exists() and file.is_file() and file.stat().st_nlink > 1:
            raise BusinessError("precondition_failed", "请选择独立的普通文件。")
        return file

    def tree(self, path: str) -> LocalTree:
        if self.directory:
            folder = self.resolve(path, folder=True)
            if not folder.is_dir():
                raise BusinessError("not_found", "文件夹已移除。")
            files = folder.iterdir()
        elif not path:
            files = (self.location,)
        else:
            raise BusinessError("not_found", "当前作品仅关联一个文件。")
        entries = []
        for file in files:
            if (file.name.lower() in RESERVED or file.is_symlink() or file.is_junction()
                    or self.for_model and private_path(file)):
                continue
            entries.append(FileEntry(
                name=file.name, path=file.relative_to(self.root).as_posix(),
                directory=file.is_dir(),
            ))
        entries.sort(key=lambda entry: (not entry.directory, entry.name.casefold()))
        return LocalTree(path=path, entries=entries,
                         git=self.directory and (self.root / ".git").exists())

    def read(self, path: str) -> LocalText:
        data = _read(self.resolve(path))
        return LocalText(path=path, content=_text(data), revision=_revision(data))

    def change(self, command_id: UUID) -> LocalChange:
        row = self.connection.execute(
            "SELECT relative_path,before_text,updated_revision,restored_by "
            "FROM execution.work_changes WHERE actor_id=%s AND work_id=%s AND command_id=%s",
            (self.actor_id, self.work_id, command_id),
        ).fetchone()
        if not row:
            raise BusinessError("not_found", "找不到对应的文件修改。")
        path = row["relative_path"]
        disk = self.read(path)
        return LocalChange(
            path=path, before=row["before_text"], current=disk.content,
            changed=disk.revision != row["updated_revision"],
            restored=row["restored_by"] is not None,
        )

    def undo(self, command_id: UUID, undo_id: UUID):
        row = self.connection.execute(
            "SELECT * FROM execution.work_changes WHERE actor_id=%s AND work_id=%s "
            "AND command_id=%s FOR UPDATE", (self.actor_id, self.work_id, command_id),
        ).fetchone()
        if row and row["restored_by"] == undo_id:
            return row["relative_path"]
        if not row or row["restored_by"] is not None:
            raise BusinessError("not_found", "找不到可撤销的修改。")
        path = row["relative_path"]
        if self.read(path).revision != row["updated_revision"]:
            raise BusinessError("stale_version", "文件后来又被编辑过，请先核对差异。")
        if row["before_text"] is None:
            self.resolve(path).unlink()
        else:
            self.edit(LocalEdit(
                path=path, expected_revision=row["updated_revision"],
                command_id=undo_id, content=row["before_text"],
            ))
        self.connection.execute(
            "UPDATE execution.work_changes SET restored_by=%s "
            "WHERE actor_id=%s AND command_id=%s", (undo_id, self.actor_id, command_id),
        )
        return path

    def preview(self, path: str) -> tuple[bytes, str]:
        file = self.resolve(path)
        if not file.is_file():
            raise BusinessError("not_found", "找不到预览文件。")
        limit = 20_000_000
        with file.open("rb") as source:
            data = source.read(limit + 1)
        if len(data) > limit:
            raise BusinessError("precondition_failed", "文件超过 20 MB 预览上限。")
        if data.startswith(b"%PDF-"):
            return data, "application/pdf"
        if data.startswith(b"\x89PNG\r\n\x1a\n"):
            return data, "image/png"
        if data.startswith(b"\xff\xd8\xff"):
            return data, "image/jpeg"
        if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
            return data, "image/webp"
        raise BusinessError("precondition_failed", "请选择 PDF 或 PNG、JPEG、WebP 图片。")

    def edit(self, data: LocalEdit) -> LocalText:
        file = self.resolve(data.path)
        content = data.content.encode("utf-8")
        if len(content) > TEXT_LIMIT or b"\x00" in content:
            raise BusinessError("invalid_request", "文件超出可编辑文本范围。")
        previous = self.connection.execute(
            "SELECT * FROM execution.work_changes WHERE actor_id=%s AND command_id=%s",
            (self.actor_id, data.command_id),
        ).fetchone()
        if previous:
            if (previous["work_id"] != self.work_id or previous["relative_path"] != data.path
                    or previous["base_revision"] != data.expected_revision
                    or previous["updated_revision"] not in {
                        _revision(content), _revision(b"\xef\xbb\xbf" + content),
                    }):
                raise BusinessError("idempotency_conflict", "该次修改已有不同的记录。")
            return LocalText(path=data.path, content=data.content,
                             revision=previous["updated_revision"])
        original = _read(file) if file.exists() else None
        base = _revision(original) if original is not None else None
        if base != data.expected_revision:
            raise BusinessError("stale_version", "文件已在其他位置修改，请先对比差异。")
        if original is not None and original.startswith(b"\xef\xbb\xbf"):
            content = b"\xef\xbb\xbf" + content
        revision = _revision(content)
        self.connection.execute(
            "INSERT INTO execution.work_changes(actor_id,command_id,work_id,relative_path,"
            "base_revision,before_text,updated_revision) VALUES (%s,%s,%s,%s,%s,%s,%s)",
            (self.actor_id, data.command_id, self.work_id, data.path, base,
             _text(original) if original is not None else None, revision),
        )
        file.parent.mkdir(parents=True, exist_ok=True)
        self.resolve(data.path)
        with NamedTemporaryFile(dir=file.parent, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(content)
        try:
            if original is not None:
                temporary.chmod(stat.S_IMODE(file.stat().st_mode))
                if _read(self.resolve(data.path)) != original:
                    raise BusinessError("stale_version", "文件已更新，请先对比差异。")
                os.replace(temporary, file)
            else:
                try:
                    os.link(temporary, file)
                except FileExistsError:
                    raise BusinessError("stale_version", "文件已存在，请先对比差异。") from None
            if not self.directory:
                self.connection.execute(
                    "UPDATE execution.local_works SET device_id=%s,file_id=%s WHERE id=%s",
                    (*_identity(file), self.work_id),
                )
        finally:
            temporary.unlink(missing_ok=True)
        return LocalText(path=data.path, content=data.content, revision=revision)
