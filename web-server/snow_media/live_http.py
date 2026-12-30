import asyncio
from datetime import timedelta
from secrets import token_urlsafe
from urllib.parse import urlencode

from fastapi import HTTPException, Request, Response, Security
from fastapi.responses import PlainTextResponse, StreamingResponse
from jose import JWTError, jwt
from pydantic import BaseModel, Field

from auth import create_access_token, get_current_user
from db import db
from settings import config
from snow_media.device import default_device
from snow_media.live_pipeline import LIVE_KINDS, MEDIA_TYPES, LiveError
from snow_media.live_relay import live_relay


class LivePlayerFailure(BaseModel):
    message: str = Field(max_length=500)
    player: str = Field(max_length=24)


def allowed_streamable(ticket, streamable_id):
    streamable = db.op.get_streamable_by_id(streamable_id=streamable_id)
    if (
        not streamable or not streamable.stream_source
        or not ticket.is_allowed(stream_source_id=streamable.stream_source_id)
        or not ticket.is_allowed(tag_provider=streamable.get_tag_ids)
    ):
        raise HTTPException(status_code=404, detail="Streamable not found")
    return streamable


def live_source_metadata(source, include_settings=False):
    result = {
        "id": source.id,
        "name": source.name,
        "kind": source.kind,
        "slots": source.slots,
    }
    if include_settings:
        result.update(url=source.url, username=source.username, password=source.password)
    return result


def live_streamable_metadata(streamable, source=None):
    result = {
        key: getattr(streamable, key, None)
        for key in ("id", "name", "name_display", "group", "group_display", "stream_source_id", "current_program", "next_program")
    }
    source = source or vars(streamable).get("stream_source")
    if source:
        result["stream_source"] = live_source_metadata(source)
    channel = vars(streamable).get("channel")
    if channel:
        result["channel"] = {
            key: value for key, value in vars(channel).items() if key != "streamable"
        }
    return result


def live_playback(streamable, device_profile, player_kind, audio_index=None, subtitle_index=None):
    profile = "Web Browser" if player_kind == "web" else device_profile
    try:
        grant = live_relay.begin(streamable, profile, audio_index, subtitle_index)
    except LiveError as error:
        raise HTTPException(status_code=error.status, detail=error.detail) from error
    url = f"{config.web_api_url}/api/live/stream?" + urlencode({"grant": grant.token})
    return {
        "id": streamable.id,
        "name": streamable.name_display or streamable.name,
        "stream_source": {"id": streamable.stream_source_id, "kind": streamable.stream_source.kind},
        "url": url,
        "transcode_url": url,
        "live": True,
        "live_grant": grant.token,
        "live_log_name": grant.output.process.log_name,
        "plan": grant.plan,
        "tracks": grant.tracks,
        "audio_index": grant.audio_index,
        "subtitle_index": grant.subtitle_index,
    }


def create_playlist(ticket, device_profile):
    lines = ["#EXTM3U"]
    streamables = db.op.get_streamable_list(ticket=ticket)
    for streamable in streamables:
        source = streamable.stream_source
        if source.kind not in LIVE_KINDS:
            continue
        grant = create_access_token(
            {
                "purpose": "live-playlist",
                "cduid": ticket.cduid,
                "streamable_id": streamable.id,
                "device_profile": device_profile,
                "jti": token_urlsafe(24),
            },
            timedelta(hours=24),
        )
        name = " ".join((streamable.name_display or streamable.name).replace('"', "'").split())
        channel = streamable.channel
        guide_name = channel.parsed_name if channel and channel.parsed_name else streamable.name
        guide_id = " ".join(guide_name.replace('"', "'").split())
        group = " ".join(source.name.replace('"', "'").split())
        lines.append(f'#EXTINF:-1 tvg-id="{guide_id}" tvg-name="{name}" group-title="{group}",{name}')
        lines.append(f"{config.web_api_url}/api/streamable/transcode?" + urlencode({"grant": grant}))
    return "\n".join(lines) + "\n"


