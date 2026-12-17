import os
import re
import sys
import queue
import threading
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from tkinter.scrolledtext import ScrolledText
from yt_dlp import YoutubeDL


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

PREFERRED_OUTPUT = Path(r"E:\VeritasGaming\FLAC Converts")


def default_output_dir():
    # Use the usual folder if its drive exists, otherwise fall back to Music.
    anchor = PREFERRED_OUTPUT.anchor
    if anchor and os.path.exists(anchor):
        return PREFERRED_OUTPUT
    return Path.home() / "Music"


# Where to get YouTube login cookies from. Browser names are what yt-dlp's
# cookiesfrombrowser option expects (lower-cased).
COOKIE_FILE_OPTION = "cookies.txt file"
COOKIE_SOURCES = ["None", "Firefox", "Edge", "Chrome", "Brave", COOKIE_FILE_OPTION]

BOT_CHECK_HINT = (
    "YouTube wants proof you're not a bot.\n\n"
    "Fix: pick a browser you're logged into YouTube with under "
    "'YouTube login cookies' (Firefox works best; close the browser first), "
    "or choose 'cookies.txt file' and select an exported cookies file.\n\n"
    "If you're on a VPN, turning it off often helps too."
)


def clean_filename(name):
    """Make a user-typed filename safe for Windows and for yt-dlp templates."""
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip().rstrip(".")
    # % starts a yt-dlp template field, so a literal % must be doubled
    return name.replace("%", "%%")


# -----------------------------------------------------------------------------
class KeiLogger:
    """Receives yt-dlp's messages so errors show up in the log box."""

    def __init__(self, app):
        self.app = app
        self.errors = []

    def debug(self, msg):
        pass

    def info(self, msg):
        pass

    def warning(self, msg):
        # Shown so silent problems (e.g. a skipped conversion) are visible
        self.app.log(f"⚠ {msg}")

    def error(self, msg):
        self.errors.append(msg)
        self.app.log(f"❌ {msg}")


