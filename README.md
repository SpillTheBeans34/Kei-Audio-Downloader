<div align="center">

<img src="expressions/idle.png" alt="Kei" width="200">

# Kei Audio Downloader

**A YouTube & Spotify to audio downloader driven by the precious and lovable Tendou Kei from Blue Archive.**

*"N-Not like I wanted to help you in the first place... (≧Д≦)"*

</div>

---

Kei Audio Downloader is a small Windows app that downloads audio from YouTube videos and playlists (and Spotify links) and converts it to **MP3, FLAC, WAV** or keeps the **original** audio. It adds the title, artist and square cover art.

The brilliant Tendou Kei will help you with all your conversion needs. Try poking her face within the app >w<.

<div align="center">

| | | | |
|:---:|:---:|:---:|:---:|
| <img src="expressions/downloading.png" width="140"><br>Downloading | <img src="expressions/converting.png" width="140"><br>Converting | <img src="expressions/done.png" width="140"><br>Done! | <img src="expressions/error.png" width="140"><br>Uwaa... error |

</div>

## Features

- **Formats:** MP3 (128–320 kbps), FLAC (compression 0–12), WAV, or the original YouTube audio (Opus/M4A) with no re-encoding.
- **YouTube, YouTube Music and Spotify links:** paste a video, song, album or playlist link.
- **Spotify support:** Kei finds each Spotify song on YouTube Music and tags it with Spotify's song name, artists, album and album cover (powered by [spotDL](https://github.com/spotDL/spotify-downloader)).
- **Playlists:** each playlist gets its own folder, files are numbered in playlist order, and the log shows progress like `[3/36]`.
- **Square cover art:** thumbnails are cropped to a centred square and embedded with the title and artist tags.
- **Song cover preview:** see the cover of the song Kei is currently working on.
- **Skips songs you already have:** re-run a playlist and only the new songs are downloaded. Your files and file names are never changed.
- **Cancel button:** stops after the current step and keeps the songs that already finished.
- **Remembers your settings:** output folder, format, quality and cookie choice.
- **YouTube login cookies**, tucked away in the Settings menu, for when YouTube asks you to prove you're not a bot.
- **Built-in How to use guide**, under Settings. Kei explains it once, so read carefully if you don't want to make her angry.
- **Tendou Kei:** her expressions change with what the app is doing, she sometimes switches to alternate idle poses, and she reacts when you poke her.

## Poke her (if you dare)

Click on Kei. Keep clicking and see what happens...

<div align="center">

<img src="expressions/poked_angry_flustered.png" width="180">

**"D-DO NOT FOLLOW THAT INSTRUCTION!! DON'T YOU DARE POKE ME, SENSEI, OR ELSE!! (#\`Д´)💢"**

</div>

## Download

1. Go to **[Releases](../../releases/latest)** and download **Kei_Audio_Downloader.zip** from the latest release.
2. **Extract the zip.** Running the app from inside the zip won't work.
3. Open the **Kei_Audio_Downloader** folder and run `Kei_Audio_Downloader.exe`.

> **"Windows protected your PC"?** That's normal for apps that aren't digitally signed. Click **More info → Run anyway**.

Everything the app needs, including FFmpeg and Deno, is already inside the folder. There's nothing else to install.

When updating, download the new release and replace your old folder. Your settings and download history are kept, since they're stored separately.

## How to use

1. Paste a YouTube, YouTube Music or Spotify link into **URL**.
2. Pick an **Output Location**.
3. Choose a **Format**. MP3 is the default.
4. Playlist links and Spotify albums/playlists are detected automatically. If your link is a song *inside* a playlist (`watch?v=…&list=…`), tick **Playlist** to get the whole playlist instead of just that song.
5. Press **Download (≧Д≦)**.

### Spotify links

Track, album and playlist links all work. Spotify's own audio is locked, so Kei finds the matching song on YouTube Music and downloads that. The song name, artists, album, release date and cover art come from Spotify. Albums and playlists get their own folder, and files are named `Artist - Song`.

Now and then the match might be a different version of a song (a live version, for example). Songs Kei can't find are listed in the log.

### Which format should I pick?

| Format | Best for | Notes |
|---|---|---|
| **mp3** | Playing anywhere | 320 kbps default |
| **original** | Best quality, smallest files | `.opus` (sometimes `.m4a`). Works in VLC, foobar2000 and phones |
| **flac** | Programs or devices that need FLAC | Lossless copy of YouTube's audio. The compression level only affects file size |
| **wav** | Editing software | Uncompressed, no cover art |

YouTube's audio is already compressed, so FLAC and WAV can't sound better than **original**. They're bigger files in a different format. This applies to Spotify links too, since their audio comes from YouTube Music.

## If YouTube blocks you

<img src="expressions/botcheck.png" align="right" width="130">

*"YouTube thinks I'm a bot?! M-Me?! How rude!! (≧Д≦)💢 ...W-Well, I guess it isn't wrong... (⁄ ⁄>⁄ ▽ ⁄<⁄ ⁄)"*

If you get **"Sign in to confirm you're not a bot"** or **"HTTP Error 403"**:

- **Settings → YouTube cookies:** pick a browser you're logged into YouTube with. Firefox works best. Close the browser first.
- Or export a `cookies.txt` file and choose **cookies.txt file…**.
- Turn off your VPN if you use one.
- If it keeps happening, download the latest release, which has the newest yt-dlp.

**Never share your cookies file**, because it works like your YouTube login. Using an account with downloaders carries a small risk of YouTube restricting it, so a spare account is safest for big playlists.

<br clear="right">

## Project layout

```
.github/workflows/build.yml   Cloud build (GitHub Actions)
downloader_gui.py             The app
Kei_Audio_Downloader.spec     PyInstaller build config
kei.ico                       App icon
expressions/                  Kei's faces (idle.png is required)
```

Your settings and download history are stored in `%APPDATA%\KeiAudioDownloader\`.

## Credits

- [yt-dlp](https://github.com/yt-dlp/yt-dlp) for downloading
- [spotDL](https://github.com/spotDL/spotify-downloader) for reading Spotify links and matching songs on YouTube Music
- [FFmpeg](https://ffmpeg.org/) for converting
- [Deno](https://deno.com/) for solving YouTube's JavaScript challenges
- [Pillow](https://python-pillow.org/) for images
- Kei is a character from *Blue Archive*. This is an unofficial fan project and isn't affiliated with or endorsed by Nexon or Yostar. All character art belongs to its respective owners.

## Disclaimer

Only download content you have the right to download. Respect YouTube's and Spotify's Terms of Service and the copyright of creators.

<div align="center">

<img src="expressions/done.png" width="160">

*"...There. Now you know everything. I-It's not like I wrote all this because I wanted to help you or anything! (⁄ ⁄>⁄ ▽ ⁄<⁄ ⁄)"*

</div>

latest update: 17/12/26
