#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
DeckPad Studio · PC 브릿지 서버  v1.0.0
------------------------------------------------------------------
노트8 공폰을 가로로 거치해 PC 모니터·런처로 쓰는 deck-studio.html 에
실시간 PC 상태(CPU/GPU/메모리/디스크/네트워크/배터리/전력/미디어/볼륨)를
공급하고, 앱 실행·전원·볼륨 같은 동작을 처리하는 초경량 로컬 서버입니다.

  · Python 표준 라이브러리만으로 동작 (psutil 없이 OK / 있으면 자동 활용)
  · Windows PowerShell·WMI·ctypes 보조 (외부 패키지 설치 불필요)
  · 같은 와이파이의 폰이  http://<PC IP>:8766  을 열면 deck-studio.html 을
    직접 서빙하고, 페이지가 자동으로 이 서버에 붙습니다. (설정 입력 불필요)

실행:  python gene_deck_server.py            (포트 8766)
       pythonw gene_deck_server.py           (창 없이)
       python gene_deck_server.py --port 8766 --no-web

API:
  GET  /                 → deck-studio.html (같은 폴더/…/web 에 있을 때)
  GET  /api/ping         → {"ok":true,...}
  GET  /api/stats        → 실시간 상태 JSON (2초마다 폴링)
  POST /api/action       → {"type":"launch|open_url|open_path|media|volume|mic|power|pc_check", ...}
