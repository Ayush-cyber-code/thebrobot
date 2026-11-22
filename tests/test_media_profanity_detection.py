import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from modbot.helpers import collect_message_media_sources, detect_message_media_profanity


def embed_with_media(*, title=None, description=None, url=None, image_url=None, video_url=None, audio_url=None):
    return SimpleNamespace(
        title=title,
        description=description,
        url=url,
        image=SimpleNamespace(url=image_url) if image_url else None,
        video=SimpleNamespace(url=video_url) if video_url else None,
        audio=SimpleNamespace(url=audio_url) if audio_url else None,
        thumbnail=None,
    )


def fake_message(*, content="", attachments=None, embeds=None):
    return SimpleNamespace(
        content=content,
        attachments=attachments or [],
        embeds=embeds or [],
    )


class MediaProfanityDetectionTests(unittest.IsolatedAsyncioTestCase):
    async def test_detects_embed_text_profanity_without_attachments(self):
        message = fake_message(
            embeds=[embed_with_media(title="fuck", image_url="https://cdn.discordapp.com/test.png")]
        )

        reason = await detect_message_media_profanity(message)

        self.assertEqual(reason, "Profanity (Media)")

    async def test_detects_ocr_text_profanity_from_media(self):
        message = fake_message(
            embeds=[embed_with_media(image_url="https://cdn.discordapp.com/test.png")]
        )

        with patch("modbot.helpers.extract_message_media_text", new=AsyncMock(return_value="hello fuck world")):
            reason = await detect_message_media_profanity(message)

        self.assertEqual(reason, "Profanity (Media Text)")

    def test_collects_embed_videos_and_direct_media_links(self):
        message = fake_message(
            content="look https://cdn.discordapp.com/video.mp4",
            embeds=[
                embed_with_media(
                    video_url="https://media.discordapp.net/embed.mp4",
                    image_url="https://media.discordapp.net/preview.png",
                )
            ],
        )

        sources = collect_message_media_sources(message)
        source_pairs = {(source["kind"], source["url"]) for source in sources}

        self.assertIn(("video", "https://media.discordapp.net/embed.mp4"), source_pairs)
        self.assertIn(("image", "https://media.discordapp.net/preview.png"), source_pairs)
        self.assertIn(("video", "https://cdn.discordapp.com/video.mp4"), source_pairs)

    def test_collects_audio_and_gif_media_sources(self):
        message = fake_message(
            content="listen https://cdn.discordapp.com/theme.mp3",
            embeds=[
                embed_with_media(
                    url="https://media.discordapp.net/funny.gif",
                    audio_url="https://media.discordapp.net/voice.ogg",
                )
            ],
        )

        sources = collect_message_media_sources(message)
        source_pairs = {(source["kind"], source["url"]) for source in sources}

        self.assertIn(("animated", "https://media.discordapp.net/funny.gif"), source_pairs)
        self.assertIn(("audio", "https://media.discordapp.net/voice.ogg"), source_pairs)
        self.assertIn(("audio", "https://cdn.discordapp.com/theme.mp3"), source_pairs)





if __name__ == "__main__":
    unittest.main()
