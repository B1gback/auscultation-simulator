# -*- coding: utf-8 -*-
"""音频播放：优先 Windows winsound（无第三方依赖，支持循环），其他平台做兼容回退。"""
import os
import sys
import subprocess

try:
    import winsound
except Exception:      # 非 Windows
    winsound = None


class SoundPlayer:
    def __init__(self):
        self.proc = None
        self.current = None

    # ------------------------------------------------------------------
    def play(self, path, loop=True):
        self.stop()
        if not os.path.exists(path):
            return False
        self.current = path
        if winsound is not None:
            flags = winsound.SND_FILENAME | winsound.SND_ASYNC
            if loop:
                flags |= winsound.SND_LOOP
            try:
                winsound.PlaySound(path, flags)
                return True
            except Exception:
                return False
        # macOS / Linux 回退
        try:
            if sys.platform == "darwin":
                cmd = ["afplay", path]
            else:
                cmd = ["ffplay", "-nodisp", "-loglevel", "quiet",
                       "-loop", "0" if loop else "-1", "-autoexit", path]
            self.proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL,
                                         stderr=subprocess.DEVNULL)
            return True
        except Exception:
            return False

    def stop(self):
        if winsound is not None:
            try:
                winsound.PlaySound(None, 0)
            except Exception:
                pass
        if self.proc is not None:
            try:
                self.proc.terminate()
            except Exception:
                pass
            self.proc = None
        self.current = None

    @property
    def playing(self):
        return self.current is not None
