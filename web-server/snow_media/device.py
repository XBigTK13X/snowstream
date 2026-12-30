class Stub:
    def __init__(self):
        pass


class DeviceProfile:
    def __init__(self, config):
        self.name = config["name"]
        self.force_player = config.get("force_player")
        self.preferred_version = config.get("preferred_version")

        self.video = Stub()
        self.video.resolution = Stub()
        self.video.resolution.width = config.get("video_width")
        self.video.resolution.height = config.get("video_height")

        self.transcode = Stub()
        self.transcode.container = config.get("transcode_container", "matroska")
        self.transcode.video_codec = config.get("transcode_video_codec", "h265")
        self.transcode.audio_codec = config.get("transcode_audio_codec", "aac")
        self.transcode.hdr_container = config.get("transcode_hdr_container", "matroska")
        self.transcode.bit_rate = config.get("transcode_bit_rate")

        self.video.high_fps = config.get("high_fps")
        self.video.streamable_decoding = config.get("streamable_decoding")

        self.video.h264 = Stub()
        self.video.h264.eight = config.get("h264_eight")
        self.video.h264.ten = config.get("h264_ten")

        self.video.h265 = Stub()
        self.video.h265.eight = config.get("h265_eight")
        self.video.h265.ten = config.get("h265_ten")

        self.video.av1 = config.get("av1")
        self.video.vp9 = config.get("vp9")

        self.video.hdr = Stub()
        self.video.hdr.basic = config.get("hdr")
        self.video.hdr.hlg = config.get("hdr_hlg")
        self.video.hdr.ten = config.get("hdr_ten")
        self.video.hdr.dolby_vision = config.get("dolby_vision")
        self.video.hdr.ten_plus = config.get("hdr_ten_plus")

        self.audio = Stub()
        self.audio.dts = Stub()
        self.audio.dts.x = config.get("dts_x")
        self.audio.dts.hd = config.get("dts_hd")
        self.audio.dolby = Stub()
        self.audio.dolby.atmos = config.get("dolby_atmos")
        self.audio.dolby.hd = config.get("dolby_hd")
        self.audio.dolby.digital_plus = config.get("dolby_dp")

        self.mpv = Stub()
        self.mpv.video_output = config.get("mpv_video_output", "gpu")
        self.mpv.decoding_mode = config.get("mpv_decoding_mode", "mediacodec")
        self.mpv.accelerated_codecs = config.get(
            "mpv_accelerated_codecs", "h264,hevc,mpeg4,mpeg2video,vp8,vp9,av1"
        )
        self.mpv.video_sync = config.get("mpv_video_sync", "audio")


device_list = [
    DeviceProfile(
        {
            "name": "Google Streamer",
            "av1": "hard",
            "dolby_vision": "hard",
            "h264_eight": "hard",
            "h264_ten": "hard",
            "hdr_ten_plus": "hard",
            "hdr_ten": "hard",
            "hdr": "hard",
            "preferred_version": "cast",
            "streamable_decoding": "mediacodec",
            "transcode_bit_rate": "20M",
            "vp9": "hard",
        }
    ),
    DeviceProfile(
        {
            "name": "Homatics 4K Pro",
            "av1": "hard",
            "dolby_atmos": "passthrough",
            "dolby_dp": "passthrough",
            "dolby_hd": "passthrough",
            "dolby_vision": "hard",
            "dts_hd": "passthrough",
            "dts_x": "passthrough",
            "h264_eight": "hard",
            "h264_ten": "soft",
            "h265_eight": "hard",
            "h265_ten": "hard",
            "hdr_ten_plus": "hard",
            "hdr_ten": "hard",
            "hdr": "hard",
            "mpv_video_sync": "display-resample",
            "streamable_decoding": "mediacodec",
            "transcode_bit_rate": "20M",
            "vp9": "hard",
        }
    ),
    DeviceProfile(
        {
            "name": "Fire Max 11",
            "h264_eight": "hard",
            "h264_ten": "hard",
            "h265_eight": "hard",
            "h265_ten": "hard",
            "high_fps": "soft",
            "mpv_video_sync": "display-resample",
        }
    ),
    DeviceProfile(
        {
            "name": "Pixel Phone",
            "av1": "hard",
            "h264_eight": "hard",
            "h264_ten": "hard",
            "h265_eight": "hard",
            "h265_ten": "hard",
            "hdr": "hard",
            "hdr_hlg": "hard",
            "hdr_ten": "hard",
            "hdr_ten_plus": "hard",
            "mpv_video_sync": "display-resample",
            "streamable_decoding": "mediacodec",
            "vp9": "hard",
        }
    ),
    DeviceProfile(
        {
            "name": "Fire HD 10",
            "h264_eight": "hard",
            "h264_ten": "hard",
            "h265_ten": "soft",
            "mpv_video_sync": "display-resample",
            "transcode_bit_rate": "10M",
        }
    ),
    DeviceProfile(
        {
            "name": "Web Browser",
            "force_player": "exo",
            "h264_eight": "hard",
            "h264_ten": "hard",
            "h265_eight": "hard",
            "h265_ten": "hard",
            "av1": "hard",
            "vp9": "hard",
            "transcode_container": "webm",
            "transcode_hdr_container": "webm",
            "transcode_video_codec": "vp9",
            "transcode_audio_codec": "opus",
        }
    ),
]

default_device = "Google Streamer"
device_lookup = {}
for device in device_list:
    device_lookup[device.name] = device


def get_device(profile_name: str):
    if not profile_name or not profile_name in device_lookup:
        return device_lookup[default_device]
    return device_lookup[profile_name]
