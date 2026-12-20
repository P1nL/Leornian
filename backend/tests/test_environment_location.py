import json
from pathlib import Path

from leornian.modules.execution.environment_recipes import recipe
from leornian.modules.execution.environment_runtime import EnvironmentInstaller


def test_selected_directory_persists_environment_and_restores_a_missing_image(
    tmp_path, monkeypatch
):
    settings = tmp_path / "location.json"
    monkeypatch.setenv("LEORNIAN_RUNNER_LOCATION_FILE", str(settings))
    installer = EnvironmentInstaller(cache_directory=tmp_path / "cache")
    requirement = recipe("python-standard.v1").requirement
    claim = {"requirement": requirement.model_dump(mode="json")}
    image = "sha256:" + "a" * 64
    installed = {image}
    operations = []

    def operation(arguments, progress, phase):
        operations.append(arguments[:2])
        assert progress(phase)
        if arguments[:2] == ["image", "save"]:
            Path(arguments[3]).write_bytes(b"sample environment")
        else:
            assert Path(arguments[3]).read_bytes() == b"sample environment"
            installed.add(image)

    monkeypatch.setattr(installer, "image", lambda name: name if name in installed else None)
    monkeypatch.setattr(installer, "operation", operation)
    monkeypatch.setattr(installer, "_ensure_image", lambda *_: image)
    monkeypatch.setattr(installer, "verify", lambda *_: ("3.12", {}))
    assert installer.prepare(claim, lambda _: True)["image_id"] == image
    assert not operations
    settings.write_text(json.dumps({"directory": str(tmp_path / "course")}), encoding="utf-8")
    installer.prepare(claim, lambda _: True)
    installed.clear()
    installer.prepare(claim, lambda _: True)
    assert operations == [["image", "save"], ["image", "load"]]
    assert (tmp_path / "course" / "Leornian-environments" / (image[7:] + ".tar")).is_file()
