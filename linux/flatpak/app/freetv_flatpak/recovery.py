"""Bounded live-stream recovery, independent of GTK and GStreamer."""
from dataclasses import dataclass

MAX_RETRIES = 2
START_TIMEOUT = 40.0
VIDEO_TIMEOUT = 15.0
BUFFER_TIMEOUT = 35.0
STABLE_TIME = 60.0

@dataclass
class Recovery:
    retries: int = 0
    software: bool = False
    started: float = 0.0
    last_frame: float | None = None
    playing_since: float | None = None
    buffering_since: float | None = None

    def begin(self, now):
        self.started = now
        self.last_frame = self.playing_since = self.buffering_since = None

    def playing(self, now):
        if self.playing_since is None:
            self.playing_since = now

    def buffering(self, active, now):
        if active and self.buffering_since is None:
            self.buffering_since = now
            self.playing_since = None
        elif not active and self.buffering_since is not None:
            self.buffering_since = None
            self.started = now
            # Give the decoded video a fresh deadline after buffering.
            self.last_frame = None

    def frame(self, now):
        self.last_frame = now

    def problem(self, now, video, playing, paused=False):
        if paused:
            return None
        if self.buffering_since is not None:
            return 'Buffering timed out' if now - self.buffering_since >= BUFFER_TIMEOUT else None
        if not playing:
            return 'Connection timed out' if now - self.started >= START_TIMEOUT else None
        if video:
            reference = self.last_frame if self.last_frame is not None else self.playing_since
            if reference is not None and now - reference >= VIDEO_TIMEOUT:
                return 'Video stopped updating'
        if self.playing_since is not None and now - self.playing_since >= STABLE_TIME:
            self.retries = 0
        return None

    def retry(self):
        if self.retries >= MAX_RETRIES:
            return None
        self.retries += 1
        # Retain the selected decoder; a network retry must not force CPU decoding.
        return 2 ** (self.retries - 1)
