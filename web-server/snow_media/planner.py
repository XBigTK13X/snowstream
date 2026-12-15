import snow_media
import snow_media.device

from log import log

# These plans have an impact on the client and server
# Client-side they can determine if exo/mpv should be used, and other similar actions
# Server-side they can force the transcode command builder to use different arguments


class PlaybackPlan:
    def __init__(self):
        self.player = 'mpv'
        self.mpv_video_output = None
        self.mpv_decoding_mode = None
        self.mpv_accelerated_codecs = None
        self.transcode_container = None
        self.transcode_video_codec = None
        self.transcode_audio_codec = None
        self.transcode_bit_rate = None
        self.video_filter_kind = None
        self.video_requires_transcode = False
        self.audio_requires_transcode = {}
        self.audio_requires_passthrough = {}
        self.preferred_version = None
        self.reasons = []


def create_plan(device_profile: str, snowstream_info: dict, video_kind: str = None):
    device = snow_media.device.get_device(device_profile)
    plan = PlaybackPlan()

    plan.transcode_container = device.transcode.container
    plan.transcode_audio_codec = device.transcode.audio_codec
    plan.transcode_video_codec = device.transcode.video_codec

    plan.mpv_video_output = device.mpv.video_output
    plan.mpv_decoding_mode = device.mpv.decoding_mode
    plan.mpv_accelerated_codecs = device.mpv.accelerated_codecs

    if device.force_player:
        plan.player = device.force_player

    if device.preferred_version:
        plan.preferred_version = device.preferred_version

    if device.transcode.bit_rate:
        plan.transcode_bit_rate = device.transcode.bit_rate

    if video_kind == 'youtube':
        plan.player = 'exo'
        plan.reasons.append('mpv cannot handle high fps high resolution youtube')

    if snowstream_info and 'tracks' in snowstream_info:
        # Video plans
        if 'video' in snowstream_info['tracks']:
            video_track = snowstream_info['tracks']['video'][0]

            # HDR
            if 'hdr_format' in video_track:
                plan.transcode_container = device.transcode.hdr_container
                plan.player = 'exo'
                plan.reasons.append('mpv cannot passthrough HDR')

            hdr_kind = None
            if 'hdr_compatibility' in video_track and video_track['hdr_compatibility']:
                hdr_kind = video_track['hdr_compatibility'].lower()
                if '10+' in hdr_kind and not device.video.hdr.ten_plus:
                    plan.video_filter_kind = (
                        snow_media.filter_kind.hdr_ten_plus_to_hdr_ten
                    )
                    plan.video_requires_transcode = True
                    plan.reasons.append('Device does not support HDR10+ video')
            if (
                not hdr_kind
                and 'hdr_format' in video_track
                and video_track['hdr_format']
            ):
                hdr_kind = video_track['hdr_format'].lower()
                if 'dolby vision' in hdr_kind and not device.video.hdr.dolby_vision:
                    plan.video_filter_kind = (
                        snow_media.filter_kind.dolby_vision_to_hdr_ten
                    )
                    plan.video_requires_transcode = True
                    plan.reasons.append('Device does not support Dolby Vision video')

            # Video codec compatibility
            if 'av1' in video_track['format'].lower():
                if device.video.av1 != 'hard':
                    plan.reasons.append('Device does not support AV1 codec')
                    if device.video.av1 == 'transcode':
                        plan.video_requires_transcode = True
                    if device.video.av1 == 'soft':
                        plan.mpv_decoding_mode = 'no'

            if (
                device.video.h265.ten == 'soft'
                and 'hevc' in video_track['format'].lower()
                and '10' in video_track['bit_depth']
            ):
                plan.mpv_decoding_mode = 'no'
                plan.reasons.append('Device cannot hardware accelerate h265 10 bit')

            if (
                device.video.h264.ten == 'soft'
                and 'avc' in video_track['format'].lower()
                and '10' in video_track['bit_depth']
            ):
                plan.mpv_decoding_mode = 'no'
                plan.reasons.append('Device cannot hardware accelerate h264 10 bit')

        # Audio
        if 'audio' in snowstream_info['tracks']:
            for audio_track in snowstream_info['tracks']['audio']:
                if 'codec' in audio_track:
                    audio_format = audio_track.get('format_full', '').lower()
                    if 'truehd' in audio_track['codec'].lower():
                        if device.audio.dolby.hd == 'passthrough':
                            plan.audio_requires_passthrough[
                                audio_track['audio_index']
                            ] = True
                            plan.reasons.append(
                                'Device supports passthrough truehd audio via exo'
                            )
                        else:
                            plan.audio_requires_transcode[
                                audio_track['audio_index']
                            ] = True
                            plan.reasons.append('Device does not support TrueHD audio')
                    if 'atmos' in audio_format:
                        if 'digital plus' in audio_format:
                            if device.audio.dolby.digital_plus == 'passthrough':
                                plan.audio_requires_passthrough[
                                    audio_track['audio_index']
                                ] = True
                                plan.reasons.append(
                                    'Device supports passthrough ddp atmos audio via exo'
                                )
                            else:
                                plan.audio_requires_transcode[
                                    audio_track['audio_index']
                                ] = True
                                plan.reasons.append(
                                    'Device does not support ddp atmos audio'
                                )
                        else:
                            if device.audio.dolby.atmos == 'passthrough':
                                plan.audio_requires_passthrough[
                                    audio_track['audio_index']
                                ] = True
                                plan.reasons.append(
                                    'Device supports passthrough atmos audio via exo'
                                )
                            else:
                                plan.audio_requires_transcode[
                                    audio_track['audio_index']
                                ] = True
                                plan.reasons.append(
                                    'Device does not support atmos audio'
                                )
                    if 'dts' in audio_format and 'x' in audio_format:
                        if device.audio.dts.x == 'passthrough':
                            plan.audio_requires_passthrough[
                                audio_track['audio_index']
                            ] = True
                            plan.reasons.append(
                                'Device supports passthrough dts x audio via exo'
                            )
                        else:
                            plan.audio_requires_transcode[
                                audio_track['audio_index']
                            ] = True
                            plan.reasons.append('Device does not support dts x audio')
                    if 'dts' in audio_format and 'hd' in audio_format:
                        if device.audio.dts.hd == 'passthrough':
                            plan.audio_requires_passthrough[
                                audio_track['audio_index']
                            ] = True
                            plan.reasons.append(
                                'Device supports passthrough dts hd audio via exo'
                            )
                        else:
                            plan.audio_requires_transcode[
                                audio_track['audio_index']
                            ] = True
                            plan.reasons.append('Device does not support dts hd audio')

        if not plan.reasons:
            plan.reasons.append(
                'No plan needed. Device can play the media or fallback to transcode'
            )
    return plan


def normalize_version(version: str):
    if not version:
        return None
    return version.strip().strip('[]').lower()


def select_video_file(device_profile: str, video_files: list):
    if not video_files:
        return None
    device = snow_media.device.get_device(device_profile)
    non_extra_files = [
        video_file
        for video_file in video_files
        if 'extra' not in (getattr(video_file, 'kind', None) or '')
        and not getattr(video_file, 'is_extra', False)
    ]
    has_versions = any(
        getattr(video_file, 'version', None) for video_file in non_extra_files
    )
    preferred_version = normalize_version(device.preferred_version)
    if has_versions and preferred_version:
        for video_file in non_extra_files:
            if (
                normalize_version(getattr(video_file, 'version', None))
                == preferred_version
            ):
                return video_file
    if has_versions:
        for video_file in non_extra_files:
            version = normalize_version(getattr(video_file, 'version', None))
            if not version or version == 'default':
                return video_file
    if non_extra_files:
        return non_extra_files[0]
    return video_files[0]
