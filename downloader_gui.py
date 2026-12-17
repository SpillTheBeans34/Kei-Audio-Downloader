import io
import os
import re
import json
import urllib.parse
import urllib.request
import concurrent.futures
import sys
import queue
import random
import threading
import time
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from tkinter.scrolledtext import ScrolledText
from yt_dlp import YoutubeDL
from yt_dlp.postprocessor import PostProcessor

# A windowed app (no console) has no stdout/stderr. Some libraries (spotDL)
# print progress anyway, which would crash, so send it nowhere instead.
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")

# Pillow gives smooth transparency and proper animated GIFs. Without it,
# still PNGs/GIFs work and animated GIFs show their first frame.
try:
    from PIL import Image, ImageSequence, ImageTk
    HAVE_PIL = True
except ImportError:
    HAVE_PIL = False


# -----------------------------------------------------------------------------
# Kei's expressions
# -----------------------------------------------------------------------------
# Images live in the "expressions" folder as <name>.png or <name>.gif.
# Any that are missing fall back along this chain, ending at idle.png.
EXPRESSION_FALLBACKS = {
    "idle": None,                  # idle.png is the default face
    "downloading": "idle",
    "converting": "downloading",
    "done": "idle",
    "error": "idle",
    "botcheck": "error",
    "cancelled": "error",
    "poked": "idle",
    "poked_angry": "poked",
    "poked_angry_flustered": "poked_angry",
    # no file of its own: uses the blushing "converting" face
    "poked_flustered": "converting",
}

KEI_SIZE = (360, 450)   # size of Kei's picture (width, height)
PREVIEW_SIZE = 140      # cover preview box next to the format/quality settings


# -----------------------------------------------------------------------------
# Spotify (via spotDL): Spotify gives the track list + tags + album cover,
# the audio itself comes from the matching song on YouTube Music.
# -----------------------------------------------------------------------------
SPOTIFY_RE = re.compile(r"(open\.spotify\.com/|^spotify:)", re.IGNORECASE)


def is_playlist_url(url):
    """True for a YouTube / YouTube Music playlist page (…/playlist?list=…).

    A video link that happens to be in a playlist (watch?v=…&list=…) is not
    counted: for those the Playlist box decides whether to get the whole list.
    """
    try:
        parts = urllib.parse.urlparse(url.strip())
    except ValueError:
        return False
    host = parts.netloc.lower()
    if "youtube.com" not in host:
        return False
    query = urllib.parse.parse_qs(parts.query)
    return "list" in query and "v" not in query and parts.path.rstrip("/") in ("/playlist", "/browse")


def is_spotify_url(url):
    return bool(SPOTIFY_RE.search(url.strip()))


def spotify_date(date):
    """'2020-03-20' / '2020-03' / '2020' -> '20200320' style, or None."""
    digits = re.sub(r"\D", "", date or "")
    if len(digits) == 8:
        return digits
    if len(digits) == 6:
        return digits + "01"
    if len(digits) == 4:
        return digits + "0101"
    return None


_SPOTDL = None                  # created on first Spotify link
_SPOTDL_LOCK = threading.Lock()


class SpotifyMetadataPP(PostProcessor):
    """Runs right after yt-dlp reads the YouTube video, before anything is
    saved: replaces the YouTube details with the Spotify track's, so the
    file name, tags and cover art all come from Spotify."""

    def __init__(self):
        super().__init__()
        self.song = None
        self.position = None
        self.total = None
        self.list_name = None

    def run(self, info):
        song = self.song
        if song is None:
            return [], info

        artists = list(getattr(song, "artists", None) or [])
        main_artist = getattr(song, "artist", None) or (artists[0] if artists else "")
        info["title"] = info["track"] = song.name
        info["artist"] = ", ".join(artists) if artists else main_artist
        info["artists"] = artists or [main_artist]
        info["album"] = getattr(song, "album_name", None) or info.get("album")
        info["album_artist"] = getattr(song, "album_artist", None) or main_artist
        if getattr(song, "track_number", None):
            info["track_number"] = song.track_number
        date = spotify_date(getattr(song, "date", None))
        if date:
            info["upload_date"] = info["release_date"] = date
        info["description"] = f"Spotify: {getattr(song, 'url', '')}"

        cover = getattr(song, "cover_url", None)
        if cover:
            info["thumbnails"] = [{"url": cover, "id": "spotify"}]
            info["thumbnail"] = cover

        # Playlist/album position, for the folder, numbering and [3/36]
        if self.list_name and self.position and self.total:
            info["playlist_title"] = info["playlist"] = self.list_name
            info["playlist_index"] = info["playlist_autonumber"] = self.position
            info["n_entries"] = info["playlist_count"] = self.total
            info["__last_playlist_index"] = self.total
        return [], info


# Short bracketed groups with non-ASCII characters, i.e. emoticons like
# (⁄ ⁄•⁄ω⁄•⁄ ⁄) or (≧Д≦). Their spaces become non-breaking spaces so a line
# never wraps in the middle of one.
EMOTICON_RE = re.compile(r"\([^()\n]{1,20}\)")


def keep_emoticons_together(text):
    def fix(match):
        group = match.group(0)
        if any(ord(ch) > 127 for ch in group):
            return group.replace(" ", "\u00a0")
        return group
    return EMOTICON_RE.sub(fix, text)


# Alternate idle poses: any expressions/idle_alt*.png|gif. While idle, Kei
# switches to one now and then, holds it for a while, then goes back.
IDLE_ALT_EVERY = (20, 60)    # seconds between alternate poses (random)
IDLE_ALT_FOR = (5, 20)       # seconds an alternate pose is held (random)

# done / error / cancelled / botcheck faces go back to idle after this long
RESULT_FACE_SECONDS = 20
RESULT_FACES = {"done", "error", "cancelled", "botcheck"}

POKE_SECONDS = 2.5        # how long the poked face and line stay
POKE_STREAK_RESET = 20.0  # seconds without a poke before she calms down
POKE_ANGRY_AT = 5               # pokes in a row before she gets angry
POKE_ANGRY_FLUSTERED_AT = 10    # ...then angry AND flustered
POKE_FLUSTERED_AT = 15          # ...then she gives in and gets shy

POKE_LINES = [
    "Hey! Don't poke me! (≧Д≦)💢",
    "W-What are you doing, Sensei?! (⁄ ⁄•⁄ω⁄•⁄ ⁄)",
    "S-Stop that! I'm working here! (¬_¬)💢",
    "Hmph! Poking me won't make it go any faster! (￣^￣)",
    "Uwaa! That tickles! ...I-I mean, stop it! (≧Д≦)",
    "Are you bored, Sensei? ...N-Not that I care! (¬_¬)",
]
POKE_ANGRY_LINES = [
    "SENSEI!! If you poke me one more time...!! (#`Д´)💢",
    "I said STOP! Do you want me to delete your songs?! (≧Д≦)💢",
    "ARGHH... I'm telling Aris! (#`Д´)💢",
]
POKE_ANGRY_FLUSTERED_LINES = [
    "B-BAKA SENSEI!! STOP IT ALREADY!! (≧Д≦)💢",
    "I-I'm not blushing!! My processor is just overheating!! (#`Д´)💢",
    "Uwaaa!! Why won't you stop?! M-My face is getting all hot!! (≧Д≦)💢",
]
POKE_FLUSTERED_LINES = [
    "...F-Fine. You can poke me a little... (⁄ ⁄>⁄ ▽ ⁄<⁄ ⁄)",
    "Y-You really like poking me that much, Sensei...? (⁄ ⁄•⁄ω⁄•⁄ ⁄)",
    "I-It's not like I'm starting to enjoy this or anything!! (⁄ ⁄>⁄ ▽ ⁄<⁄ ⁄)",
    "S-Sensei... if you keep doing that, I can't concentrate on your songs... (⁄ ⁄•⁄ω⁄•⁄ ⁄)",
    "M-Maybe just a few more pokes... b-but only because you're bored! (⁄ ⁄•⁄ω⁄•⁄ ⁄)",
    "You're lucky Aris isn't here to see this, Sensei... (⁄ ⁄•⁄-⁄•⁄ ⁄)",
    "My processor is running at 100%... and it's all your fault, Sensei... (⁄ ⁄>⁄ ▽ ⁄<⁄ ⁄)",
    "F-Fine, I give up... Poke away, baka Sensei... (⁄ ⁄•⁄-⁄•⁄ ⁄)",
    "I-I've lost count of how many times you've poked me... (⁄ ⁄>⁄ ▽ ⁄<⁄ ⁄)",
]


