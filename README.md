<div align="center">

<img src="expressions/idle.png" alt="Kei" width="200">

# Kei YT to Audio Converter

**A YouTube-to-audio converter driven by the precious and lovable Tendou Kei from Blue Archive.**

*"N-Not like I wanted to help you in the first place... (≧Д≦)"*

</div>

---

Kei Audio Converter is a small Windows app that downloads audio from YouTube videos and playlists and converts it to **MP3, FLAC, WAV** or keeps the **original** audio. It adds the title, artist and square cover art.

The brilliant Tendou Kei will help you with all your conversion needs. Try poking her face within the app >w<.

<div align="center">

| | | | |
|:---:|:---:|:---:|:---:|
| <img src="expressions/downloading.png" width="140"><br>Downloading | <img src="expressions/converting.png" width="140"><br>Converting | <img src="expressions/done.png" width="140"><br>Done! | <img src="expressions/error.png" width="140"><br>Uwaa... error |

</div>

## Features

- **Formats:** MP3 (128–320 kbps), FLAC (compression 0–12), WAV, or the original YouTube audio (Opus/M4A) with no re-encoding.
- **Playlists:** each playlist gets its own folder, files are numbered in playlist order, and the log shows progress like `[3/36]`.
- **Square cover art:** thumbnails are cropped to a centred square and embedded with the title and artist tags.
- **Skips songs you already have:** re-run a playlist and only the new songs are downloaded. Your files and file names are never changed.
- **Cancel button:** stops after the current step and keeps the songs that already finished.
- **Remembers your settings:** output folder, format, quality and cookie choice.
- **YouTube login cookies**, tucked away in the Settings menu, for when YouTube asks you to prove you're not a bot.
- **Built-in How to use guide**, under Settings. Kei explains it once, so read carefully if you don't want to make her angry.
- **Tendou Kei:** her expressions change with what the app is doing, she sometimes switches to alternate idle poses, and she reacts when you poke her.

## Poke her (if you dare)

Click on Kei. Keep clicking and see what happens.

<div align="center">

| 1–4 pokes | 5–9 pokes | 10–14 pokes | 15+ pokes |
|:---:|:---:|:---:|:---:|
| <img src="expressions/poked.png" width="140"> | <img src="expressions/poked_angry.png" width="140"> | <img src="expressions/poked_angry_flustered.png" width="140"> | <img src="expressions/converting.png" width="140"> |
| *"Hey! Don't poke me! (≧Д≦)💢"* | *"ARGHH... I'm telling Aris! (#\`Д´)💢"* | *"I-I'm not blushing!! My processor is just overheating!! (#\`Д´)💢"* | *"...F-Fine. You can poke me a little... (⁄ ⁄>⁄ ▽ ⁄<⁄ ⁄)"* |

</div>

## Download

1. Go to the **[Actions](../../actions)** tab and open the latest successful **Build Windows app** run.
2. Under **Artifacts**, download **Kei_Audio_Converter**.
3. **Extract the zip.** Running the app from inside the zip won't work.
4. Run `Kei_Audio_Converter.exe`.

> **"Windows protected your PC"?** That's normal for apps that aren't digitally signed. Click **More info → Run anyway**.

Everything the app needs, including FFmpeg and Deno, is already inside the folder. There's nothing else to install.

## How to use

1. Paste a YouTube link into **URL**.
2. Pick an **Output Location**.
3. Choose a **Format**. MP3 is the default.
4. For a playlist, tick **Playlist**.
5. Press **Download (≧Д≦)**.

### Which format should I pick?

| Format | Best for | Notes |
|---|---|---|
| **mp3** | Playing anywhere | 320 kbps default |
| **original** | Best quality, smallest files | `.opus` (sometimes `.m4a`). Works in VLC, foobar2000 and phones |
| **flac** | Programs or devices that need FLAC | Lossless copy of YouTube's audio. The compression level only affects file size |
| **wav** | Editing software | Uncompressed, no cover art |

YouTube's audio is already compressed, so FLAC and WAV can't sound better than **original**. They're bigger files in a different format.

## If YouTube blocks you

<img src="expressions/botcheck.png" align="right" width="130">

*"YouTube thinks I'm a bot?! M-Me?! How rude!! (≧Д≦)💢 ...W-Well, I guess it isn't wrong... (⁄ ⁄>⁄ ▽ ⁄<⁄ ⁄)"*

If you get **"Sign in to confirm you're not a bot"** or **"HTTP Error 403"**:

- **Settings → YouTube cookies:** pick a browser you're logged into YouTube with. Firefox works best. Close the browser first.
- Or export a `cookies.txt` file and choose **cookies.txt file…**.
- Turn off your VPN if you use one.
- If it keeps happening, rebuild the app to get the newest yt-dlp (see below).

**Never share your cookies file**, because it works like your YouTube login. Using an account with downloaders carries a small risk of YouTube restricting it, so a spare account is safest for big playlists.

<br clear="right">

## Project layout

```
.github/workflows/build.yml   Cloud build (GitHub Actions)
downloader_gui.py             The app
Kei_Audio_Converter.spec      PyInstaller build config
kei.ico                       App icon
expressions/                  Kei's faces (idle.png is required)
```

Your settings and download history are stored in `%APPDATA%\KeiAudioDownloader\`.

## Credits

- [yt-dlp](https://github.com/yt-dlp/yt-dlp) for downloading
- [FFmpeg](https://ffmpeg.org/) for converting
- [Deno](https://deno.com/) for solving YouTube's JavaScript challenges
- [Pillow](https://python-pillow.org/) for images
- Kei is a character from *Blue Archive*. This is an unofficial fan project and isn't affiliated with or endorsed by Nexon or Yostar. All character art belongs to its respective owners.

## Disclaimer

Only download content you have the right to download. Respect YouTube's Terms of Service and the copyright of creators.

<div align="center">

<img src="expressions/done.png" width="160">

*"...There. Now you know everything. I-It's not like I wrote all this because I wanted to help you or anything! (⁄ ⁄>⁄ ▽ ⁄<⁄ ⁄)"*

</div>

latest update: 17/12/26