"""
from __future__ import annotations

import argparse
import ctypes
import glob
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

VERSION = "1.0.0"
APP_NAME = "gene-deck-bridge"
DEFAULT_PORT = 8766
IS_WIN = os.name == "nt"
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

_lock = threading.Lock()
_state = {
    "cpu_times": None,      # (total, idle)
    "net": None,            # (bytes_recv, bytes_sent, ts)
    "net_time": 0.0,
    "gpu": {"percent": None, "temp_c": None, "short": None, "model": None, "ts": 0.0},
    "media": {"title": None, "artist": None, "source": None, "playing": False, "art": None, "ts": 0.0},
    "gpu_busy": False,
    "stats_ts": 0.0,
    "started": time.time(),
}
_vol_ctl = None
_vol_tried = False
_t0 = time.time()

try:  # 선택 사항: 있으면 더 정확·빠름
    import psutil  # type: ignore
except Exception:  # pragma: no cover
    psutil = None


# ----------------------------------------------------------------------------
# 유틸
# ----------------------------------------------------------------------------
def _clamp(v, a, b):
    try:
        return max(a, min(b, float(v)))
    except Exception:
        return a


def _run(cmd, timeout=4.0):
    """짧은 명령 실행 → (rc, stdout) 。 Windows 에서 콘솔 창 없이."""
    try:
        kw = {}
        if IS_WIN:
            si = subprocess.STARTUPINFO()
            si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            kw["startupinfo"] = si
            kw["creationflags"] = 0x08000000  # CREATE_NO_WINDOW
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, **kw)
        return p.returncode, (p.stdout or "").strip()
    except Exception:
        return -1, ""


def _powershell(script, timeout=5.0):
    if not IS_WIN:
        return -1, ""
    return _run(
        ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script],
        timeout=timeout,
    )


# ----------------------------------------------------------------------------
# CPU
# ----------------------------------------------------------------------------
if IS_WIN:
    class _FILETIME(ctypes.Structure):
        _fields_ = [("lo", ctypes.c_uint32), ("hi", ctypes.c_uint32)]

    def _ft(v):
        return (v.hi << 32) | v.lo

    def _win_cpu_times():
        idle, kernel, user = _FILETIME(), _FILETIME(), _FILETIME()
        if ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)):
            k = _ft(kernel)
            u = _ft(user)
            return k + u, _ft(idle)
        return None


def _linux_cpu_times():
    try:
        with open("/proc/stat", "r", encoding="utf-8") as f:
            parts = f.readline().split()
        vals = [int(x) for x in parts[1:9]]
        idle = vals[3] + (vals[4] if len(vals) > 4 else 0)
        return sum(vals), idle
    except Exception:
        return None


def cpu_percent():
    now = time.time()
    # 1) psutil
    if psutil is not None:
        try:
            p = psutil.cpu_percent(interval=None)
            if p is not None:
                return round(float(p), 1)
        except Exception:
            pass
    times = None
    if IS_WIN:
        times = _win_cpu_times()
    elif sys.platform.startswith("linux"):
        times = _linux_cpu_times()
    if not times:
        return 0.0
    with _lock:
        prev = _state["cpu_times"]
        _state["cpu_times"] = times
    if prev is None:
        # 첫 호출: 아주 짧게 한 번 더 샘플링
        time.sleep(0.18)
        if IS_WIN:
            times = _win_cpu_times()
        elif sys.platform.startswith("linux"):
            times = _linux_cpu_times()
        if not times:
            return 0.0
        with _lock:
            prev = _state["cpu_times"]
            _state["cpu_times"] = times
    dtot = times[0] - prev[0]
    didle = times[1] - prev[1]
    if dtot <= 0:
        return 0.0
    return round(_clamp((dtot - didle) * 100.0 / dtot, 0.0, 100.0), 1)


def cpu_ghz():
    try:
        if psutil is not None:
            f = psutil.cpu_freq()
            if f and f.current:
                return round(f.current / 1000.0, 2)
    except Exception:
        pass
    if IS_WIN:
        try:
            import winreg  # type: ignore
            k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0")
            mhz, _ = winreg.QueryValueEx(k, "~MHz")
            return round(float(mhz) / 1024.0, 2)
        except Exception:
            pass
    elif sys.platform.startswith("linux"):
        try:
            with open("/proc/cpuinfo", "r", encoding="utf-8") as f:
                for line in f:
                    if line.lower().startswith("cpu mhz"):
                        return round(float(line.split(":")[1].strip()) / 1024.0, 2)
        except Exception:
            pass
    return None


# ----------------------------------------------------------------------------
# 메모리
# ----------------------------------------------------------------------------
if IS_WIN:
    class _MEMORYSTATUSEX(ctypes.Structure):
        _fields_ = [
            ("dwLength", ctypes.c_uint32),
            ("dwMemoryLoad", ctypes.c_uint32),
            ("ullTotalPhys", ctypes.c_uint64),
            ("ullAvailPhys", ctypes.c_uint64),
            ("ullTotalPageFile", ctypes.c_uint64),
            ("ullAvailPageFile", ctypes.c_uint64),
            ("ullTotalVirtual", ctypes.c_uint64),
            ("ullAvailVirtual", ctypes.c_uint64),
            ("ullAvailExtendedVirtual", ctypes.c_uint64),
        ]


def mem_info():
    used_gb = total_gb = 0.0
    percent = 0.0
    ok = False
    if IS_WIN:
        try:
            st = _MEMORYSTATUSEX()
            st.dwLength = ctypes.sizeof(_MEMORYSTATUSEX)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st)):
                total_gb = st.ullTotalPhys / (1024.0 ** 3)
                used_gb = (st.ullTotalPhys - st.ullAvailPhys) / (1024.0 ** 3)
                percent = float(st.dwMemoryLoad)
                ok = True
        except Exception:
            ok = False
    elif sys.platform.startswith("linux"):
        try:
            info = {}
            with open("/proc/meminfo", "r", encoding="utf-8") as f:
                for line in f:
                    k, v = line.split(":", 1)
                    info[k] = int(v.strip().split()[0])
            total = info.get("MemTotal", 0)
            avail = info.get("MemAvailable", info.get("MemFree", 0))
            if total:
                total_gb = total / (1024.0 ** 2)
                used_gb = (total - avail) / (1024.0 ** 2)
                percent = (total - avail) * 100.0 / total
                ok = True
        except Exception:
            ok = False
    if not ok and psutil is not None:
        try:
            vm = psutil.virtual_memory()
            total_gb = vm.total / (1024.0 ** 3)
            used_gb = (vm.total - vm.available) / (1024.0 ** 3)
            percent = vm.percent
            ok = True
        except Exception:
            pass
    return {"percent": round(_clamp(percent, 0, 100), 1), "used_gb": round(used_gb, 1), "total_gb": round(total_gb, 1)}


# ----------------------------------------------------------------------------
# 디스크
# ----------------------------------------------------------------------------
def disk_info():
    drive = "C:" if IS_WIN else "/"
    path = "C:\\" if IS_WIN else "/"
    try:
        u = shutil.disk_usage(path)
        total_gb = u.total / (1024.0 ** 3)
        used_gb = u.used / (1024.0 ** 3)
        pct = used_gb * 100.0 / total_gb if total_gb else 0.0
        return {"drive": drive, "percent": round(_clamp(pct, 0, 100), 1), "used_gb": round(used_gb, 1), "total_gb": round(total_gb, 1)}
    except Exception:
        return {"drive": drive, "percent": 0.0, "used_gb": 0.0, "total_gb": 0.0}


# ----------------------------------------------------------------------------
# 네트워크 속도 (KB/s)
# ----------------------------------------------------------------------------
def _net_bytes():
    if psutil is not None:
        try:
            c = psutil.net_io_counters()
            return int(c.bytes_recv), int(c.bytes_sent)
        except Exception:
            pass
    if IS_WIN:
        rc, out = _run(["netstat", "-e"], timeout=2.5)
        if rc == 0:
            for line in out.splitlines():
                s = line.strip()
                low = s.lower()
                # Windows 표시 언어마다 다름: Bytes / 바이트 / バイト
                if low.startswith("bytes") or s.startswith("바이트") or s.startswith("バイト"):
                    nums = re.findall(r"\d+", s)
                    if len(nums) >= 2:
                        # netstat -e: Bytes = 수신, 송신
                        return int(nums[0]), int(nums[1])
    elif sys.platform.startswith("linux"):
        try:
            rx = tx = 0
            with open("/proc/net/dev", "r", encoding="utf-8") as f:
                for line in f.readlines()[2:]:
                    if ":" not in line:
                        continue
                    name, data = line.split(":", 1)
                    if name.strip() == "lo":
                        continue
                    cols = data.split()
                    rx += int(cols[0])
                    tx += int(cols[8])
            return rx, tx
        except Exception:
            pass
    return None


def net_rates():
    cur = _net_bytes()
    now = time.time()
    if cur is None:
        return {"down_kbps": 0.0, "up_kbps": 0.0}
    with _lock:
        prev = _state["net"]
        pt = _state["net_time"]
        _state["net"] = cur
        _state["net_time"] = now
    if prev is None or now - pt <= 0:
        return {"down_kbps": 0.0, "up_kbps": 0.0}
    dt = now - pt
    down = max(0.0, (cur[0] - prev[0]) / dt / 1024.0)
    up = max(0.0, (cur[1] - prev[1]) / dt / 1024.0)
    return {"down_kbps": round(down, 1), "up_kbps": round(up, 1)}


# ----------------------------------------------------------------------------
# GPU · 전력/배터리
# ----------------------------------------------------------------------------
def _gpu_sample():
    """nvidia-smi → Windows GPU 성능 카운터(WMI) 순서로 시도. 실패해도 조용히 None."""
    gpu = {"percent": None, "temp_c": None, "short": None, "model": None}
    if shutil.which("nvidia-smi"):
        rc, out = _run(
            ["nvidia-smi", "--query-gpu=utilization.gpu,temperature.gpu,clocks.gr,name", "--format=csv,noheader,nounits"],
            timeout=3.0,
        )
        if rc == 0 and out:
            row = out.splitlines()[0].split(",")
            try:
                gpu["percent"] = _clamp(float(row[0]), 0, 100)
                gpu["temp_c"] = float(row[1])
                gpu["short"] = "%.1fG" % (float(row[2]) / 1000.0)
                gpu["model"] = row[3].strip()
                return gpu
            except Exception:
                pass
    if IS_WIN:
        try:
            rc, out = _powershell(
                "$n=(Get-CimInstance Win32_VideoController | Select-Object -First 1 -ExpandProperty Name);"
                "try{$e=Get-CimInstance Win32_PerfFormattedData_GPUPerformanceCounters_GPUEngine -ErrorAction Stop;"
                "$u=($e | Where-Object {$_.Name -like '*engtype_3D*'} | Measure-Object -Property UtilizationPercentage -Sum).Sum;"
                "Write-Output \"$u|$n\"}catch{Write-Output \"|$n\"}",
                timeout=5.0,
            )
            if rc == 0 and out:
                part = out.strip().splitlines()[-1].split("|")
                if len(part) >= 2:
                    if part[0] not in ("", None):
                        gpu["percent"] = _clamp(float(part[0]), 0, 100)
                    gpu["model"] = part[1].strip() or None
        except Exception:
            pass
    return gpu


def _gpu_worker():
    while True:
        try:
            # 폰이 보고 있을 때만 GPU 샘플링 (8GB PC 경량화: 안 볼 땐 PowerShell 안 씀)
            if time.time() - _state.get("stats_ts", 0) < 25:
                g = _gpu_sample()
                with _lock:
                    prev = _state["gpu"]
                    gv = dict(g)
                    gv["ts"] = time.time()
                    if gv.get("percent") is None and prev.get("percent") is not None and time.time() - prev.get("ts", 0) < 45:
                        gv["percent"] = prev["percent"]
                        gv["temp_c"] = gv.get("temp_c") if gv.get("temp_c") is not None else prev.get("temp_c")
                        gv["short"] = gv.get("short") or prev.get("short")
                    if not gv.get("model") and prev.get("model"):
                        gv["model"] = prev["model"]
                    _state["gpu"] = gv
        except Exception:
            pass
        time.sleep(12.0)


if IS_WIN:
    class _SYSTEM_POWER_STATUS(ctypes.Structure):
        _fields_ = [
            ("ACLineStatus", ctypes.c_ubyte),
            ("BatteryFlag", ctypes.c_ubyte),
            ("BatteryLifePercent", ctypes.c_ubyte),
            ("SystemStatusFlag", ctypes.c_ubyte),
            ("BatteryLifeTime", ctypes.c_uint32),
            ("BatteryFullLifeTime", ctypes.c_uint32),
        ]


def power_info():
    batt = None
    charging = None
    if psutil is not None:
        try:
            b = psutil.sensors_battery()
            if b is not None:
                batt = round(float(b.percent), 0)
                charging = bool(b.power_plugged)
        except Exception:
            pass
    if batt is None and IS_WIN:
        try:
            st = _SYSTEM_POWER_STATUS()
            if ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(st)):
                if st.BatteryLifePercent != 255:
                    batt = float(st.BatteryLifePercent)
                charging = st.ACLineStatus == 1
        except Exception:
            pass
    if batt is None:
        # 데스크탑/콘센트 전원: 와트를 직접 잴 수 없으면 AC 상태로 표시
        return {"watts": None, "label": "콘센트 연결" if IS_WIN else "로컬 테스트", "battery_percent": None, "charging": charging}
    return {"watts": None, "label": "노트북 배터리", "battery_percent": batt, "charging": charging}


# ----------------------------------------------------------------------------
# 미디어(창 제목 기반, 가벼움) · 볼륨
# ----------------------------------------------------------------------------
# 미디어 바에 '재생 중'으로 표시할 프로세스만 허용한다.
# 계산기·사진·설정 같은 UWP 앱(호스트 ApplicationFrameHost.exe), 탐색기·PowerShell·메모장 같은
# 일반 창은 여기 없으므로 '재생 정보 없음'으로 걸러진다.
_MEDIA_SOURCES = {
    # 브라우저 (창 제목이 실제 페이지 제목일 때만)
    "chrome.exe": "Chrome", "msedge.exe": "Edge", "firefox.exe": "Firefox", "whale.exe": "Whale",
    "brave.exe": "Brave", "opera.exe": "Opera", "operagx.exe": "Opera",
    # 음악·영상 플레이어
    "spotify.exe": "Spotify",
    "potplayermini64.exe": "PotPlayer", "potplayermini.exe": "PotPlayer", "potplayer.exe": "PotPlayer",
    "vlc.exe": "VLC", "youtube.exe": "YouTube", "music.ui.exe": "Groove",
    "melon.exe": "Melon", "melonplayer.exe": "Melon", "kakaomelon.exe": "Melon",
    "kmplayer.exe": "KMPlayer", "gomplayer.exe": "GOM Player", "mpv.exe": "mpv",
    "foobar2000.exe": "foobar2000", "aimp.exe": "AIMP", "musicbee.exe": "MusicBee",
    "itunes.exe": "iTunes", "amazon music.exe": "Amazon Music", "applemusic.exe": "Apple Music",
}
_MEDIA_BROWSERS = {"chrome.exe", "msedge.exe", "firefox.exe", "whale.exe", "brave.exe", "opera.exe", "operagx.exe"}
_MEDIA_GENERIC_TITLES = {
    "", "chrome", "google chrome", "microsoft edge", "microsoft\u200b edge", "mozilla firefox", "whale",
    "about:blank", "새 탭", "new tab", "시작", "start",
}
_NO_MEDIA = {"title": None, "artist": None, "source": None, "playing": False, "art": None}


def _foreground():
    """(title, process_name) — Windows 전용, 실패 시 (None, None)."""
    if not IS_WIN:
        return None, None
    try:
        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return None, None
        n = user32.GetWindowTextLengthW(hwnd)
        buf = ctypes.create_unicode_buffer(n + 2)
        user32.GetWindowTextW(hwnd, buf, n + 2)
        pid = ctypes.c_ulong(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        name = None
        try:
            if psutil is not None:
                name = psutil.Process(pid.value).name()
            else:
                k32 = ctypes.windll.kernel32
                h = k32.OpenProcess(0x1000, False, pid.value)
                if h:
                    b = ctypes.create_unicode_buffer(520)
                    size = ctypes.c_ulong(520)
                    if k32.QueryFullProcessImageNameW(h, 0, b, ctypes.byref(size)):
                        name = b.value.split("\\")[-1]
                    k32.CloseHandle(h)
        except Exception:
            pass
        return buf.value, name
    except Exception:
        return None, None


def _media_sample():
    """맨 앞 창이 실제 미디어·브라우저 창일 때만 '재생 중' 정보를 만든다.

    - 허용: 크롬·엣지·파이어폭스·웨일 등 브라우저, YouTube·Spotify·PotPlayer·VLC·멜론 등 플레이어
    - 제외: ApplicationFrameHost(계산기·사진·설정 등 UWP), 탐색기·PowerShell·메모장 같은 일반 창
    - 브라우저는 실제 페이지 제목이 있을 때만 ('새 탭'·'New Tab' 등 빈 창은 제외)
    """
    title, proc = _foreground()
    if not title or not proc:
        return dict(_NO_MEDIA)
    key = proc.lower()
    src = _MEDIA_SOURCES.get(key)
    if not src:
        return dict(_NO_MEDIA)
    clean = title.strip()
    for suf in (" - Google Chrome", " - Microsoft\u200b Edge", " - Microsoft Edge", " - Mozilla Firefox", " - Whale"):
        if clean.endswith(suf):
            clean = clean[: -len(suf)].strip()
            break
    low = clean.lower()
    if low in _MEDIA_GENERIC_TITLES or low.startswith("새 탭") or low.startswith("new tab") or low.startswith("about:"):
        return dict(_NO_MEDIA)
    if key in _MEDIA_BROWSERS and len(clean) < 2:
        return dict(_NO_MEDIA)
    parts = [p.strip() for p in clean.split(" - ") if p.strip()]
    t = parts[0] if parts else clean
    artist = parts[1] if len(parts) > 1 else src
    return {"title": t[:90], "artist": (artist or "")[:60], "source": src, "playing": True, "art": None}


def _media_worker():
    while True:
        try:
            m = _media_sample()
            m["ts"] = time.time()
            with _lock:
                _state["media"] = m
        except Exception:
            pass
        time.sleep(2.5)


def _vol_with(fn):
    """COM 은 스레드마다 초기화가 필요하므로 요청 스레드 안에서 볼륨 컨트롤을 만들고 fn(ctl) 실행."""
    if not IS_WIN:
        return None
    comtypes = None
    try:
        import comtypes
        try:
            comtypes.CoInitialize()
        except Exception:
            pass
        from ctypes import cast, POINTER
        from comtypes import CLSCTX_ALL
        from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume  # type: ignore
        dev = AudioUtilities.GetSpeakers()
        # pycaw 신버전: AudioDevice.EndpointVolume / 구버전: IMMDevice.Activate
        if hasattr(dev, "EndpointVolume"):
            ctl = dev.EndpointVolume
        else:
            itf = dev.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
            ctl = cast(itf, POINTER(IAudioEndpointVolume))
        return fn(ctl)
    except Exception:
        try:
            import traceback
            with open(os.path.join(BASE_DIR, "vol_error.log"), "a", encoding="utf-8") as _lf:
                _lf.write(time.strftime("%Y-%m-%d %H:%M:%S ") + traceback.format_exc() + "\n")
        except Exception:
            pass
        return None
    finally:
        if comtypes is not None:
            try:
                comtypes.CoUninitialize()
            except Exception:
                pass


def volume_info():
    def _f(ctl):
        return {"percent": round(float(ctl.GetMasterVolumeLevelScalar()) * 100.0), "muted": bool(ctl.GetMute())}
    v = _vol_with(_f)
    return v if v is not None else {"percent": None, "muted": None}


def mic_muted():
    return None


# ----------------------------------------------------------------------------
# 앱 실행 · 동작
# ----------------------------------------------------------------------------
_APP_PATTERNS = {
    "chrome": [r"C:\Program Files\Google\Chrome\Application\chrome.exe", r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"],
    "msedge": [r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe", r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"],
    "3dsmax": [r"C:\Program Files\Autodesk\3ds Max*\3dsmax.exe"],
    "blender": [r"C:\Program Files\Blender Foundation\Blender*\blender.exe"],
    "photoshop": [r"C:\Program Files\Adobe\Adobe Photoshop*\Photoshop.exe"],
    "paintdotnet": [r"C:\Program Files\paint.net\paintdotnet.exe"],
    "affinitydesigner": [r"C:\Program Files\Affinity\*Designer*\Designer.exe"],
    "epicgames": [r"C:\Program Files (x86)\Epic Games\Launcher\Portal\Binaries\Win32\EpicGamesLauncher.exe", r"C:\Program Files\Epic Games\Launcher\Portal\Binaries\Win32\EpicGamesLauncher.exe"],
    "steam": [r"C:\Program Files (x86)\Steam\steam.exe", r"C:\Program Files\Steam\steam.exe"],
    "discord": [os.path.join(os.environ.get("LOCALAPPDATA", ""), r"Discord\Update.exe")],
    "kakaotalk": [os.path.join(os.environ.get("LOCALAPPDATA", ""), r"Kakao\KakaoTalk\KakaoTalk.exe"), r"C:\Program Files (x86)\Kakao\KakaoTalk\KakaoTalk.exe", r"C:\Program Files\Kakao\KakaoTalk\KakaoTalk.exe"],
    "opensky": [r"C:\Muse\Opensky\Opensky.exe", r"C:\Muse\Opensky*\*.exe"],
    "muselink": [r"C:\MuseLink\*.exe", r"C:\MuseLink\*\*.exe"],
    "aigo": [r"C:\AI-GO\*.exe", r"C:\Users\*\AI:GO\*.exe", r"C:\Users\*\aigo\*.exe"],
}
_APP_ARGS = {
    "discord": ["--processStart", "Discord.exe"],
    "notepad": [], "calc": [], "taskmgr": [], "control": [], "explorer": [], "cleanmgr": [],
}
_SYS_EXES = {
    "notepad": "notepad.exe", "calc": "calc.exe", "taskmgr": "taskmgr.exe",
    "control": "control.exe", "explorer": "explorer.exe", "cleanmgr": "cleanmgr.exe",
    "ncpa": "ncpa.cpl", "sndvol": "sndvol.exe", "mmsys": "mmsys.cpl",
}
_PATHS = {
    "downloads": os.path.join(os.path.expanduser("~"), "Downloads"),
    "c_muse": r"C:\Muse",
    "home": os.path.expanduser("~"),
}


def _load_apps_json():
    try:
        with open(os.path.join(BASE_DIR, "apps.json"), "r", encoding="utf-8") as f:
            j = json.load(f)
            return j if isinstance(j, dict) else {}
    except Exception:
        return {}


def _resolve_app(app):
    """앱 id → (path, args) 또는 None."""
    app = str(app or "").strip().lower()
    if not app:
        return None
    custom = _load_apps_json().get(app)
    if isinstance(custom, str):
        return custom, []
    if isinstance(custom, dict):
        p = custom.get("path") or custom.get("cmd")
        if isinstance(p, list) and p:
            return p[0], p[1:]
        if p:
            return p, list(custom.get("args") or [])
    if app in _SYS_EXES:
        exe = _SYS_EXES[app]
        if IS_WIN:
            full = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", exe)
            return (full if os.path.exists(full) else exe), []
        return exe, []
    if app == "mixer":
        if IS_WIN:
            p = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "sndvol.exe")
            if os.path.exists(p):
                return p, []
            return "ms-settings:apps-volume", []
    for pat in _APP_PATTERNS.get(app, []):
        if not pat:
            continue
        hits = glob.glob(pat)
        for h in hits:
            if os.path.isfile(h):
                return h, list(_APP_ARGS.get(app, []))
    return None


def _spawn(path, args=None):
    args = args or []
    if IS_WIN:
        if re.match(r"^(https?://|ms-settings:|mailto:)", path, re.I):
            if path.lower().startswith("ms-settings:"):
                os.startfile(path)  # type: ignore[attr-defined]
                return True
            webbrowser.open(path)
            return True
        if os.path.exists(path):
            if args:
                subprocess.Popen([path] + list(args), close_fds=True)
            else:
                os.startfile(path)  # type: ignore[attr-defined]
            return True
        # PATH의 시스템 실행 파일
        exe = shutil.which(path) or path
        try:
            subprocess.Popen([exe] + list(args), close_fds=True)
            return True
        except Exception:
            return False
    # 비Windows(로컬 테스트): 실행하지 않고 성공 응답만
    return False


def _send_media_key(op):
    if not IS_WIN:
        return False
    vk = {"next": 0xB0, "prev": 0xB1, "stop": 0xB2, "playpause": 0xB3}.get(op)
    if vk is None:
        return False
    try:
        u = ctypes.windll.user32
        u.keybd_event(vk, 0, 0, 0)
        u.keybd_event(vk, 0, 2, 0)
        return True
    except Exception:
        return False


def _set_volume(percent, muted=None):
    def _f(ctl):
        if percent is not None:
            ctl.SetMasterVolumeLevelScalar(_clamp(percent, 0, 100) / 100.0, None)
        if muted is not None:
            ctl.SetMute(bool(muted), None)
        return True
    return bool(_vol_with(_f))


def _set_mic_muted(muted):
    """AudioDeviceCmdlets(PowerShell 모듈)가 있으면 마이크 음소거 전환."""
    if not IS_WIN:
        return False, "Windows 전용"
    flag = "$true" if muted else "$false"
    rc, out = _powershell(
        "if(Get-Command Set-AudioDevice -ErrorAction SilentlyContinue){Set-AudioDevice -RecordingMute %s; Write-Output OK}else{Write-Output NOMOD}" % flag,
        timeout=5.0,
    )
    if rc == 0 and out.strip().endswith("OK"):
        return True, ""
    if "NOMOD" in out:
        return False, "마이크 제어 도구 미설치 (PowerShell AudioDeviceCmdlets 필요)"
    return False, "마이크 제어 실패"


def _pc_check():
    cpu = cpu_percent()
    mem = mem_info()
    dsk = disk_info()
    up = time.time() - _t0
    d = int(up // 86400)
    h = int(up % 86400 // 3600)
    m = int(up % 3600 // 60)
    up_txt = ("%d일 %d시간" % (d, h)) if d else (("%d시간 %d분" % (h, m)) if h else ("%d분" % m))
    return "PC 점검 OK · CPU %s%% · RAM %s%% · C: 여유 %s%% · 서버 가동 %s" % (
        cpu, mem["percent"], round(100 - dsk["percent"], 1), up_txt
    )


def do_action(payload):
    t = str(payload.get("type") or "").strip().lower()
    if t == "launch":
        app = payload.get("app")
        r = _resolve_app(app)
        if not r:
            return {"ok": False, "note": "%s 경로를 찾지 못했습니다 (apps.json에 추가)" % app}
        ok = _spawn(r[0], r[1])
        return {"ok": bool(ok), "note": ("%s 실행" % app) if ok else ("%s 실행 실패" % app)}
    if t == "open_url":
        url = str(payload.get("url") or "")
        if not re.match(r"^https?://", url, re.I):
            return {"ok": False, "note": "허용되지 않은 주소"}
        if IS_WIN:
            webbrowser.open(url)
            return {"ok": True}
        return {"ok": False, "note": "Windows 전용"}
    if t == "open_path":
        key = str(payload.get("path") or "")
        p = _PATHS.get(key)
        if not p:
            return {"ok": False, "note": "허용되지 않은 경로"}
        if not os.path.exists(p):
            return {"ok": False, "note": "폴더가 없습니다: " + p}
        if IS_WIN:
            os.startfile(p)  # type: ignore[attr-defined]
            return {"ok": True}
        return {"ok": False, "note": "Windows 전용"}
    if t == "media":
        op = str(payload.get("op") or "")
        ok = _send_media_key(op)
        return {"ok": ok, "note": "" if ok else "미디어 키 전송 실패"}
    if t == "volume":
        pct = payload.get("percent")
        muted = payload.get("muted")
        ok = _set_volume(pct, muted)
        return {"ok": ok, "note": "" if ok else "볼륨 제어 도구 미설치 (pip install pycaw comtypes)"}
    if t == "mic":
        ok, note = _set_mic_muted(bool(payload.get("muted")))
        return {"ok": ok, "note": note}
    if t == "power":
        if not payload.get("confirm"):
            return {"ok": False, "note": "확인 필요"}
        mode = str(payload.get("mode") or "")
        if not IS_WIN:
            return {"ok": False, "note": "Windows 전용"}
        if mode == "lock":
            subprocess.Popen(["rundll32.exe", "user32.dll,LockWorkStation"])
            return {"ok": True}
        if mode == "sleep":
            subprocess.Popen(["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"])
            return {"ok": True}
        if mode == "shutdown":
            subprocess.Popen(["shutdown", "/s", "/t", "5", "/c", "DeckPad Studio: PC 종료"])
            return {"ok": True}
        if mode == "restart":
            subprocess.Popen(["shutdown", "/r", "/t", "5", "/c", "DeckPad Studio: PC 다시 시작"])
            return {"ok": True}
        return {"ok": False, "note": "알 수 없는 전원 모드"}
    if t == "pc_check":
        return {"ok": True, "note": _pc_check()}
    return {"ok": False, "note": "알 수 없는 요청"}


# ----------------------------------------------------------------------------
# stats 조립
# ----------------------------------------------------------------------------
_boot_cache = {"ts": 0.0, "up": None}


def _trim_memory():
    """8GB PC 경량화: 요청 처리 직후 안 쓰는 작업 집합 페이지를 OS 에 반납."""
    if not IS_WIN:
        return
    try:
        ctypes.windll.psapi.EmptyWorkingSet(ctypes.windll.kernel32.GetCurrentProcess())
    except Exception:
        pass


def uptime_seconds():
    """PC 부팅 후 경과 초. Windows 는 GetTickCount64(무비용)."""
    try:
        if IS_WIN:
            ms = ctypes.windll.kernel32.GetTickCount64()
            if ms is not None:
                return int(ms // 1000)
        if sys.platform.startswith("linux"):
            with open("/proc/uptime") as f:
                return int(float(f.read().split()[0]))
        if psutil is not None:
            return int(time.time() - psutil.boot_time())
    except Exception:
        pass
    return int(time.time() - _t0)


def build_stats():
    with _lock:
        g = dict(_state["gpu"])
        m = dict(_state["media"])
        _state["stats_ts"] = time.time()
    gpu = {"percent": g.get("percent"), "temp_c": g.get("temp_c"), "short": g.get("short"), "model": g.get("model")}
    if gpu["percent"] is not None:
        gpu["percent"] = round(float(gpu["percent"]), 1)
    mem = mem_info()
    up = uptime_seconds()
    vol = volume_info()
    try:
        _trim_memory()
    except Exception:
        pass
    return {
        "ok": True,
        "app": APP_NAME,
        "version": VERSION,
        "hostname": platform.node() or "PC",
        "os": platform.platform(),
        "uptime_sec": up,
        "cpu": {"percent": cpu_percent(), "ghz": cpu_ghz()},
        "gpu": gpu,
        "mem": mem,
        "disk": disk_info(),
        "net": net_rates(),
        "power": power_info(),
        "media": {
            "title": m.get("title"), "artist": m.get("artist"), "source": m.get("source"),
            "playing": bool(m.get("playing")), "art": m.get("art"), "level": None,
        },
        "volume": vol,
        "mic_muted": None,
        "caps": {"volume": vol.get("percent") is not None, "psutil": psutil is not None},
        "ts": int(time.time()),
    }
    # 호출자(build_stats) 쪽에서 _trim_memory 호출


# ----------------------------------------------------------------------------
# HTML 서빙
# ----------------------------------------------------------------------------
def find_html(explicit=None):
    cands = []
    if explicit:
        cands.append(explicit)
    cands += [
        os.path.join(BASE_DIR, "deck-studio.html"),
        os.path.join(BASE_DIR, "web", "deck-studio.html"),
        os.path.join(os.path.dirname(BASE_DIR), "web", "deck-studio.html"),
    ]
    for c in cands:
        if c and os.path.isfile(c):
            return c
    return None


_HTML_PATH = None
_NO_WEB = False
_FALLBACK_PAGE = """<!doctype html><meta charset="utf-8"><title>DeckPad Studio</title>
<body style="background:#0b0d12;color:#e5e7eb;font-family:sans-serif;padding:24px">
<h2>DeckPad Studio PC 브릿지 작동 중</h2>
<p>deck-studio.html 파일을 <code>gene_deck_server.py</code> 옆(또는 web 폴더)에 두면 이 주소에서 바로 열립니다.</p>
<p><a style="color:#60a5fa" href="/api/stats">/api/stats</a></p></body>"""


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "DeckBridge/" + VERSION

    def log_message(self, fmt, *args):  # 조용하게
        if _QUIET or sys.stderr is None:
            return
        try:
            sys.stderr.write("[%s] %s\n" % (time.strftime("%H:%M:%S"), fmt % args))
        except Exception:
            pass

    def _cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Private-Network", "true")
        self.send_header("Access-Control-Max-Age", "600")

    def _json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self._cors()
        self.end_headers()
        self.wfile.write(body)
        try:
            self.wfile.flush()
        except Exception:
            pass
        _trim_memory()  # 응답을 다 보낸 뒤 작업 집합 반납

    def _html(self, text, code=200):
        body = text.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self._cors()
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self):
        path = urlparse(self.path).path or "/"
        if path in ("/", "/index.html", "/deck-studio.html"):
            if _HTML_PATH:
                try:
                    with open(_HTML_PATH, "r", encoding="utf-8") as f:
                        return self._html(f.read())
                except Exception:
                    pass
            return self._html(_FALLBACK_PAGE)
        if path == "/api/ping":
            return self._json({"ok": True, "app": APP_NAME, "version": VERSION, "ts": int(time.time())})
        if path == "/api/stats":
            try:
                return self._json(build_stats())
            except Exception as e:
                return self._json({"ok": False, "error": str(e)}, 500)
        if path == "/favicon.ico":
            return self._json({}, 204)
        return self._json({"ok": False, "note": "not found"}, 404)

    def do_POST(self):
        path = urlparse(self.path).path or "/"
        if path != "/api/action":
            return self._json({"ok": False, "note": "not found"}, 404)
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if n > 64 * 1024:
                return self._json({"ok": False, "note": "too large"}, 413)
            raw = self.rfile.read(n) if n else b""
            payload = json.loads(raw.decode("utf-8") or "{}")
            if not isinstance(payload, dict):
                raise ValueError("bad json")
        except Exception:
            return self._json({"ok": False, "note": "잘못된 요청 형식"}, 400)
        try:
            res = do_action(payload)
        except Exception as e:
            res = {"ok": False, "note": "동작 오류: %s" % e}
        return self._json(res)


_QUIET = False


def _local_ips():
    ips = []
    try:
        import socket
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect(("8.8.8.8", 80))
            ips.append(s.getsockname()[0])
        except Exception:
            pass
        finally:
            s.close()
    except Exception:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if ip not in ips and not ip.startswith("127."):
                ips.append(ip)
    except Exception:
        pass
    return ips


class _NullOut(object):
    def write(self, *a):
        pass

    def flush(self):
        pass


def main(argv=None):
    global _HTML_PATH, _NO_WEB, _QUIET
    # pythonw(창 없는 실행)에서는 stdout/stderr 가 None
    if sys.stdout is None:
        sys.stdout = _NullOut()
    if sys.stderr is None:
        sys.stderr = _NullOut()
    for _st in (sys.stdout, sys.stderr):
        try:
            _st.reconfigure(errors="replace")  # cp949 콘솔에서 특수문자 깨짐 방지
        except Exception:
            pass
    ap = argparse.ArgumentParser(description="DeckPad Studio PC bridge " + VERSION)
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=DEFAULT_PORT)
    ap.add_argument("--html", default=None, help="deck-studio.html 경로 직접 지정")
    ap.add_argument("--no-web", action="store_true", help="HTML 서빙 대신 API 만")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args(argv)
    _QUIET = a.quiet
    _NO_WEB = a.no_web
    _HTML_PATH = None if a.no_web else find_html(a.html)

    # 초기 샘플(첫 폴링이 자연스럽도록)
    if psutil is not None:
        try:
            psutil.cpu_percent(interval=None)
        except Exception:
            pass
    try:
        cpu_percent()
        _net_bytes()
    except Exception:
        pass
    threading.Thread(target=_gpu_worker, daemon=True).start()
    threading.Thread(target=_media_worker, daemon=True).start()

    srv = ThreadingHTTPServer((a.host, a.port), Handler)
    srv.daemon_threads = True
    print("=" * 56)
    print(" DeckPad Studio PC 브릿지 v%s  (%s)" % (VERSION, platform.node()))
    print(" HTML :", _HTML_PATH or "(none - API only)")
    print(" 폰에서 열 주소:")
    for ip in _local_ips():
        print("   http://%s:%d" % (ip, a.port))
    print("   http://127.0.0.1:%d  (이 PC 브라우저)" % a.port)
    print(" 중지: Ctrl+C")
    print("=" * 56)
    sys.stdout.flush()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n종료합니다.")
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()