def start_export(token):
    if not token:
        raise HTTPException(status_code=403, detail="An authorized live playlist grant is required")
    try:
        claims = jwt.decode(token, config.jwt_secret_hex, algorithms=[config.jwt_algorithm])
        if claims.get("purpose") != "live-playlist":
            raise JWTError("Invalid grant purpose")
        ticket = db.op.get_ticket_by_cduid(cduid=claims["cduid"])
        if not ticket:
            raise JWTError("Invalid grant owner")
    except (JWTError, KeyError) as error:
        raise HTTPException(status_code=403, detail="This live playlist grant is invalid or expired") from error

    streamable = allowed_streamable(ticket, claims["streamable_id"])
    if streamable.stream_source.kind not in LIVE_KINDS:
        raise HTTPException(status_code=404, detail="Live channel not found")
    return live_relay.begin(streamable, claims["device_profile"], export_id=claims["jti"])


async def serve_stream(request, token):
    is_head = request.method == "HEAD"
    loop = None if is_head else asyncio.get_running_loop()
    grant, subscription = live_relay.get_grant(token, loop=loop)
    media_type = MEDIA_TYPES[grant.output.container]
    headers = {"Cache-Control": "no-store", "X-Accel-Buffering": "no"}
    if is_head:
        response = Response(media_type=media_type, headers=headers)
        del response.headers["content-length"]
        return response

    return LiveStreamingResponse(grant, subscription, media_type=media_type, headers=headers)


class LiveStreamingResponse(StreamingResponse):
    def __init__(self, grant, subscription, **options):
        self.grant = grant
        self.subscription = subscription
        super().__init__(self.chunks(), **options)

    async def chunks(self):
        while chunk := await self.subscription.read_async():
            yield chunk

    async def __call__(self, scope, receive, send):
        try:
            await super().__call__(scope, receive, send)
        finally:
            live_relay.disconnect(self.grant, self.subscription)


def register_live_http(router):
    @router.get("/streamable.m3u", response_class=PlainTextResponse, tags=["Stream Source"])
    def get_live_playlist(device_profile: str = default_device, auth_user=Security(get_current_user, scopes=[])):
        return PlainTextResponse(
            create_playlist(auth_user.ticket, device_profile),
            media_type="audio/x-mpegurl",
            headers={"Cache-Control": "no-store"},
        )

    @router.get("/streamable/direct", tags=["Unauthed Video"])
    @router.head("/streamable/direct", tags=["Unauthed Video"])
    @router.get("/streamable/transcode", tags=["Unauthed Video"])
    @router.head("/streamable/transcode", tags=["Unauthed Video"])
    async def stream_export(request: Request, grant: str = None):
        try:
            playback = await asyncio.to_thread(start_export, grant)
            return await serve_stream(request, playback.token)
        except LiveError as error:
            raise HTTPException(status_code=error.status, detail=error.detail) from error

    @router.get("/live/stream", tags=["Unauthed Video"])
    @router.head("/live/stream", tags=["Unauthed Video"])
    async def stream_live(request: Request, grant: str):
        try:
            return await serve_stream(request, grant)
        except LiveError as error:
            raise HTTPException(status_code=error.status, detail=error.detail) from error

    @router.get("/live/status", tags=["Unauthed Video"])
    def live_status(grant: str):
        try:
            live_relay.get_grant(grant)
        except LiveError as error:
            raise HTTPException(status_code=error.status, detail=error.detail) from error
        return True

    @router.post("/live/failure", tags=["Unauthed Video"])
    def report_live_failure(grant: str, failure: LivePlayerFailure):
        live_relay.report_player_failure(grant, failure.player, failure.message)
        return True

    @router.delete("/live/stream", tags=["Unauthed Video"])
    def stop_live(grant: str):
        live_relay.close(grant)
        return True