def load_frames(path):
    """Load an image as a list of (PhotoImage, delay_ms) frames.

    Still images give one frame with delay 0. Must be called after Tk() exists.
    """
    if HAVE_PIL:
        frames = []
        with Image.open(path) as im:
            for frame in ImageSequence.Iterator(im):
                delay = frame.info.get("duration") or 100
                frames.append((ImageTk.PhotoImage(frame.convert("RGBA")), max(int(delay), 20)))
        if len(frames) == 1:
            frames = [(frames[0][0], 0)]
        return frames
    return [(tk.PhotoImage(file=path), 0)]

try:
    from yt_dlp.utils import DownloadCancelled
except ImportError:  # very old yt-dlp
    class DownloadCancelled(Exception):
        pass


class CancelledByUser(DownloadCancelled):
    """Raised from our hooks when the Cancel button is pressed."""
    msg = "S-Sensei told me to stop... Hmph! Fine! (¬_¬)"


# Formats shown in the dropdown. "original" keeps YouTube's own audio
# (usually Opus, sometimes AAC) without re-encoding: best quality, smallest file.
FORMATS = ["mp3", "flac", "wav", "original"]


# -----------------------------------------------------------------------------
# Paths
# -----------------------------------------------------------------------------
def resource_path(*parts):
    """Location of bundled files.

    Frozen (PyInstaller): the _internal folder (sys._MEIPASS).
    Running from source: the folder this script lives in.
    """
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, *parts)


def get_ffmpeg_path():
    # ffmpeg.exe / ffprobe.exe are bundled by the spec into _internal/ffmpeg,
    # and live in ./ffmpeg next to the script when running from source.
    return resource_path("ffmpeg")


FFMPEG_EXE = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
DENO_EXE = "deno.exe" if os.name == "nt" else "deno"


def get_deno_path():
    """Deno solves YouTube's JavaScript challenges (without it: HTTP 403).

    Bundled into _internal/deno by the spec; ./deno next to the script when
    running from source. Returns None if not found (yt-dlp then falls back
    to a Deno on PATH, if any).
    """
    path = resource_path("deno", DENO_EXE)
    return path if os.path.isfile(path) else None

# -----------------------------------------------------------------------------
# Saved settings (remembered between runs)
# -----------------------------------------------------------------------------
def settings_dir():
    # %APPDATA%\KeiAudioDownloader on Windows, ~/.kei_audio_downloader elsewhere
    appdata = os.environ.get("APPDATA")
    if appdata:
        return Path(appdata) / "KeiAudioDownloader"
    return Path.home() / ".kei_audio_downloader"


SETTINGS_FILE = settings_dir() / "settings.json"


