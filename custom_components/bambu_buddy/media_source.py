"""The plate pictures the AI learns from, as media: that is how an AI task takes a picture from a file."""

from __future__ import annotations

from pathlib import Path

from homeassistant.components.media_player import BrowseError, MediaClass
from homeassistant.components.media_source import (
    BrowseMediaSource,
    MediaSource,
    MediaSourceItem,
    PlayMedia,
    Unresolvable,
)
from homeassistant.core import HomeAssistant

from . import plate_examples
from .const import DOMAIN


async def async_get_media_source(hass: HomeAssistant) -> PlateExamples:
    return PlateExamples(hass)


class PlateExamples(MediaSource):
    name = "Bambu Buddy"

    def __init__(self, hass: HomeAssistant) -> None:
        super().__init__(DOMAIN)
        self.hass = hass

    async def async_resolve_media(self, item: MediaSourceItem) -> PlayMedia:
        root = Path(self.hass.config.path())
        path = await self.hass.async_add_executor_job(plate_examples.resolve, root, item.identifier or "")
        if path is None:
            raise Unresolvable(f"No plate picture {item.identifier}")
        return PlayMedia("", plate_examples.MIME[path.suffix.lower()], path=path)

    async def async_browse_media(self, item: MediaSourceItem) -> BrowseMediaSource:
        if item.identifier:
            raise BrowseError("Nothing below a plate picture")
        root = Path(self.hass.config.path())

        def listed() -> list[tuple[str, str]]:
            base = root.joinpath(*plate_examples.FOLDER)
            if not base.is_dir():
                return []
            return [
                (f"{folder.name}/{path.name}", plate_examples.MIME[path.suffix.lower()])
                for folder in sorted(base.iterdir())
                if folder.is_dir()
                for path in sorted(folder.iterdir())
                if path.suffix.lower() in plate_examples.SUFFIXES and plate_examples.label_of(path.name)
            ]

        children = [
            BrowseMediaSource(
                domain=DOMAIN,
                identifier=identifier,
                media_class=MediaClass.IMAGE,
                media_content_type=mime,
                title=identifier,
                can_play=False,
                can_expand=False,
            )
            for identifier, mime in await self.hass.async_add_executor_job(listed)
        ]
        return BrowseMediaSource(
            domain=DOMAIN,
            identifier=None,
            media_class=MediaClass.DIRECTORY,
            media_content_type="",
            title="Bambu Buddy",
            can_play=False,
            can_expand=True,
            children=children,
            children_media_class=MediaClass.IMAGE,
        )
