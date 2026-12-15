# YouTube Playlist Sorter

Sort videos from **Watch Later** into topic playlists using keywords in their titles and descriptions.

[YouTube's API](https://developers.google.com/youtube/v3/docs/playlistItems/list) cannot list Watch Later. The app reads the Watch Later page through a separate local browser profile and copies matches into topic playlists. After a live sync, the default is to remove sorted videos from Watch Later once their destination copies are verified. The app remembers processed videos between runs.

## Features

- **One-screen desktop app** (Tkinter, nothing extra to install): sign in, Preview, Sort now. There's a headless CLI too.
- **Topic editor**: add, rename and delete topics and their keywords, with a live "try a title" tester
- **Playlist mapping**: topics are matched to playlists by name automatically, and you can override any match or create a missing playlist in one click
- **Creates new playlists on its own**: when several unmatched videos share a theme (say ten chess videos), it creates a playlist for them, but only once enough of them have built up
- **Preview mode**: see exactly where every video would go before anything changes
- **Move or copy**: choose whether to remove sorted videos in Settings. File and clipboard imports always use copy mode
- **Quota-aware**: caps videos per run, stops cleanly when the daily API quota runs out, and resumes where it left off
- **Remembers your sign-in**: the OAuth token is cached locally, so you only log in once

## Setup

### 1. Install

Requires [Python 3.9+](https://www.python.org/downloads/).

```bash
git clone https://github.com/Sir-Bob-thebald/youtube-playlist-sorter.git
cd youtube-playlist-sorter
```

You can also click **Code → Download ZIP** on GitHub and unzip it. The launchers in step 3 install the dependencies for you, or run `pip install -r requirements.txt` yourself.

### 2. Get Google API credentials

1. Open the [Google Cloud Console](https://console.cloud.google.com/) and create a project.
2. Enable the **YouTube Data API v3** under *APIs & Services → Library*.
3. Configure the **OAuth consent screen**: choose *External*, and add your own Google account as a *Test user*.
4. Under *Credentials → Create credentials → OAuth client ID*, choose **Desktop app**.
5. Download the JSON file and save it as `client_secret.json` in the project folder (see `client_secret.example.json` for the format).

> `client_secret.json`, `token.json` and `youtube_config.json` are listed in `.gitignore`. Never commit them.

### 3. Run

- **Windows:** double-click **`Start Playlist Sorter.bat`**.
- **macOS / Linux:** run `./run.sh` from the project folder.

Both launchers install the required packages the first time they run. To start it by hand instead, run `python -m playlist_sorter` (or `py -m playlist_sorter` on Windows).

1. Click **Sign in with Google**. A browser window opens for Google login.
2. Click **Connect Watch Later**. Sign in to the same YouTube account in the separate Chrome window (Edge is also supported on Windows). Once you see your list, close that window and click **OK** in the app.
   - After the first successful import, the app syncs at startup. Click **Sync now** for new videos during a session. Preview and Sort use the same imported selection.
   - The separate browser stays signed in locally. Signing out of the sorter disables automatic sync. To sign out of YouTube in that profile, open **Connect Watch Later**, sign out in the browser, close it and cancel the dialog.
   - If YouTube changes its layout or the browser cannot load your list, use **Import file** with a Google Takeout Watch Later CSV or **Import clipboard** with copied video links.
3. Click **Preview** to see where every video would go, grouped by playlist. New playlists are marked with ★. Nothing changes in your account.
4. Review the **Already sorted** group as well as new assignments. Click **Sort now** and confirm to apply.

When removal is enabled, the sorter checks the destination playlists after copying. Every new assignment, including provisional assignments, must be present in all its selected destinations. Earlier processed videos still in Watch Later qualify only when a copy exists in a linked topic playlist. These earlier removals are additional to the per-run sorting limit. The sorter verifies the active browser channel against the API channel and uses each video's **Remove from Watch later** menu action. It checks the list again after reloading. If cleanup is interrupted, sync and preview again. Use **--keep** on the command line for copy-only runs.

Everything else is in **Settings**:

- **Topics**: edit topics and keywords, and test how a title would be classified.
- **Playlists**: choose which playlist each topic goes to.
- **Options**: source playlist name, move vs. copy, videos per run, and the rules for creating new playlists.

### Command line

```bash
python -m playlist_sorter --cli --dry-run  # sync after desktop setup and preview
python -m playlist_sorter --cli --import-file "Watch later.csv" --dry-run          # preview
python -m playlist_sorter --cli --import-file "Watch later.csv" --max 40           # sort up to 40 videos

python -m playlist_sorter --cli --source "To Sort"  # use a regular playlist
python -m playlist_sorter --cli --import-file "Watch later.csv" --no-new-playlists # only use existing topics
python -m playlist_sorter --cli --import-file "Watch later.csv" --min-new 5 --max-new 2 --max-topics 15
```

## How classification works

For each topic, every keyword is matched case-insensitively at the start of a word, so `politic` also matches *political*:

- **+3** if the keyword appears in the title
- **+1** for each occurrence in the title or description

A keyword in the title qualifies. Descriptions need at least two keyword hits for the same topic, excluding URLs. If one topic clearly wins (more than twice the average score), the video goes there. Otherwise it is added to every qualifying topic. Videos with no match go through category discovery first, then closest-topic matching.

### New playlists for unmatched videos

Before sorting, the app looks at every video in the source playlist that matches no topic and searches the titles for shared themes, such as a word or two-word phrase like *chess* or *black hole*. Common filler words (*explained*, *tutorial*, *episode*, *official*…) are ignored. The theme shared by the most videos becomes a new topic, gets its own private playlist, and the process repeats on the videos that are left.

The default threshold is **10 distinct videos**. Movie, film and cinema count together toward Movies. The threshold stays fixed as your collection grows. You can change it in Settings. The default limits are three new playlists per run and 20 topics overall.

**[Provisional]** means the video has no linked keyword match yet. The sorter makes a temporary copy only for a clear semantic match. The minimum cosine similarity is 0.40, with a lead of at least 0.06 over the runner-up. The first comparison downloads MiniLM and its tokenizer (about 24 MB) to `.topic-model`. Matching then runs locally. Review guesses in Preview.

**Staying in Watch Later** means no copy will be made. These videos remain eligible for a new group of 10 on future runs and do not consume the per-run sorting limit. Unmatched videos stay in Watch Later even when removal is enabled.

**[Reclassified]** means a provisional video now has a specific match. For example, nine provisional movie videos and one new movie video qualify for Movies. On **Sort now**, the app checks or adds the destination first. In other playlists it removes only the exact provisional entry it inserted, after checking the playlist and video IDs. Manual entries and replacements stay in place. If a batch limit or failed transfer interrupts the move, run Sort again to resume. Sync and Preview do not change YouTube.

Keep `youtube_config.json` private and backed up. It stores provisional titles, descriptions and playlist-item IDs by YouTube channel, including videos no longer in Watch Later. Older records do not authorize removing any entries from other topic playlists.

New topics are added to `topics.json`, where you can rename them or refine their keywords like any other topic. Use **Preview only** to see which playlists would be created before anything changes. All of these settings are on the **Sort** tab, and you can switch the feature off there.

Topics are stored in [`topics.json`](topics.json). Edit them in the app or by hand.

## API quota

The YouTube Data API allows **10,000 units per day** by default. Adding a video to a playlist costs 50 units and removing one costs 50, so a move costs about 100 units, and creating a playlist costs 50. That works out to **roughly 100 videos per day**. Progress is saved after every video, so the next run picks up where the last one stopped.

## Project structure

```
Start Playlist Sorter.bat   # Windows launcher (double-click)
run.sh                      # macOS / Linux launcher
playlist_sorter/
  core.py      # auth, API calls, categorisation, sorting (no UI)
  gui.py       # Tkinter interface
  cli.py       # command-line interface
  __main__.py  # entry point: GUI by default, --cli for terminal
topics.json    # your topics and keywords
```

## License

[MIT](LICENSE)
