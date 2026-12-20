import asyncio
import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from fastapi import HTTPException

from leornian.entrypoints import workspace_media as media


class MediaRequests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        root = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, DEEPTUTOR_HOME=root))
        self.enterContext(patch.object(media, "contribution_enabled", return_value=True))
        self.grants = self.enterContext(
            patch.object(media, "get_enabled_optional_tools", return_value=["imagegen", "videogen"])
        )
        self.enterContext(patch.object(media, "get_model_catalog_service"))
        for name in ("resolve_imagegen_runtime_config", "resolve_videogen_runtime_config"):
            self.enterContext(
                patch.object(media, name, return_value=SimpleNamespace(api_key="test"))
            )
        self.actor, self.course = uuid4(), uuid4()

    async def test_content_readback_replay_and_course_boundary(self):
        for kind, provider, result, content in (
            ("imagegen", "generate_image", [(b"sample png", "image/png")], b"sample png"),
            ("videogen", "generate_video", (b"sample clip", "video/mp4"), b"sample clip"),
        ):
            work = media.Generate(id=uuid4(), kind=kind, prompt="Synthetic diagram")
            call = AsyncMock(return_value=result)
            with patch.object(media, provider, call):
                self.assertEqual(
                    (await media.start(self.actor, self.course, work))["state"], "running"
                )
                await asyncio.gather(*media.running)
                self.assertEqual(
                    (await media.start(self.actor, self.course, work))["state"], "ready"
                )
                call.assert_awaited_once()
            self.assertEqual(
                media.content(self.actor, self.course, work.id).path.read_bytes(), content
            )
            self.assertEqual(media.list_requests(uuid4(), self.course), [])
            with self.assertRaises(HTTPException) as denied:
                media.content(self.actor, uuid4(), work.id)
            self.assertEqual(denied.exception.status_code, 404)
        year = int(media.list_requests(self.actor, self.course)[0]["created_at"][:4])
        self.assertEqual(
            media.usage(self.actor, year),
            {
                "imagegen": 1,
                "videogen": 1,
                "ready": 2,
                "unknown": 0,
                "running": 0,
            },
        )

    async def test_no_grant_and_unknown_are_distinct_and_unknown_is_not_retried(self):
        self.grants.return_value = []
        work = media.Generate(id=uuid4(), kind="videogen", prompt="Synthetic motion")
        call = AsyncMock(side_effect=TimeoutError())
        with patch.object(media, "generate_video", call):
            with self.assertRaises(HTTPException) as denied:
                await media.start(self.actor, self.course, work)
            self.assertEqual(denied.exception.status_code, 409)
            self.assertEqual(media.list_requests(self.actor, self.course), [])
            self.grants.return_value = ["videogen"]
            await media.start(self.actor, self.course, work)
            await asyncio.gather(*media.running, return_exceptions=True)
            self.assertEqual((await media.start(self.actor, self.course, work))["state"], "unknown")
            call.assert_awaited_once()
