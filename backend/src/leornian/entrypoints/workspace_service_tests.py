"""Run the workspace diagnostics with a speech sample and a completed video."""

from pathlib import Path


def _complete(run, message, **result):
    if run.cancelled:
        return
    run.emit("response", message, **result)
    # The upstream completion messages describe its silent clip and submit-only probe.
    run.status = "completed"
    run.emit("completed", message)


async def _test_speech(self, run, catalog):
    from deeptutor.services.voice import transcribe_audio

    sample = Path(__file__).parents[1] / "platform" / "assets" / "speech-connection-probe.wav"
    run.emit("info", "Transcribing the built-in classroom sample.")
    text = await transcribe_audio(
        sample.read_bytes(), catalog=catalog, filename="classroom.wav", content_type="audio/wav",
    )
    if not text or not text.strip():
        raise ValueError("语音服务返回了空转写结果。")
    _complete(run, "Speech sample transcribed.", snippet=text.strip()[:400])


async def _test_video(self, run, catalog):
    from deeptutor.services.videogen import generate_video

    run.emit("info", "Waiting for the test video to finish rendering.")
    content, mime = await generate_video("A calm ocean wave under a blue sky.", catalog=catalog)
    kind = mime.partition(";")[0].strip().lower()
    if not content or kind not in {"video/mp4", "video/webm", "video/quicktime"}:
        raise ValueError("视频服务未返回可用的视频文件。")
    _complete(run, "Video received.", content_type=kind, bytes=len(content))


def install_service_samples():
    from deeptutor.services.config.test_runner import ConfigTestRunner

    ConfigTestRunner._test_stt = _test_speech
    ConfigTestRunner._test_videogen = _test_video
