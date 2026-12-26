# SweetFox

A source plugin for [Caelestia TV Mode](https://github.com/COCONAT10MEN/caelestia-tv-mode)
that brings [SweetFox](https://sweetfox.st/) — movies and TV shows — into Watch on both PC and Android.

✅ Tested with TV mode 3.5.2 & 4.0 (PC & Android)

## Install

### On PC (TV Mode)

1. Open TV mode → Settings → **Plugins** → **Add a plugin from a link**.
2. Paste `https://github.com/COCONAT10MEN/caelestia-tv-mode-sweetfox` and confirm.
3. Its tab appears in Watch.

Or from a terminal:

```bash
python3 ~/.config/caelestia/plugins/caelestia-tv-mode/helpers/sources.py install https://github.com/COCONAT10MEN/caelestia-tv-mode-sweetfox
```

### On Android (TV Mode 4.0)

1. Open the app → **Plugins** → **Add from a link**, and paste `https://github.com/COCONAT10MEN/caelestia-tv-mode-sweetfox`.
2. Or download `sweetfox.tvplugin` from [Releases](https://github.com/COCONAT10MEN/caelestia-tv-mode-sweetfox/releases) and choose **Add from a file**.

## Update

Settings → **Plugins** → SweetFox → **Update** (or **Look for an update** on Android).

## Remove

Settings → **Plugins**, pick SweetFox and press **A** twice. Shows and movies you
added from it stay in your library, and downloads stay on disk.

## Requirements

- TV mode 3.5.0 or newer (4.0+ for Android phone support)
- Python 3 standard library only (no pip packages or external tools)

## What it can do

- Runs on both **PC** (`command`) and **Android** (`main` / `answer(args, tv)`)
- Movies and TV shows with full posters, 16:9 backdrops, season posters, episode thumbnails, runtimes, YouTube trailers, and opening videos (no TMDB API key needed)
- 10 Home-style rows on its tab (*Trending Today*, *Trending This Week*, *Now Playing*, *Airing Today*, *Popular Movies*, *Popular TV Shows*, *Top Rated Movies*, *Top Rated TV Shows*, *Hidden Gems*, *Anime*)
- Online multi-search across movies and TV shows
- Filters: Order, Streaming Service (Netflix, Prime Video, Disney+, HBO Max, Hulu, Apple TV+, Paramount+, Peacock, Crunchyroll, Starz, AMC+, MUBI, Shudder, BritBox), 18 Genres, Era/Decade, and Original Language
- Settings: Default server (Auto / Jennifer 4K / Zendaya / Sadie / Berlin), 4K / UHD preference, Subtitle language
- Per-title option: Server switcher beside Play on every movie and show
- 4K (`2160p`) & HD multi-resolution streaming and downloads, and multi-language VTT subtitles
- Skip intro and Skip credits are found by TV Mode itself, for every source

## License

MIT. See [LICENSE](LICENSE).
