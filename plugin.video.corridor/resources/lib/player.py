# Module: player
# Monitors playback and reports progress back to corridordigital.com

import time
import threading
import xbmc
from resources.lib import api
from resources.lib import kodi


class CorridorPlayer(xbmc.Player):
    """
    Monitors playback and sends periodic progress reports to the API.
    Call monitor() after setResolvedUrl to block until playback ends.

    Create the player before setResolvedUrl so callbacks can record short
    playback sessions. Polling also detects starts if the callback is missed.
    The last known position is tracked because getTime() fails after playback.
    """

    REPORT_INTERVAL = 30   # seconds between reports
    START_TIMEOUT = 60     # seconds to wait for playback to begin (DRM can be slow)

    def __init__(self, token, uid, video_id, total_ms=0):
        super().__init__()
        self.token = token
        self.uid = uid
        self.video_id = video_id

        self._started = False
        self._start_lock = threading.Lock()
        self._stopped = False
        self._reported_final = False
        self._total_ms = total_ms
        self._last_ms = 0
        self._last_report_wall = None
        self._session_watched_ms = 0

    def onPlayBackStarted(self):
        self._mark_started()

    # The monitor loop does the reporting so the final report happens once.
    def onPlayBackStopped(self):
        self._stopped = True

    def onPlayBackEnded(self):
        # Reached the end: report the full duration as the position
        if self._total_ms:
            self._last_ms = self._total_ms
        self._stopped = True

    def onPlayBackError(self):
        self._stopped = True

    def _mark_started(self):
        with self._start_lock:
            if self._started:
                return
            self._last_report_wall = time.time()
            self._refresh_position()
            self._started = True
            kodi.log('Playback started uid={0} vid={1} total={2:.0f}ms'.format(
                self.uid, self.video_id, self._total_ms))

    def _refresh_position(self):
        """Update cached position/total while the player is still alive."""
        try:
            if self.isPlaying():
                self._last_ms = self.getTime() * 1000
                total = self.getTotalTime() * 1000
                if total > 0:
                    self._total_ms = total
        except Exception:
            pass

    def _accrue_and_report(self, retries=0):
        now = time.time()
        self._session_watched_ms += (now - self._last_report_wall) * 1000
        self._last_report_wall = now
        # get_token() is a cheap cache hit; it also picks up a refreshed token
        # if the old one expired during a long playback
        self.token = api.get_token() or self.token
        api.report_progress(
            self.token,
            self.uid,
            self.video_id,
            self._last_ms,
            self._total_ms,
            self._session_watched_ms,
            retries=retries,
        )

    def _final_report(self):
        if self._started and not self._reported_final:
            self._reported_final = True
            # The final report carries the resume position: worth retrying
            self._accrue_and_report(retries=3)

    def monitor(self):
        """Block until playback finishes, sending periodic progress reports."""
        mon = xbmc.Monitor()

        # Wait for playback to actually start
        waited = 0
        while not mon.abortRequested() and not self._stopped and not self._started and waited < self.START_TIMEOUT:
            if self.isPlayingVideo():
                self._mark_started()
                break
            xbmc.sleep(500)
            waited += 0.5

        if not self._started:
            kodi.log('Playback never started; no progress will be reported')
            return

        tick = 0
        while not mon.abortRequested() and not self._stopped:
            xbmc.sleep(1000)
            if not self.isPlaying():
                break
            self._refresh_position()
            tick += 1
            if tick >= self.REPORT_INTERVAL:
                self._accrue_and_report()
                tick = 0

        self._final_report()