# -----------------------------------------------------------------------------
class DownloaderApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Kei Audio Downloader")
        self.root.geometry("740x700")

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

        # Variables
        self.url_var = tk.StringVar()
        self.folder_var = tk.StringVar(value=str(default_output_dir()))

        self.format_var = tk.StringVar(value="flac")
        self.quality_var = tk.StringVar(value="12")

        self.playlist_var = tk.BooleanVar(value=False)
        self.use_title_var = tk.BooleanVar(value=True)
        self.custom_name_var = tk.StringVar(value="")

        self.cookie_source_var = tk.StringVar(value="None")
        self.cookie_file_var = tk.StringVar(value="")

        # URL
        tk.Label(root, text="URL").pack()
        tk.Entry(root, textvariable=self.url_var, width=80).pack()

        # Output Folder
        folder_frame = tk.Frame(root)
        folder_frame.pack(pady=5)

        tk.Label(folder_frame, text="Output Location").pack()
        tk.Entry(folder_frame, textvariable=self.folder_var, width=55).pack(side=tk.LEFT)
        tk.Button(folder_frame, text="Browse", command=self.browse_folder).pack(side=tk.LEFT)

        # Options
        tk.Checkbutton(
            root,
            text="Use video title as filename",
            variable=self.use_title_var,
            command=self.update_name_state
        ).pack()

        # Custom Name (only active when "use video title" is off)
        tk.Label(root, text="Custom filename (untick the box above to use)").pack()
        self.custom_name_entry = tk.Entry(root, textvariable=self.custom_name_var, width=60)
        self.custom_name_entry.pack()

        tk.Checkbutton(root, text="Playlist", variable=self.playlist_var).pack()

        # Cookies (for YouTube's "Sign in to confirm you're not a bot")
        cookie_frame = tk.Frame(root)
        cookie_frame.pack(pady=5)

        tk.Label(cookie_frame, text="YouTube login cookies").pack(side=tk.LEFT, padx=(0, 5))
        self.cookie_box = ttk.Combobox(
            cookie_frame,
            textvariable=self.cookie_source_var,
            values=COOKIE_SOURCES,
            state="readonly",
            width=16
        )
        self.cookie_box.pack(side=tk.LEFT)
        self.cookie_box.bind("<<ComboboxSelected>>", self.update_cookie_state)

        self.cookie_file_entry = tk.Entry(cookie_frame, textvariable=self.cookie_file_var, width=30)
        self.cookie_file_entry.pack(side=tk.LEFT, padx=(5, 0))
        self.cookie_file_btn = tk.Button(cookie_frame, text="Browse", command=self.browse_cookie_file)
        self.cookie_file_btn.pack(side=tk.LEFT)

        # Middle row formatting
        controls_frame = tk.Frame(root)
        controls_frame.pack(pady=10)

        # Kei-chan
        self.logo_img = tk.PhotoImage(file=resource_path("kei.png"))
        tk.Label(controls_frame, image=self.logo_img).pack(side=tk.LEFT, padx=0)

        # File format and quality
        mid_frame = tk.Frame(controls_frame)
        mid_frame.pack(side=tk.LEFT, padx=20)

        tk.Label(mid_frame, text="Format").pack()
        self.format_box = ttk.Combobox(
            mid_frame,
            textvariable=self.format_var,
            values=["flac", "mp3"],
            state="readonly",
            width=10
        )
        self.format_box.pack()
        self.format_box.bind("<<ComboboxSelected>>", self.update_quality_options)

        self.quality_label = tk.Label(mid_frame, text="Compression / Bitrate")
        self.quality_label.pack()

        self.quality_box = ttk.Combobox(
            mid_frame,
            textvariable=self.quality_var,
            state="readonly",
            width=10
        )
        self.quality_box.pack()

        # Download
        btn_frame = tk.Frame(controls_frame)
        btn_frame.pack(side=tk.LEFT, padx=20)

        self.download_btn = tk.Button(
            btn_frame,
            text="Download (≧Д≦)",
            command=self.start_download,
            width=16,
            height=4,
            bg="#E73B7F",
            fg="white",
            disabledforeground="#FFC0DE",
            font=("Consolas", 12, "bold")
        )
        self.download_btn.pack()

        # Progress
        self.progress_label = tk.Label(
            root,
            text="Come on Sensei... N-Not like I'm waiting to convert files for you...",
            fg="#FF7CB0",
            font=("Consolas", 11, "italic")
        )
        self.progress_label.pack(pady=5)

        self.progress = ttk.Progressbar(root, length=600, mode="determinate", style="Custom.Horizontal.TProgressbar")
        self.progress.pack(pady=5)

        # Console Log
        self.log_box = ScrolledText(root, height=12)
        self.log_box.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

        # Startup
        self.update_quality_options()
        self.update_name_state()
        self.update_cookie_state()
        self.process_ui_queue()

        self.log("✔ Kei is standing by (＾▽＾)")
        self.log("✔ Let's convert some songs... N-not that I wanted to help you in the first place... (≧Д≦)")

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
        self.log_box.insert(tk.END, msg + "\n")
        self.log_box.see(tk.END)

    def log(self, msg):
        self.ui(self._append_log, msg)

    def set_status(self, text):
        self.ui(self.progress_label.config, text=text)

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
        else:
            messagebox.showerror("Error... SENSEI!!", "SENSEI!! Your output location is invalid... I-I was looking so hard and it stressed me out!! Please change your output directory... (；＿；)")

    def update_cookie_state(self, event=None):
        state = tk.NORMAL if self.cookie_source_var.get() == COOKIE_FILE_OPTION else tk.DISABLED
        self.cookie_file_entry.config(state=state)
        self.cookie_file_btn.config(state=state)

    def browse_cookie_file(self):
        path = filedialog.askopenfilename(
            title="Select cookies.txt",
            filetypes=[("Cookie files", "*.txt"), ("All files", "*.*")]
        )
        if path:
            self.cookie_file_var.set(path)

    def update_name_state(self):
        state = tk.DISABLED if self.use_title_var.get() else tk.NORMAL
        self.custom_name_entry.config(state=state)

    # Quality GUI
    def update_quality_options(self, event=None):
        fmt = self.format_var.get()

        if fmt == "mp3":
            self.quality_label.config(text="MP3 Bitrate (kbps)")
            self.quality_box["values"] = ["128", "192", "256", "320"]
            self.quality_var.set("320")

        elif fmt == "flac":
            self.quality_label.config(text="FLAC Compression Level")
            self.quality_box["values"] = ["0", "5", "8", "12"]
            self.quality_var.set("12")

    # Progress bar (called by yt-dlp on the download thread)
    def progress_hook(self, d):
        if d["status"] == "downloading":
            title = d.get("info_dict", {}).get("title", "video")

            if self.current_video != title:
                self.current_video = title
                self.log(f"\n⏳⬇ Downloading: {title}")
                self.set_status("Downloading... Thank me later Sensei... Hey! Don't poke me! (≧Д≦)💢")
                self.set_progress(0)

            total = d.get("total_bytes") or d.get("total_bytes_estimate")
            downloaded = d.get("downloaded_bytes", 0)

            if total:
                self.set_progress(min(downloaded / total * 100, 100))

        elif d["status"] == "finished":
            self.log(f"✔⬇ Finished downloading: {self.current_video}")
            self.log("⏳ Converting... H-Hey!! Don't tickle me while I'm doing this! (≧Д≦)💢")
            self.set_status("I-I'm converting it now Sensei... (⁄ ⁄•⁄ω⁄•⁄ ⁄)")

    # Called by yt-dlp as each conversion step starts/finishes
    def postprocessor_hook(self, d):
        if d.get("status") != "finished":
            return
        pp = d.get("postprocessor")
        path = d.get("info_dict", {}).get("filepath") or d.get("info_dict", {}).get("filename")
        if pp == "ExtractAudio":
            self.log(f"✔🎵 Converted: {path}")
        elif pp == "EmbedThumbnail":
            self.log(f"💾 Saved with cover art: {path}")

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
                f"SENSEI (；＿；)... Your output location is invalid... I-I was looking so hard and you stressed me out!! Please change your output directory... \n{output_dir}\n\nError: {e}"
            )
            return

        if not os.path.isfile(os.path.join(self.ffmpeg_path, FFMPEG_EXE)):
            messagebox.showerror(
                "FFmpeg Missing... Sensei!!!",
                f"Sensei, I can't find FFmpeg. H-How do you think I'm supposed to convert this for you if I can't find this dependency (¬_¬)💢! \n\nPlease put {FFMPEG_EXE} here, I couldn't find it in:\n{self.ffmpeg_path}"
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
                "You picked 'cookies.txt file' but I can't find that file... Use Browse to pick it, Sensei! (¬_¬)"
            )
            return

        settings = {
            "url": url,
            "cookie_source": cookie_source,
            "cookie_file": cookie_file,
            "output_dir": output_dir,
            "fmt": self.format_var.get(),
            "quality": self.quality_var.get(),
            "use_title": use_title,
            "custom_name": custom_name,
            "is_playlist": self.playlist_var.get(),
        }

        self.downloading = True
        self.current_video = None
        self.download_btn.config(state=tk.DISABLED)
        self.progress["value"] = 0
        threading.Thread(target=self.download, args=(settings,), daemon=True).start()

    def download(self, s):
        """Runs on the worker thread. Only touches the UI via self.ui()."""
        try:
            self._run_download(s)
        except Exception as e:
            self.log(f"❌ Uwaaaa!! Sensei... Help! ERROR: {e}")
            self.set_status("Uwaaaa... something went wrong Sensei... (；＿；)")
            self.show_error("Download Error", str(e))
        finally:
            self.ui(self._download_done)

    def _download_done(self):
        self.downloading = False
        self.download_btn.config(state=tk.NORMAL)

    def _run_download(self, s):
        output_dir = s["output_dir"]
        fmt = s["fmt"]
        quality = s["quality"]
        is_playlist = s["is_playlist"]

        # Output filename template
        if s["use_title"]:
            name = "%(title)s"
        else:
            name = s["custom_name"]

        if is_playlist:
            outtmpl = str(output_dir / "%(playlist_title)s" / f"%(playlist_index)s - {name}.%(ext)s")
        else:
            outtmpl = str(output_dir / f"{name}.%(ext)s")

        self.log("\n⬇ Why do you want to listen to this anyway... N-Not like I care... (⁄ ⁄•⁄-⁄•⁄ ⁄)")

        logger = KeiLogger(self)

        ydl_opts = {
            "format": "bestaudio[ext=webm]/bestaudio",
            "outtmpl": outtmpl,
            "ffmpeg_location": self.ffmpeg_path,
            "noplaylist": not is_playlist,
            "restrictfilenames": False,
            "windowsfilenames": True,
            "no_warnings": False,
            # keep going past broken playlist entries; errors are still
            # collected by the logger and reported at the end
            "ignoreerrors": True,
            "writethumbnail": True,
            "progress_hooks": [self.progress_hook],
            "postprocessor_hooks": [self.postprocessor_hook],
            "logger": logger,
            "quiet": True,
        }

        # JavaScript runtime for YouTube's challenges
        deno = get_deno_path()
        if deno:
            ydl_opts["js_runtimes"] = {"deno": {"path": deno}}
        else:
            self.log("⚠ Deno not found next to the app, YouTube downloads may fail with HTTP 403")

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

        with YoutubeDL(ydl_opts) as ydl:
            retcode = ydl.download([s["url"]])

        if any("not a bot" in e or "Sign in to confirm" in e for e in logger.errors):
            self.log("\n💡 " + BOT_CHECK_HINT.replace("\n\n", "\n💡 "))
            self.set_status("YouTube thinks I'm a bot... H-How rude!! (≧Д≦)💢")
            self.show_error("YouTube bot check... Sensei!!", BOT_CHECK_HINT)
        elif any("403" in e for e in logger.errors):
            hint = (
                "YouTube refused the download (HTTP 403).\n\n"
                "Try: rebuild the app so it has the newest yt-dlp (GitHub → Actions → "
                "Run workflow), pick a 'YouTube login cookies' option, or turn off your VPN."
            )
            self.log("\n💡 " + hint.replace("\n\n", "\n💡 "))
            self.set_status("YouTube slammed the door on me... (；＿；)")
            self.show_error("YouTube said no (403)... Sensei!!", hint)
        elif retcode or logger.errors:
            count = len(logger.errors)
            self.log(f"\n⚠ Done, but {count or 'some'} item(s) failed Sensei... check the log above (；＿；)")
            self.set_status("S-Some of them didn't work... it's not my fault, okay?! (；＿；)")
            self.show_error(
                "Some downloads failed",
                f"{count or 'Some'} item(s) failed. Details are in the log.\n\n"
                + "\n".join(logger.errors[:5])
            )
        else:
            self.log("\n🎉 Your conversion is complete Sensei... W-Will you reward me now...♡(⁄ ⁄•⁄ω⁄•⁄ ⁄)♡")
            self.set_status("Conversion completed... Don't tell Aris about this... O-Okay... (⁄ ⁄>⁄ ▽ ⁄<⁄ ⁄)")
            self.set_progress(100)


if __name__ == "__main__":
    root = tk.Tk()
    app = DownloaderApp(root)
    root.mainloop()