def load_settings():
    try:
        with open(SETTINGS_FILE, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_settings(data):
    try:
        SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = SETTINGS_FILE.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        os.replace(tmp, SETTINGS_FILE)
    except OSError:
        pass  # not being able to save settings should never stop a download


# Where to get YouTube login cookies from. Browser names are what yt-dlp's
# cookiesfrombrowser option expects (lower-cased).
COOKIE_FILE_OPTION = "cookies.txt file"
COOKIE_SOURCES = ["None", "Firefox", "Edge", "Chrome", "Brave", COOKIE_FILE_OPTION]

HELP_TEXT = """\
HOW TO USE KEI AUDIO DOWNLOADER

Hmph... You don't know how to use me?! Fine, I'll explain it ONCE,
so read carefully, Sensei! (¬_¬)

1. Paste a YouTube or Spotify link into the URL box.
2. Choose an Output Location (Browse). Kei remembers it for next time.
3. Pick a Format, then press Download.
   Cancel stops after the current step; finished songs are kept.


FORMATS

• mp3 (default) - plays everywhere. 320 kbps is the best setting.
• original - YouTube's own audio, untouched (.opus, sometimes .m4a).
  Best quality, smallest files. Works in VLC, foobar2000, phones.
• flac - lossless copy of YouTube's audio, bigger files. The compression
  level only changes file size and speed, never the sound.
• wav - uncompressed, for editing software. No cover art.

Note: YouTube's audio is already compressed, so flac/wav can't make it
sound better than "original". They're useful when a program or device
needs those formats.

Every format except wav gets the title, artist and square cover art.


PLAYLISTS

Paste a playlist link. Songs go into a folder named after the playlist,
numbered in playlist order:
  01 - Song name.flac
The log shows progress like [3/36]. Kei waits a few seconds between songs
so YouTube is less likely to block you.

Playlist links (youtube.com/playlist?list=...) are spotted automatically.
For a link to ONE video inside a playlist (watch?v=...&list=...), tick
"Playlist" to get the whole playlist, or leave it unticked for just that song.


SPOTIFY LINKS

Paste a Spotify track, album or playlist link. Kei reads the song list
from Spotify, finds each song on YouTube Music, and downloads it with
Spotify's song name, artists, album and album cover. Albums and playlists
get their own folder automatically. Files are named "Artist - Song".

The audio itself comes from YouTube (Spotify's own audio is locked), so
once in a while Kei might grab a different version of a song, like a
live one. Songs she can't find are listed in the log.


SKIPPING SONGS YOU ALREADY HAVE

Kei remembers which songs she has downloaded (per format), so running the
same playlist again only downloads the new songs. Skipped songs show as
"⏭ Skipped" in the log. Your files and their names are never changed.

• Turn it off: Settings → Skip songs I've already downloaded.
• Deleted a song and want it back? Settings → Clear download history…
  (this only clears Kei's memory, it never deletes music).
• Downloading a song as mp3 doesn't stop you getting it as flac later.


FILE NAMES

By default each file is named after the video title. To use your own
name, untick "Use video title as filename" and type one in.


IF YOUTUBE BLOCKS YOU

"Sign in to confirm you're not a bot" or "HTTP Error 403":
• Settings → YouTube cookies → pick a browser you're logged into YouTube
  with. Firefox works best. Close that browser before downloading.
• Or choose "cookies.txt file…" and select an exported cookies file.
• Turn off your VPN if you use one.
• If it keeps happening, the app needs rebuilding with a newer yt-dlp.

Cookies act like your YouTube login: never share a cookies file.
Using an account with downloaders carries a small risk of YouTube
restricting it, so a spare account is safest for big playlists.


SETTINGS

Your output folder, format, quality and cookie choice are saved in:
  %APPDATA%\\KeiAudioDownloader\\settings.json
The download history is in the same folder (history_mp3.txt etc.).
(Settings → Open settings folder)


...There. Now you know everything. I-It's not like I wrote all this
because I wanted to help you or anything! (⁄ ⁄>⁄ ▽ ⁄<⁄ ⁄)
"""

BOT_CHECK_HINT = (
    "YouTube thinks I'm a bot?! M-Me?! How rude!! (≧Д≦)💢\n"
    "...W-Well, I guess it isn't wrong... (⁄ ⁄>⁄ ▽ ⁄<⁄ ⁄)\n\n"
    "Go to Settings (top left) → YouTube cookies and pick a browser you're logged "
    "into YouTube with... Firefox works best, and close it first, baka! "
    "Or choose 'cookies.txt file…' and give me an exported cookies file. (¬_¬)\n\n"
    "And if you're on a VPN, turn it off... N-Not that I care what you do online! (⁄ ⁄•⁄-⁄•⁄ ⁄)"
)


def clean_filename(name):
    """Make a user-typed filename safe for Windows and for yt-dlp templates."""
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip().rstrip(".")
    # % starts a yt-dlp template field, so a literal % must be doubled
    return name.replace("%", "%%")


# -----------------------------------------------------------------------------
class KeiLogger:
    """Receives yt-dlp's messages so errors show up in the log box."""

    ARCHIVE_MSG = " has already been recorded in the archive"

    def __init__(self, app):
        self.app = app
        self.errors = []
        self.skipped = 0

    def debug(self, msg):
        # yt-dlp's normal output arrives here; only the "skipped" note is shown
        if self.ARCHIVE_MSG in msg:
            self.skipped += 1
            title = msg.split(self.ARCHIVE_MSG)[0].replace("[download] ", "", 1).strip()
            self.app.log(f"⏭ You already have this one, baka! Skipping: {title} (¬_¬)")

    def info(self, msg):
        pass

    def warning(self, msg):
        # Shown so silent problems (e.g. a skipped conversion) are visible
        self.app.log(f"⚠ Hmph, yt-dlp is grumbling about something... {msg} (・_・;)")

    def error(self, msg):
        self.errors.append(msg)
        self.app.log(f"❌ Uwaa... th-this one didn't work, Sensei! {msg} (；＿；)")


# -----------------------------------------------------------------------------
class DownloaderApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Kei Audio Downloader")
        self.root.geometry("820x820")
        self.root.minsize(760, 700)

        # Tkinter is not thread-safe: the download thread puts UI updates on
        # this queue and the main thread applies them (see process_ui_queue).
        self.ui_queue = queue.Queue()
        self.downloading = False

        # Custom Progress Bar
        style = ttk.Style()
        style.theme_use("default")

        style.configure(
            "Custom.Horizontal.TProgressbar",
            troughcolor="#FFC0DE",
            background="#E73B7F",
            thickness=20
        )

        self.ffmpeg_path = get_ffmpeg_path()
        self.current_video = None

        # Remembered from last time (output folder, cookie choice)
        self.settings = load_settings()

        # Variables
        self.url_var = tk.StringVar()
        self.folder_var = tk.StringVar(value=self.settings.get("output_dir", ""))

        saved_format = self.settings.get("format", "mp3")
        if saved_format not in FORMATS:
            saved_format = "mp3"

        # Skip songs already downloaded (yt-dlp's download archive)
        self.skip_downloaded_var = tk.BooleanVar(value=self.settings.get("skip_downloaded", True))
        self.format_var = tk.StringVar(value=saved_format)
        self.quality_var = tk.StringVar(value="")

        # Set by the Cancel button, checked by the download thread's hooks
        self.cancel_event = threading.Event()
        self.thumbs_to_clean = []
        self._pp_seen = set()          # (step, video, file) already logged
        self._current_fmt = None
        self._current_pos = ""         # "Song 3 of 36... " while working on a playlist song

        self.playlist_var = tk.BooleanVar(value=False)
        self.use_title_var = tk.BooleanVar(value=True)
        self.custom_name_var = tk.StringVar(value="")

        saved_source = self.settings.get("cookie_source", "None")
        if saved_source not in COOKIE_SOURCES:
            saved_source = "None"
        self.cookie_source_var = tk.StringVar(value=saved_source)
        self.cookie_file_var = tk.StringVar(value=self.settings.get("cookie_file", ""))

        # Settings menu (cookies live here, out of the way of the main window)
        menubar = tk.Menu(root)
        settings_menu = tk.Menu(menubar, tearoff=0)
        cookie_menu = tk.Menu(settings_menu, tearoff=0)
        for source in COOKIE_SOURCES:
            label = "cookies.txt file…" if source == COOKIE_FILE_OPTION else source
            cookie_menu.add_radiobutton(
                label=label,
                value=source,
                variable=self.cookie_source_var,
                command=lambda s=source: self.choose_cookie_source(s)
            )
        settings_menu.add_command(label="How to use…", command=self.show_help)
        settings_menu.add_separator()
        settings_menu.add_cascade(label="YouTube cookies", menu=cookie_menu)
        settings_menu.add_separator()
        settings_menu.add_checkbutton(
            label="Skip songs I've already downloaded",
            variable=self.skip_downloaded_var,
            command=self.save_current_settings
        )
        settings_menu.add_command(label="Clear download history…", command=self.clear_history)
        settings_menu.add_separator()
        settings_menu.add_command(label="Open settings folder", command=self.open_settings_folder)
        menubar.add_cascade(label="Settings", menu=settings_menu)
        root.config(menu=menubar)
        self._last_cookie_source = saved_source

        # Save the output folder when the window is closed
        root.protocol("WM_DELETE_WINDOW", self.on_close)

        # ---------------------------------------------------------------
        # Layout: Kei on the left, controls on the right,
        # status / progress / log full-width underneath
        # ---------------------------------------------------------------
        top = tk.Frame(root)
        top.pack(fill=tk.X, padx=14, pady=(10, 4))

        # Kei-chan
        # Default face: expressions/idle.png (blank placeholder if it's missing)
        idle_path = resource_path("expressions", "idle.png")
        if os.path.isfile(idle_path):
            self.logo_img = tk.PhotoImage(file=idle_path)
        else:
            self.logo_img = tk.PhotoImage(width=KEI_SIZE[0], height=KEI_SIZE[1])
        self.kei_label = tk.Label(top, image=self.logo_img, cursor="hand2", bd=0)
        self.kei_label.pack(side=tk.LEFT, anchor=tk.N)
        self.kei_label.bind("<Button-1>", self.poke)

        # Expressions (see EXPRESSION_FALLBACKS) and poke state
        self.expressions = self.load_expressions()
        self.idle_alts = self.load_idle_alts()
        self.base_expression = "idle"
        self._frames = []
        self._frame_index = 0
        self._anim_job = None
        self._poke_job = None
        self._idle_alt_job = None     # waiting to start / end an alternate pose
        self.idle_alt_active = False
        self._result_job = None       # result face -> idle timer
        self.poking = False
        self.poke_streak = 0
        self.last_poke = 0.0
        self.last_poke_line = None

        # Kei as the window / taskbar icon
        self.set_window_icon(root)

        # Controls column
        form = tk.Frame(top)
        form.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(18, 0))
        form.columnconfigure(0, weight=1)

        heading = ("Segoe UI", 10, "bold")
        row = 0

        # URL
        tk.Label(form, text="URL (YouTube or Spotify)", font=heading).grid(row=row, column=0, sticky="w"); row += 1
        tk.Entry(form, textvariable=self.url_var).grid(row=row, column=0, sticky="ew", ipady=3); row += 1

        # Output Folder
        tk.Label(form, text="Output Location", font=heading).grid(row=row, column=0, sticky="w", pady=(10, 0)); row += 1
        folder_frame = tk.Frame(form)
        folder_frame.grid(row=row, column=0, sticky="ew"); row += 1
        folder_frame.columnconfigure(0, weight=1)
        tk.Entry(folder_frame, textvariable=self.folder_var).grid(row=0, column=0, sticky="ew", ipady=3)
        tk.Button(folder_frame, text="Browse", command=self.browse_folder).grid(row=0, column=1, padx=(6, 0))

        # Options
        tk.Checkbutton(
            form,
            text="Use video title as filename",
            variable=self.use_title_var,
            command=self.update_name_state
        ).grid(row=row, column=0, sticky="w", pady=(10, 0)); row += 1

        # Custom Name (only active when "use video title" is off)
        tk.Label(form, text="Custom filename (untick the box above to use)").grid(row=row, column=0, sticky="w"); row += 1
        self.custom_name_entry = tk.Entry(form, textvariable=self.custom_name_var)
        self.custom_name_entry.grid(row=row, column=0, sticky="ew", ipady=3); row += 1

        tk.Checkbutton(form, text="Playlist", variable=self.playlist_var).grid(row=row, column=0, sticky="w", pady=(6, 0)); row += 1

        # Format + quality stacked on the left, big cover preview on the right
        fmt_frame = tk.Frame(form)
        fmt_frame.grid(row=row, column=0, sticky="ew", pady=(12, 0)); row += 1
        fmt_frame.columnconfigure(1, weight=1)

        tk.Label(fmt_frame, text="Format", font=heading).grid(row=0, column=0, sticky="sw")
        self.format_box = ttk.Combobox(
            fmt_frame,
            textvariable=self.format_var,
            values=FORMATS,
            state="readonly",
            width=18
        )
        self.format_box.grid(row=1, column=0, sticky="nw")
        self.format_box.bind("<<ComboboxSelected>>", self.update_quality_options)

        self.quality_label = tk.Label(fmt_frame, text="Compression / Bitrate", font=heading)
        self.quality_label.grid(row=2, column=0, sticky="sw", pady=(14, 0))
        self.quality_box = ttk.Combobox(
            fmt_frame,
            textvariable=self.quality_var,
            state="readonly",
            width=18
        )
        self.quality_box.grid(row=3, column=0, sticky="nw")

        # Cover preview of the song currently being worked on
        self._preview_blank = tk.PhotoImage(width=PREVIEW_SIZE, height=PREVIEW_SIZE)
        self._preview_img = None
        self._preview_token = 0
        self.preview_label = tk.Label(
            fmt_frame,
            image=self._preview_blank,
            text="♪",
            compound="center",
            bg="#FFE3EF",
            fg="#E73B7F",
            font=("Segoe UI", 36, "bold"),
            bd=1,
            relief="solid",
        )
        # rows 0-3 = beside both dropdowns, centred in the space to their right
        self.preview_label.grid(row=0, column=1, rowspan=4, padx=(12, 0))
        tk.Label(
            fmt_frame,
            text="(song cover)",
            fg="#888888",
            font=("Segoe UI", 8),
        ).grid(row=4, column=1, padx=(12, 0))  # centred under the cover box
        # rows 0-3 share the cover's height, so the dropdowns sit centred beside it
        for r in range(4):
            fmt_frame.rowconfigure(r, weight=1)

        # Download / Cancel
        self.download_btn = tk.Button(
            form,
            text="Download (≧Д≦)",
            command=self.start_download,
            bg="#E73B7F",
            fg="white",
            activebackground="#C2185B",
            activeforeground="white",
            disabledforeground="#FFC0DE",
            font=("Segoe UI", 14, "bold")
        )
        self.download_btn.grid(row=row, column=0, sticky="ew", pady=(14, 0), ipady=6); row += 1

        self.cancel_btn = tk.Button(
            form,
            text="Cancel",
            command=self.cancel_download,
            state=tk.DISABLED,
            font=("Segoe UI", 10)
        )
        self.cancel_btn.grid(row=row, column=0, sticky="ew", pady=(6, 0)); row += 1

        # Status line: darker pink, bold, wraps instead of being cut off,
        # and always 2 lines tall so the window doesn't jump around
        self.progress_label = tk.Label(
            root,
            text=keep_emoticons_together("Come on Sensei... N-Not like I'm waiting to convert files for you..."),
            fg="#C2185B",
            font=("Segoe UI", 11, "bold"),
            height=2,
            justify=tk.CENTER,
            wraplength=740
        )
        self.progress_label.pack(fill=tk.X, padx=14, pady=(8, 0))
        self._real_status = self.progress_label.cget("text")
        # keep the wrap width in step with the window width
        self.progress_label.bind(
            "<Configure>",
            lambda e: self.progress_label.config(wraplength=max(e.width - 20, 200))
        )

        self.progress = ttk.Progressbar(root, mode="determinate", style="Custom.Horizontal.TProgressbar")
        self.progress.pack(fill=tk.X, padx=14, pady=(4, 6))

        # Console Log: wraps at word boundaries so emoticons stay whole
        self.log_box = ScrolledText(root, height=9, wrap=tk.WORD, font=("Segoe UI", 10))
        self.log_box.pack(fill=tk.BOTH, expand=True, padx=14, pady=(0, 12))

        # Startup: restore last format + quality
        self.update_quality_options(keep=self.settings.get("quality"))
        self.update_name_state()
        self._apply_expression("idle")
        self.process_ui_queue()

        self.log("✔ Kei is standing by (＾▽＾)")
        self.log("✔ Let's convert some songs... N-not that I wanted to help you in the first place... (≧Д≦)")

    def set_window_icon(self, root):
        """Give Windows every size in kei.ico so the taskbar icon stays sharp.

        (iconbitmap alone makes Tk pick one size and stretch it, which blurs.)
        """
        ico = resource_path("kei.ico")
        self._icon_images = []  # keep references, or Tk drops the images
        if HAVE_PIL and os.path.isfile(ico):
            try:
                with Image.open(ico) as im:
                    sizes = sorted(im.ico.sizes(), reverse=True)  # largest first
                    for size in sizes:
                        frame = im.ico.getimage(size).convert("RGBA")
                        self._icon_images.append(ImageTk.PhotoImage(frame))
                if self._icon_images:
                    root.iconphoto(True, *self._icon_images)
                    return
            except Exception:
                pass
        try:
            if os.name == "nt" and os.path.isfile(ico):
                root.iconbitmap(default=ico)
            else:
                root.iconphoto(True, self.logo_img)
        except tk.TclError:
            pass

    # -------------------------------------------------------------------------
    # Thread-safe UI helpers
    # -------------------------------------------------------------------------
    def ui(self, func, *args, **kwargs):
        """Run func on the main (Tk) thread. Safe to call from any thread."""
        self.ui_queue.put((func, args, kwargs))

    def process_ui_queue(self):
        try:
            while True:
                func, args, kwargs = self.ui_queue.get_nowait()
                try:
                    func(*args, **kwargs)
                except tk.TclError:
                    pass
        except queue.Empty:
            pass
        self.root.after(50, self.process_ui_queue)

    def _append_log(self, msg):
        self.log_box.insert(tk.END, keep_emoticons_together(msg) + "\n")
        self.log_box.see(tk.END)

    def log(self, msg):
        self.ui(self._append_log, msg)

    def set_status(self, text):
        self.ui(self._apply_status, text)

    def _apply_status(self, text):
        # Remember the real status so it comes back after a poke reaction
        self._real_status = text
        if not self.poking:
            self.progress_label.config(text=keep_emoticons_together(text))

    # -------------------------------------------------------------------------
    # Expressions + poking
    # -------------------------------------------------------------------------
    def load_expressions(self):
        loaded = {}
        for name in EXPRESSION_FALLBACKS:
            for ext in (".gif", ".png"):
                path = resource_path("expressions", name + ext)
                if os.path.isfile(path):
                    try:
                        loaded[name] = load_frames(path)
                    except Exception:
                        pass  # a broken image just falls back to another one
                    break
        return loaded

    def load_idle_alts(self):
        folder = resource_path("expressions")
        alts = []
        try:
            names = sorted(os.listdir(folder))
        except OSError:
            return alts
        for name in names:
            if name.lower().startswith("idle_alt") and name.lower().endswith((".png", ".gif")):
                try:
                    alts.append(load_frames(os.path.join(folder, name)))
                except Exception:
                    pass
        return alts

    def _cancel(self, attr):
        job = getattr(self, attr)
        if job is not None:
            self.root.after_cancel(job)
            setattr(self, attr, None)

    # --- alternate idle poses ---
    def _schedule_idle_alt(self):
        self._cancel("_idle_alt_job")
        if self.idle_alts and self.base_expression == "idle":
            wait = random.uniform(*IDLE_ALT_EVERY)
            self._idle_alt_job = self.root.after(int(wait * 1000), self._start_idle_alt)

    def _start_idle_alt(self):
        self._idle_alt_job = None
        if self.base_expression != "idle" or self.poking:
            self._schedule_idle_alt()
            return
        self.idle_alt_active = True
        self._show_frames(random.choice(self.idle_alts))
        hold = random.uniform(*IDLE_ALT_FOR)
        self._idle_alt_job = self.root.after(int(hold * 1000), self._end_idle_alt)

    def _end_idle_alt(self):
        self._idle_alt_job = None
        self.idle_alt_active = False
        if self.base_expression == "idle" and not self.poking:
            self.show_expression("idle")
        self._schedule_idle_alt()

    def resolve_expression(self, name):
        while name is not None and name not in self.expressions:
            name = EXPRESSION_FALLBACKS.get(name)
        if name is None:
            return [(self.logo_img, 0)]
        return self.expressions[name]

    def show_expression(self, name):
        self._show_frames(self.resolve_expression(name))

    def _show_frames(self, frames):
        self._cancel("_anim_job")
        self._frames = frames
        self._frame_index = 0
        self._next_frame()

    def _next_frame(self):
        image, delay = self._frames[self._frame_index]
        self.kei_label.config(image=image)
        if len(self._frames) > 1:
            self._frame_index = (self._frame_index + 1) % len(self._frames)
            self._anim_job = self.root.after(delay, self._next_frame)

    def set_expression(self, name):
        """Change Kei's face for what the app is doing. Safe from any thread."""
        self.ui(self._apply_expression, name)

    def _apply_expression(self, name):
        if name == self.base_expression and name != "idle":
            return  # already showing it (e.g. "downloading" for every song)
        self.base_expression = name

        # a new state ends any alternate idle pose and any result-face timer
        self._cancel("_idle_alt_job")
        self._cancel("_result_job")
        self.idle_alt_active = False

        if not self.poking:
            self.show_expression(name)

        if name == "idle":
            self._schedule_idle_alt()
        elif name in RESULT_FACES:
            self._result_job = self.root.after(
                RESULT_FACE_SECONDS * 1000, self._result_face_done)

    def _result_face_done(self):
        self._result_job = None
        if self.base_expression in RESULT_FACES and not self.downloading:
            self._apply_expression("idle")

    def poke(self, event=None):
        now = time.monotonic()
        if now - self.last_poke > POKE_STREAK_RESET:
            self.poke_streak = 0
        self.poke_streak += 1
        self.last_poke = now

        if self.poke_streak >= POKE_FLUSTERED_AT:
            face, lines = "poked_flustered", POKE_FLUSTERED_LINES
        elif self.poke_streak >= POKE_ANGRY_FLUSTERED_AT:
            face, lines = "poked_angry_flustered", POKE_ANGRY_FLUSTERED_LINES
        elif self.poke_streak >= POKE_ANGRY_AT:
            face, lines = "poked_angry", POKE_ANGRY_LINES
        else:
            face, lines = "poked", POKE_LINES

        choices = [l for l in lines if l != self.last_poke_line] or lines
        line = random.choice(choices)
        self.last_poke_line = line

        # a poke interrupts an alternate idle pose
        if self.idle_alt_active:
            self.idle_alt_active = False
            self._cancel("_idle_alt_job")

        self.poking = True
        self.show_expression(face)
        self.progress_label.config(text=keep_emoticons_together(line))

        if self._poke_job is not None:
            self.root.after_cancel(self._poke_job)
        self._poke_job = self.root.after(int(POKE_SECONDS * 1000), self._end_poke)

    def _end_poke(self):
        self._poke_job = None
        self.poking = False
        self.show_expression(self.base_expression)
        self.progress_label.config(text=keep_emoticons_together(self._real_status))
        if self.base_expression == "idle" and self._idle_alt_job is None:
            self._schedule_idle_alt()

    def set_progress(self, value):
        self.ui(self.progress.config, value=value)

    def show_error(self, title, msg):
        self.ui(messagebox.showerror, title, msg)

    # -------------------------------------------------------------------------
    def browse_folder(self):
        folder = filedialog.askdirectory()
        if not folder:
            return  # dialog cancelled, keep the current folder
        if os.path.isdir(folder):
            self.folder_var.set(folder)
            self.save_current_settings()
        else:
            messagebox.showerror("Error... SENSEI!!", "SENSEI!! Your output location is invalid... I-I was looking so hard and it stressed me out!! Please change your output directory... (；＿；)")

    # -------------------------------------------------------------------------
    # Settings
    # -------------------------------------------------------------------------
    def save_current_settings(self):
        self.settings["output_dir"] = self.folder_var.get().strip()
        self.settings["cookie_source"] = self.cookie_source_var.get()
        self.settings["cookie_file"] = self.cookie_file_var.get().strip()
        self.settings["format"] = self.format_var.get()
        self.settings["quality"] = self.quality_var.get()
        self.settings["skip_downloaded"] = bool(self.skip_downloaded_var.get())
        save_settings(self.settings)

    def clear_history(self):
        files = list(SETTINGS_FILE.parent.glob("history_*.txt"))
        if not files:
            messagebox.showinfo("Download history... Sensei!!", "There's nothing to forget yet, Sensei! I haven't downloaded anything for you... n-not that I was waiting to! (¬_¬)")
            return
        if not messagebox.askyesno(
            "Forget everything... Sensei?!",
            "Y-You want me to forget every song I downloaded for you?! (；＿；)\n\n"
            "Don't worry, your music files WON'T be deleted... I'm not THAT mean. "
            "I'll just download songs again even if you already have them. "
            "Are you sure, Sensei? (⁄ ⁄•⁄-⁄•⁄ ⁄)"
        ):
            return
        for f in files:
            try:
                f.unlink()
            except OSError:
                pass
        self.log("🧹 F-Fine! I forgot every song I ever downloaded for you... I hope you're happy, Sensei! (・_・;)")

    def choose_cookie_source(self, source):
        if source == COOKIE_FILE_OPTION:
            path = filedialog.askopenfilename(
                title="Select cookies.txt",
                filetypes=[("Cookie files", "*.txt"), ("All files", "*.*")]
            )
            if not path:
                # cancelled: go back to whatever was selected before
                self.cookie_source_var.set(self._last_cookie_source)
                return
            self.cookie_file_var.set(path)
            self.log(f"🍪 I-I'll use your cookies from {os.path.basename(path)}... It's not like I wanted your login or anything! (⁄ ⁄•⁄ω⁄•⁄ ⁄)")
        elif source == "None":
            self.log("🍪 No cookies? Fine, I'll do it without your login... Hmph! (¬_¬)")
        else:
            self.log(f"🍪 I'll borrow your YouTube login from {source}... Close {source} before downloading, baka! (≧Д≦)")

        self._last_cookie_source = source
        self.save_current_settings()

    def show_help(self):
        # Re-use the window if it's already open
        if getattr(self, "help_win", None) is not None:
            try:
                self.help_win.lift()
                self.help_win.focus_force()
                return
            except tk.TclError:
                pass

        win = tk.Toplevel(self.root)
        win.title("How to use... Read it properly this time, Sensei! (¬_¬)")
        win.geometry("620x560")
        win.transient(self.root)
        self.help_win = win

        text = ScrolledText(win, wrap=tk.WORD, font=("Consolas", 10), padx=10, pady=10)
        text.insert("1.0", HELP_TEXT)
        text.config(state=tk.DISABLED)  # read-only
        text.pack(fill=tk.BOTH, expand=True)

        tk.Button(win, text="Close", width=12, command=win.destroy).pack(pady=8)

        def forget(_event=None):
            if self.help_win is win:
                self.help_win = None
        win.bind("<Destroy>", forget, add="+")

    def open_settings_folder(self):
        SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.startfile(SETTINGS_FILE.parent)  # Windows only
        except (AttributeError, OSError):
            messagebox.showinfo("Settings folder... Sensei!!", f"I couldn't open it myself, so look here yourself, Sensei! (¬_¬)\n\n{SETTINGS_FILE.parent}")

    def on_close(self):
        self.save_current_settings()
        self.root.destroy()

    def update_name_state(self):
        state = tk.DISABLED if self.use_title_var.get() else tk.NORMAL
        self.custom_name_entry.config(state=state)

    # Quality GUI
    # label, choices, default   (no choices = quality box greyed out)
    QUALITY_OPTIONS = {
        "mp3": ("MP3 Bitrate (kbps)", ["128", "192", "256", "320"], "320"),
        "flac": ("FLAC Compression Level", ["0", "5", "8", "12"], "12"),
        "wav": ("WAV (uncompressed, no cover art)", [], ""),
        "original": ("Original (no re-encoding)", [], ""),
    }

    def update_quality_options(self, event=None, keep=None):
        """Refresh the quality box for the chosen format.

        keep: a previously saved quality to restore, if valid for this format.
        """
        label, values, default = self.QUALITY_OPTIONS.get(
            self.format_var.get(), self.QUALITY_OPTIONS["flac"]
        )
        self.quality_label.config(text=label)
        self.quality_box["values"] = values
        self.quality_var.set(keep if keep in values else default)
        self.quality_box.config(state="readonly" if values else tk.DISABLED)

    # Progress bar (called by yt-dlp on the download thread)
    @staticmethod
    def playlist_position(info):
        """'[3/36] ' for playlist items, '' for single videos."""
        idx = info.get("playlist_autonumber") or info.get("playlist_index")
        total = info.get("n_entries") or info.get("playlist_count")
        if idx and total:
            return f"[{idx}/{total}] "
        return ""

    def check_cancelled(self):
        if self.cancel_event.is_set():
            raise CancelledByUser()

    def progress_hook(self, d):
        self.check_cancelled()

        if d["status"] == "downloading":
            info = d.get("info_dict", {})
            title = info.get("title", "video")

            if self.current_video != title:
                self.current_video = title
                pos = self.playlist_position(info)
                # status line uses "Song 3 of 36... ", the log uses "[3/36] "
                idx = info.get("playlist_autonumber") or info.get("playlist_index")
                n_total = info.get("n_entries") or info.get("playlist_count")
                self._current_pos = f"Song {idx} of {n_total}... " if pos else ""
                self.set_expression("downloading")
                self.ui(self.start_preview, info.get("thumbnail"))
                self.log(f"\n⏳⬇ {pos}Fetching: {title}... D-Don't rush me! (≧Д≦)")
                self.set_status(f"{self._current_pos}Fetching... Thank me later Sensei... Hey! Don't poke me! (≧Д≦)💢")
                self.set_progress(0)

            total = d.get("total_bytes") or d.get("total_bytes_estimate")
            downloaded = d.get("downloaded_bytes", 0)

            if total:
                self.set_progress(min(downloaded / total * 100, 100))

        elif d["status"] == "finished":
            self.log(f"✔⬇ Got it! {self.current_video}... You're welcome, Sensei! (￣ー￣)")
            self.log("⏳ Downloading... H-Hey!! Don't tickle me while I'm doing this! (≧Д≦)💢")
            self.set_status(f"{self._current_pos}I-I'm downloading it now Sensei... (⁄ ⁄•⁄ω⁄•⁄ ⁄)")
            self.set_expression("converting")

    # Called by yt-dlp as each conversion step starts/finishes
    def postprocessor_hook(self, d):
        if d.get("status") == "started":
            self.check_cancelled()
            return
        if d.get("status") != "finished":
            return
        pp = d.get("postprocessor")
        info = d.get("info_dict", {})
        path = info.get("filepath") or info.get("filename")

        # yt-dlp can report the same step twice: only react once
        key = (pp, info.get("id"), path)
        if key in self._pp_seen:
            return
        self._pp_seen.add(key)

        title = info.get("title") or info.get("track") or "?"
        if pp == "ExtractAudio" and self._current_fmt != "wav":
            self.log("✔🎵 D-Downloaded! Not that it was hard or anything... (￣^￣)")
        elif pp == "Metadata" and self._current_fmt == "wav":
            # WAV has no cover art step, so this is its last step
            self.log("💾 Saved, Sensei... Don't lose it! (¬_¬)")
            self.log(f"[Downloaded: {title}]")
        elif pp == "EmbedThumbnail":
            self.log("💾 Done, with cover art and everything! Praise me, Sensei... (⁄ ⁄>⁄ ▽ ⁄<⁄ ⁄)")
            self.log(f"[Downloaded: {title}]")
            # cover art is inside the song now: the image files can go
            # (deleted at the end, so yt-dlp's own cleanup isn't disturbed)
            if path and os.path.isfile(path):
                for t in info.get("thumbnails") or []:
                    if t.get("filepath"):
                        self.thumbs_to_clean.append(t["filepath"])

    def clean_up_thumbnails(self):
        removed = 0
        for thumb in self.thumbs_to_clean:
            stem = os.path.splitext(thumb)[0]
            # the .webp yt-dlp downloads, plus any .png/.jpg it converted it to
            for candidate in {thumb, stem + ".webp", stem + ".png", stem + ".jpg"}:
                try:
                    if os.path.isfile(candidate):
                        os.remove(candidate)
                        removed += 1
                except OSError:
                    pass
        self.thumbs_to_clean = []
        if removed:
            self.log(f"🧹 I cleaned up {removed} leftover thumbnail file(s)... Honestly, you're so messy, Sensei! (¬_¬)")

    def cancel_download(self):
        if self.downloading and not self.cancel_event.is_set():
            self.cancel_event.set()
            self.cancel_btn.config(state=tk.DISABLED)
            self.log("\n🛑 W-Wait! Let me finish this step first, then I'll stop... Sheesh! (≧Д≦)💢")
            self.set_status(f"{self._current_pos}S-Stopping... You could've said so earlier, Sensei! (；＿；)")

    # -------------------------------------------------------------------------
    # Download
    # -------------------------------------------------------------------------
    def start_download(self):
        """Runs on the main thread: validate inputs, then start the worker."""
        if self.downloading:
            return

        url = self.url_var.get().strip()
        if not url:
            messagebox.showerror(
                "Error... SENSEI!!",
                "Your URL is empty! You baka Sensei... You need to put a URL into the top bar... (¬_¬)"
            )
            return

        folder_text = self.folder_var.get().strip()
        if not folder_text:
            messagebox.showerror(
                "Error... SENSEI!!",
                "Sensei... you didn't give me an output location! Where am I supposed to put your songs? (¬_¬)"
            )
            return

        output_dir = Path(folder_text)
        try:
            output_dir.mkdir(parents=True, exist_ok=True)
        except Exception as e:
            messagebox.showerror(
                "Error... SENSEI!!",
                f"SENSEI (；＿；)... Your output location is invalid... I-I was looking so hard and you stressed me out!!\n\n"
                f"{output_dir}\n{e}\n\n"
                "Please change your output directory... (；＿；)"
            )
            return

        if not os.path.isfile(os.path.join(self.ffmpeg_path, FFMPEG_EXE)):
            messagebox.showerror(
                "FFmpeg Missing... Sensei!!!",
                f"Sensei, I can't find FFmpeg! H-How do you think I'm supposed to convert this for you without it?! (¬_¬)💢\n\n"
                f"I looked here:\n{self.ffmpeg_path}\n\n"
                f"Put {FFMPEG_EXE} in that folder, baka! (≧Д≦)"
            )
            return

        use_title = self.use_title_var.get()
        custom_name = clean_filename(self.custom_name_var.get())
        if not use_title and not custom_name:
            messagebox.showerror(
                "Error... SENSEI!!",
                "You unticked 'Use video title' but didn't give me a filename... Make up your mind, Sensei! (¬_¬)"
            )
            return

        cookie_source = self.cookie_source_var.get()
        cookie_file = self.cookie_file_var.get().strip()
        if cookie_source == COOKIE_FILE_OPTION and not os.path.isfile(cookie_file):
            messagebox.showerror(
                "Error... SENSEI!!",
                "You picked a cookies.txt file but I can't find it anymore... Pick it again in Settings → YouTube cookies, Sensei! (¬_¬)"
            )
            return

        settings = {
            "url": url,
            "cookie_source": cookie_source,
            "cookie_file": cookie_file,
            "skip_downloaded": bool(self.skip_downloaded_var.get()),
            "output_dir": output_dir,
            "fmt": self.format_var.get(),
            "quality": self.quality_var.get(),
            "use_title": use_title,
            "custom_name": custom_name,
            "is_playlist": self.playlist_var.get(),
        }

        # Inputs are valid: remember this output folder for next time
        self.save_current_settings()

        self.downloading = True
        self.current_video = None
        self.cancel_event.clear()
        self.thumbs_to_clean = []
        self._pp_seen = set()
        self._current_fmt = settings["fmt"]
        self._current_pos = ""
        self.download_btn.config(state=tk.DISABLED)
        self.cancel_btn.config(state=tk.NORMAL)
        self._apply_expression("downloading")
        self.clear_preview()
        self.progress["value"] = 0
        threading.Thread(target=self.download, args=(settings,), daemon=True).start()

    def download(self, s):
        """Runs on the worker thread. Only touches the UI via self.ui()."""
        try:
            self._run_download(s)
        except DownloadCancelled:
            if self.cancel_event.is_set():
                self.log("🛑 Cancelled. I kept the songs that already finished... Hmph, make up your mind next time, Sensei! (¬_¬)")
                self.set_status("Cancelled... I-It's not like I wanted to keep going anyway! (¬_¬)")
                self.set_expression("cancelled")
                self.set_progress(0)
            else:
                raise
        except Exception as e:
            self.log(f"❌ Uwaaaa!! Sensei... Help! {e} (；＿；)")
            self.set_status("Uwaaaa... something went wrong Sensei... (；＿；)")
            self.set_expression("error")
            self.show_error("Download Error... SENSEI!!", f"Uwaaaa!! Something went wrong!\n\n{e}\n\nI-It's NOT my fault, okay?! (；＿；)")
        finally:
            self.clean_up_thumbnails()
            self.ui(self._download_done)

    def _download_done(self):
        self.log("\n✔ Th-That's all done... I-I guess I could help with more songs... if you really need me, Sensei... (⁄ ⁄•⁄ω⁄•⁄ ⁄)")
        self.downloading = False
        self.download_btn.config(state=tk.NORMAL)
        self.cancel_btn.config(state=tk.DISABLED)

    # -------------------------------------------------------------------------
    # Spotify
    # -------------------------------------------------------------------------
    def get_spotdl(self):
        """Create spotDL once (its Spotify client can only be set up once)."""
        global _SPOTDL
        with _SPOTDL_LOCK:
            if _SPOTDL is None:
                from spotdl import Spotdl
                from spotdl.utils.config import DOWNLOADER_OPTIONS, SPOTIFY_OPTIONS

                settings = dict(DOWNLOADER_OPTIONS)
                settings.update({
                    "ffmpeg": os.path.join(self.ffmpeg_path, FFMPEG_EXE),
                    "simple_tui": True,
                    "log_level": "ERROR",
                    "lyrics_providers": [],
                    "threads": 4,
                })
                _SPOTDL = Spotdl(
                    client_id=SPOTIFY_OPTIONS["client_id"],
                    client_secret=SPOTIFY_OPTIONS["client_secret"],
                    headless=True,
                    downloader_settings=settings,
                )
            return _SPOTDL

    def match_spotify(self, url, logger):
        """Read a Spotify link and find each song on YouTube Music.

        Returns (list of (song, youtube_url, position, total), list name or None).
        """
        self.log("🎧 A Spotify link? Fine... I'll find every song on YouTube for you. Don't expect me to be fast! (￣^￣)")
        self.set_status("Reading your Spotify link... W-Wait a second! (≧Д≦)")

        try:
            sd = self.get_spotdl()
        except ImportError:
            msg = "spotDL isn't inside me, so I can't read Spotify links... Rebuild me with the new build file, Sensei! (≧Д≦)💢"
            self.log("❌ " + msg)
            logger.errors.append(msg)
            return [], None

        try:
            songs = sd.search([url])
        except Exception as e:
            msg = f"Uwaa... Spotify wouldn't tell me the songs! {e} (；＿；)"
            self.log("❌ " + msg)
            logger.errors.append(msg)
            return [], None

        if not songs:
            msg = "That Spotify link is empty... or Spotify is hiding it from me! (・_・;)"
            self.log("❌ " + msg)
            logger.errors.append(msg)
            return [], None

        total = len(songs)
        list_name = getattr(songs[0], "list_name", None)
        if total > 1 and not list_name:
            list_name = "Spotify"
        where = f" in {list_name}" if list_name else ""
        self.log(f"🎧 I found {total} song(s){where}... Now I'll hunt them down on YouTube Music! (・_・;)")

        found = [None] * total
        done = 0
        executor = concurrent.futures.ThreadPoolExecutor(max_workers=4)
        try:
            futures = {executor.submit(sd.downloader.search, song): i for i, song in enumerate(songs)}
            for future in concurrent.futures.as_completed(futures):
                if self.cancel_event.is_set():
                    executor.shutdown(wait=False, cancel_futures=True)
                    raise CancelledByUser()
                i = futures[future]
                song = songs[i]
                label = f"{getattr(song, 'artist', '')} - {song.name}".strip(" -")
                try:
                    found[i] = future.result()
                except Exception:
                    msg = f"I couldn't find {label} on YouTube... I looked everywhere, okay?! (；＿；)"
                    self.log("❌ " + msg)
                    logger.errors.append(msg)
                done += 1
                self.set_status(f"Searching YouTube Music... {done}/{total} D-Don't rush me! (≧Д≦)")
                self.set_progress(done / total * 100)
        finally:
            executor.shutdown(wait=False, cancel_futures=True)

        pairs = []
        for i, (song, yt_url) in enumerate(zip(songs, found), start=1):
            if yt_url:
                position = getattr(song, "list_position", None) or i
                list_total = getattr(song, "list_length", None) or total
                pairs.append((song, yt_url, position, list_total))
        return pairs, list_name

    # -------------------------------------------------------------------------
    # Cover preview
    # -------------------------------------------------------------------------
    def clear_preview(self):
        self._preview_token += 1
        self._preview_img = None
        self.preview_label.config(image=self._preview_blank, text="♪")

    def start_preview(self, url):
        """Fetch a song's thumbnail in the background and show it."""
        self._preview_token += 1
        token = self._preview_token
        if not url or not HAVE_PIL:
            return
        threading.Thread(target=self._fetch_preview, args=(url, token), daemon=True).start()

    def _fetch_preview(self, url, token):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=8) as resp:
                data = resp.read(8_000_000)
        except Exception:
            return  # no preview is fine
        self.ui(self._show_preview, data, token)

    def _show_preview(self, data, token):
        if token != self._preview_token:
            return  # a newer song has started since
        try:
            im = Image.open(io.BytesIO(data)).convert("RGBA")
            side = min(im.size)
            left = (im.width - side) // 2
            top = (im.height - side) // 2
            im = im.crop((left, top, left + side, top + side))
            im = im.resize((PREVIEW_SIZE, PREVIEW_SIZE), Image.LANCZOS)
            self._preview_img = ImageTk.PhotoImage(im)
            self.preview_label.config(image=self._preview_img, text="")
        except Exception:
            pass

    def _run_download(self, s):
        output_dir = s["output_dir"]
        fmt = s["fmt"]
        quality = s["quality"]
        is_playlist = s["is_playlist"]

        logger = KeiLogger(self)

        # A playlist link gets its own folder even if the Playlist box is unticked
        if not is_playlist and is_playlist_url(s["url"]):
            is_playlist = True
            self.log("📁 That's a playlist link... I'll put the songs in their own folder for you. You forgot to tick Playlist, didn't you? (¬_¬)")

        # Spotify: read the track list and find each song on YouTube first
        spotify = is_spotify_url(s["url"])
        spotify_pairs, spotify_list = [], None
        if spotify:
            spotify_pairs, spotify_list = self.match_spotify(s["url"], logger)
            is_playlist = bool(spotify_list)  # albums/playlists get a folder

        # Output filename template
        if not s["use_title"]:
            name = s["custom_name"]
        elif spotify:
            name = "%(artist)s - %(track)s"   # Spotify: "Artist - Song"
        else:
            name = "%(title)s"

        if is_playlist:
            outtmpl = str(output_dir / "%(playlist_title)s" / f"%(playlist_index)s - {name}.%(ext)s")
        else:
            outtmpl = str(output_dir / f"{name}.%(ext)s")

        self.log("\n⬇ Why do you want to listen to this anyway... N-Not like I care... (⁄ ⁄•⁄-⁄•⁄ ⁄)")

        ydl_opts = {
            "format": "bestaudio[ext=webm]/bestaudio",
            "outtmpl": {
                "default": outtmpl,
                # empty template = don't save the playlist's own cover image
                "pl_thumbnail": "",
            },
            "ffmpeg_location": self.ffmpeg_path,
            # Spotify songs are fetched one YouTube video at a time
            "noplaylist": spotify or not is_playlist,
            "restrictfilenames": False,
            "windowsfilenames": True,
            "no_warnings": False,
            # keep going past broken playlist entries; errors are still
            # collected by the logger and reported at the end
            "ignoreerrors": True,
            # thumbnails are only needed for embedding as cover art (not WAV)
            "writethumbnail": fmt != "wav",
            "progress_hooks": [self.progress_hook],
            "postprocessor_hooks": [self.postprocessor_hook],
            "logger": logger,
            "quiet": True,
        }

        # Download history: one list of video IDs per format, kept in the
        # settings folder (nothing is written to the music folder or filenames)
        if s["skip_downloaded"]:
            history = SETTINGS_FILE.parent / f"history_{fmt}.txt"
            try:
                history.parent.mkdir(parents=True, exist_ok=True)
                ydl_opts["download_archive"] = str(history)
            except OSError:
                self.log("⚠ I couldn't open my download history... so I won't skip anything this time. D-Don't blame me! (・_・;)")

        # JavaScript runtime for YouTube's challenges
        deno = get_deno_path()
        if deno:
            ydl_opts["js_runtimes"] = {"deno": {"path": deno}}
        else:
            self.log("⚠ Sensei, I can't find Deno next to the app... YouTube might slam the door on me with a 403! (；＿；)")

        # YouTube login cookies
        if s["cookie_source"] == COOKIE_FILE_OPTION:
            ydl_opts["cookiefile"] = s["cookie_file"]
        elif s["cookie_source"] != "None":
            ydl_opts["cookiesfrombrowser"] = (s["cookie_source"].lower(),)

        # Be gentle with YouTube on playlists to avoid rate limits / bot checks
        if is_playlist:
            ydl_opts["sleep_interval"] = 5
            ydl_opts["max_sleep_interval"] = 10

        if fmt == "mp3":
            ydl_opts["postprocessors"] = [
                {
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": "mp3",
                    "preferredquality": quality,
                },
                {"key": "FFmpegMetadata"},
                {"key": "EmbedThumbnail"},
            ]

        elif fmt == "original":
            # "best" keeps YouTube's audio codec and only changes the container
            # (Opus -> .opus, AAC -> .m4a): no re-encoding, no quality loss
            ydl_opts["format"] = "bestaudio"
            ydl_opts["postprocessors"] = [
                {
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": "best",
                },
                {"key": "FFmpegMetadata"},
                {"key": "EmbedThumbnail"},
            ]

        elif fmt == "wav":
            # WAV can't store cover art, so no EmbedThumbnail step
            ydl_opts["postprocessors"] = [
                {
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": "wav",
                },
                {"key": "FFmpegMetadata"},
            ]

        elif fmt == "flac":
            ydl_opts["postprocessors"] = [
                {
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": "flac",
                },
                {"key": "FFmpegMetadata"},
                {"key": "EmbedThumbnail"},
            ]
            # Only the audio conversion step gets the compression level,
            # passed as an output option of that ffmpeg call
            ydl_opts["postprocessor_args"] = {
                "extractaudio+ffmpeg_o": ["-compression_level", quality],
            }

        # Square cover art: before downloading the audio, convert the
        # thumbnail to JPG and crop it to a centred square (YouTube's are 16:9)
        if ydl_opts["writethumbnail"]:
            ydl_opts["postprocessors"].insert(0, {
                "key": "FFmpegThumbnailsConvertor",
                "format": "jpg",
                "when": "before_dl",
            })
            ydl_opts.setdefault("postprocessor_args", {})["thumbnailsconvertor+ffmpeg_o"] = [
                "-c:v", "mjpeg", "-qmin", "1", "-qscale:v", "1",
                "-vf", "crop='min(iw,ih)':'min(iw,ih)'",
            ]

        with YoutubeDL(ydl_opts) as ydl:
            if spotify:
                # swap in Spotify's name/artist/album/cover before saving
                spotify_pp = SpotifyMetadataPP()
                ydl.add_post_processor(spotify_pp, when="pre_process")
                retcode = 0 if spotify_pairs else 1
                for song, yt_url, position, total in spotify_pairs:
                    self.check_cancelled()
                    spotify_pp.song = song
                    spotify_pp.position = position
                    spotify_pp.total = total
                    spotify_pp.list_name = spotify_list
                    retcode = ydl.download([yt_url]) or retcode
            else:
                retcode = ydl.download([s["url"]])

        if any("not a bot" in e or "Sign in to confirm" in e for e in logger.errors):
            self.log("\n💡 " + BOT_CHECK_HINT.replace("\n\n", "\n💡 "))
            self.set_status("YouTube thinks I'm a bot... H-How rude!! (≧Д≦)💢")
            self.set_expression("botcheck")
            self.show_error("YouTube bot check... Sensei!!", BOT_CHECK_HINT)
        elif any("403" in e for e in logger.errors):
            hint = (
                "YouTube slammed the door in my face (HTTP 403)! H-How rude!! (≧Д≦)💢\n\n"
                "Rebuild me with the newest yt-dlp (GitHub → Actions → Run workflow), "
                "pick a browser in Settings → YouTube cookies, or turn off your VPN... "
                "Hurry up and fix it, Sensei! (¬_¬)"
            )
            self.log("\n💡 " + hint.replace("\n\n", "\n💡 "))
            self.set_status("YouTube slammed the door on me... (；＿；)")
            self.set_expression("botcheck")
            self.show_error("YouTube said no (403)... Sensei!!", hint)
        elif retcode or logger.errors:
            count = len(logger.errors)
            self.log(f"\n⚠ Done, but {count or 'some'} item(s) failed Sensei... check the log above (；＿；)")
            self.set_status("S-Some of them didn't work... it's not my fault, okay?! (；＿；)")
            self.set_expression("error")
            self.show_error(
                "Some downloads failed... Sensei!!",
                f"{count or 'Some'} song(s) didn't work...\n\n"
                + "\n".join(logger.errors[:5])
                + "\n\nThe rest of the details are in the log... I-It's not my fault, okay?! (；＿；)"
            )
        else:
            if logger.skipped:
                self.log(f"\n⏭ I skipped {logger.skipped} song(s) you already have... "
                         "Did you forget, Sensei?! (Settings → Skip songs I've already downloaded) (¬_¬)")
            self.log("\n🎉 Your conversion is complete Sensei... W-Will you reward me now...♡(⁄ ⁄•⁄ω⁄•⁄ ⁄)♡")
            self.set_status("Download completed... Don't tell Aris about this... O-Okay... (⁄ ⁄>⁄ ▽ ⁄<⁄ ⁄)")
            self.set_expression("done")
            self.set_progress(100)


if __name__ == "__main__":
    root = tk.Tk()
    app = DownloaderApp(root)
    root.mainloop()
