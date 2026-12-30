from message.handler.stream_source.stream_source_importer import StreamSourceImporter
from db import db
import cloudscraper
import re

class IptvM3u(StreamSourceImporter):
    def __init__(self, scope, stream_source):
        super().__init__(scope, "IPTV M3U", stream_source)

    def download(self):
        if super().download():
            return True
        scraper = cloudscraper.create_scraper()
        m3u_response = scraper.get(self.stream_source.url)
        self.cached_data = db.op.upsert_cached_text(
            key=self.cache_key, data=m3u_response.text
        )
        return True

    def parse_watchable_urls(self):
        streams = []
        name = None
        for raw_line in self.cached_data.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            if line.startswith("#EXTINF"):
                match = re.search(r'tvg-name="([^"]*)"', line)
                name = match.group(1) if match else line.rpartition(",")[2]
                for token in ("USA", "US:", "UKHD:", "UK", "HD", "4K", "JNR", "Junior", "Channel"):
                    name = name.replace(token, "")
                name = name.replace("&amp;", "and").split("(")[0].strip().title()
                for token in ("Gsn", "Xd", "Tv", "Pbs", "Hbo", "Mlb"):
                    name = name.replace(token, token.upper())
            elif not line.startswith("#") and name:
                streams.append({"name": name, "url": line})
                name = None
        new_count = 0
        for stream in streams:
            if not any(x.url == stream["url"] for x in self.stream_source.streamables):
                db.op.upsert_streamable(
                    stream_source_id=self.stream_source.id,
                    url=stream["url"],
                    name=stream["name"],
                )
                new_count += 1
        if new_count > 0:
            db.op.update_job(job_id=self.scope.job_id, message=f"Found {new_count} new streams")
        return True
