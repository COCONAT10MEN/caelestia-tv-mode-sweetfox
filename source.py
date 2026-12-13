#!/usr/bin/env python3
"""SweetFox (https://sweetfox.st/) source plugin for Caelestia TV Mode 3.2 (protocol 1).

Full SweetFox experience in TV Mode:
  - Both Movies and TV Shows via SweetFox's /tmdb/ proxy (no TMDB API key required)
  - 10 Home-style curated rows (Trending Today, Trending This Week, Now Playing,
    Airing Today, Popular Movies/TV, Top Rated Movies/TV, Hidden Gems, Anime)
  - 5 in-tab Filters: Order, Streaming Service (Netflix, Prime Video, Disney+, HBO Max,
    Hulu, Apple TV+, Paramount+, Peacock, Crunchyroll, Starz, AMC+, MUBI, Shudder, BritBox),
    Genre, Era/Decade, and Original Language
  - Global Settings & Per-Title Server switcher (Auto, Jennifer 4K, Zendaya, Sadie, Berlin)
  - Multi-resolution playback & download qualities, multi-language VTT subtitles,
    and Skip intro / Skip credits via SweetFox /api/segments (+ AniSkip fallback for anime)

Commands (Caelestia TV Mode source plugin protocol v1):
  python3 source.py rows                     -> {"rows": [{"title", "items"}, ...]}
  python3 source.py movies [<page>]          -> {"items": [...], "next": <page> | null}
  python3 source.py shows [<page>]           -> {"items": [...], "next": <page> | null}
  python3 source.py movie <id>               -> one movie with options
  python3 source.py show <id>                -> one show with seasons, episodes, and options
  python3 source.py search <words> [<page>]  -> {"items": [...], "next": <page> | null}
  python3 source.py stream movie <id>        -> {"url", "headers", "subtitles", "qualities", "intro", "outro"}
  python3 source.py stream episode <id>      -> {"url", "headers", "subtitles", "qualities", "intro", "outro"}
"""

from concurrent.futures import ThreadPoolExecutor
import datetime
import json
import os
import re
import socket
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE_DIR = os.environ.get("TV_SOURCE_CACHE") or os.path.join(HERE, ".cache")

SWEETFOX = "https://sweetfox.st"
IMG_BASE = "https://image.tmdb.org/t/p"
CINEZO_ORIGIN = "https://player.cinezo.live"

UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
API_UA = "caelestia-tv-mode-sweetfox/1.4"

ROWS_TTL = 1800               # 30 minutes
ANILIST_TTL = 30 * 24 * 3600
ANISKIP_TTL = 30 * 24 * 3600
HTTP_TIMEOUT = 15

# Unified genre slug -> (movie_tmdb_id, tv_tmdb_id)
GENRE_FILTER_MAP = {
    "action": (28, 10759),
    "adventure": (12, 10759),
    "animation": (16, 16),
    "comedy": (35, 35),
    "crime": (80, 80),
    "documentary": (99, 99),
    "drama": (18, 18),
    "family": (10751, 10751),
    "fantasy": (14, 10765),
    "history": (36, 10768),
    "horror": (27, 9648),
    "music": (10402, 10402),
    "mystery": (9648, 9648),
    "romance": (10749, 10749),
    "scifi": (878, 10765),
    "thriller": (53, 80),
    "war": (10752, 10768),
    "western": (37, 37),
}

TMDB_GENRE_NAMES = {
    28: "Action", 12: "Adventure", 16: "Animation", 35: "Comedy",
    80: "Crime", 99: "Documentary", 18: "Drama", 10751: "Family",
    14: "Fantasy", 36: "History", 27: "Horror", 10402: "Music",
    9648: "Mystery", 10749: "Romance", 878: "Sci-Fi", 10770: "TV Movie",
    53: "Thriller", 10752: "War", 37: "Western", 10759: "Action & Adventure",
    10762: "Kids", 10763: "News", 10764: "Reality", 10765: "Sci-Fi & Fantasy",
    10766: "Soap", 10767: "Talk", 10768: "War & Politics",
}

DECADE_RANGES = {
    "2020s": ("2020-01-01", "2029-12-31"),
    "2010s": ("2010-01-01", "2019-12-31"),
    "2000s": ("2000-01-01", "2009-12-31"),
    "1990s": ("1990-01-01", "1999-12-31"),
    "1980s": ("1980-01-01", "1989-12-31"),
    "classic": ("1900-01-01", "1979-12-31"),
}

LANG_CODE_MAP = {
    "english": "en", "eng": "en", "en": "en",
    "arabic": "ar", "ara": "ar", "ar": "ar",
    "spanish": "es", "spa": "es", "es": "es",
    "french": "fr", "fre": "fr", "fra": "fr", "fr": "fr",
    "german": "de", "ger": "de", "deu": "de", "de": "de",
    "portuguese": "pt", "por": "pt", "pt": "pt",
    "hindi": "hi", "hin": "hi", "hi": "hi",
    "italian": "it", "ita": "it", "it": "it",
    "japanese": "ja", "jpn": "ja", "ja": "ja",
    "korean": "ko", "kor": "ko", "ko": "ko",
    "chinese": "zh", "zho": "zh", "chi": "zh", "zh": "zh",
    "russian": "ru", "rus": "ru", "ru": "ru",
    "turkish": "tr", "tur": "tr", "tr": "tr",
    "dutch": "nl", "dut": "nl", "nld": "nl", "nl": "nl",
    "polish": "pl", "pol": "pl", "pl": "pl",
    "swedish": "sv", "swe": "sv", "sv": "sv",
    "indonesian": "id", "ind": "id", "id": "id",
    "vietnamese": "vi", "vie": "vi", "vi": "vi",
    "thai": "th", "tha": "th", "th": "th",
    "hebrew": "he", "heb": "he", "he": "he",
    "persian": "fa", "farsi": "fa", "fas": "fa", "fa": "fa",
    "ukrainian": "uk", "ukr": "uk", "uk": "uk",
    "greek": "el", "gre": "el", "ell": "el", "el": "el",
    "romanian": "ro", "ron": "ro", "rum": "ro", "ro": "ro",
    "czech": "cs", "ces": "cs", "cze": "cs", "cs": "cs",
    "hungarian": "hu", "hun": "hu", "hu": "hu",
}


# ===================================================================== protocol helpers

def answer(obj):
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()
    sys.exit(0)


def fail(code, message):
    answer({"error": {"code": code, "message": message}})


def load_options():
    try:
        raw = json.loads(os.environ.get("TV_OPTIONS") or "{}")
        return raw if isinstance(raw, dict) else {}
    except ValueError:
        return {}


# ===================================================================== cache helpers

def cache_path(name):
    os.makedirs(CACHE_DIR, exist_ok=True)
    return os.path.join(CACHE_DIR, name)


def read_json(name):
    try:
        with open(cache_path(name), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def write_json(name, obj):
    try:
        p = cache_path(name)
        tmp = f"{p}.{os.getpid()}.part"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))
        os.replace(tmp, p)
    except OSError:
        pass


# ===================================================================== HTTP & TMDB proxy

class HttpStatusError(Exception):
    def __init__(self, code, url, msg=""):
        super().__init__(f"HTTP {code} for {url}: {msg}")
        self.code = code
        self.url = url


def http_get_text(url, headers=None, timeout=HTTP_TIMEOUT):
    hdrs = {"User-Agent": UA, "Accept": "application/json, */*;q=0.8"}
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, headers=hdrs)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.geturl(), r.read().decode("utf-8", "ignore")
    except urllib.error.HTTPError as e:
        raise HttpStatusError(e.code, url, str(e.reason)) from e


def tmdb_get(path, params=None, timeout=HTTP_TIMEOUT):
    q = dict(params or {})
    q.setdefault("language", "en-US")
    qs = urllib.parse.urlencode({k: v for k, v in q.items() if v is not None and v != ""})
    url = f"{SWEETFOX}/tmdb/{path.lstrip('/')}" + (f"?{qs}" if qs else "")
    _, _, body = http_get_text(url, headers={"Referer": SWEETFOX + "/"}, timeout=timeout)
    return json.loads(body)


def map_network_error(err, not_found_msg="Item not found on SweetFox."):
    if isinstance(err, HttpStatusError):
        if err.code == 404:
            fail("not_found", not_found_msg)
        if err.code in (401, 403):
            fail("unavailable", f"SweetFox refused the request (HTTP {err.code}).")
        fail("unavailable", f"SweetFox returned HTTP {err.code}.")
    if isinstance(err, (socket.timeout, TimeoutError)):
        fail("timeout", "SweetFox took too long to respond.")
    if isinstance(err, urllib.error.URLError):
        if isinstance(err.reason, (socket.timeout, TimeoutError)):
            fail("timeout", "SweetFox took too long to respond.")
        fail("unavailable", f"Could not reach SweetFox: {err.reason}")
    fail("unavailable", f"Could not reach SweetFox: {err}")


# ===================================================================== TMDB item formatting

def parse_year(date_str):
    if isinstance(date_str, str) and len(date_str) >= 4 and date_str[:4].isdigit():
        return int(date_str[:4])
    return 0


def tmdb_img(path, size="w500"):
    if isinstance(path, str) and path.startswith("/"):
        return f"{IMG_BASE}/{size}{path}"
    return ""


def format_list_item(raw, kind, include_kind=False):
    if not isinstance(raw, dict):
        return None
    tid = raw.get("id")
    title = (raw.get("title") if kind == "movie" else raw.get("name")) or raw.get("title") or raw.get("name") or ""
    if not tid or not str(title).strip():
        return None

    date_str = raw.get("release_date") if kind == "movie" else raw.get("first_air_date")
    genres = []
    if isinstance(raw.get("genres"), list):
        genres = [g.get("name", "") for g in raw["genres"] if isinstance(g, dict) and g.get("name")]
    elif isinstance(raw.get("genre_ids"), list):
        genres = [TMDB_GENRE_NAMES[g] for g in raw["genre_ids"] if g in TMDB_GENRE_NAMES]

    item = {
        "id": str(tid),
        "title": str(title).strip(),
        "year": parse_year(date_str),
        "description": (raw.get("overview") or "").strip(),
        "cover": tmdb_img(raw.get("poster_path"), "w500"),
        "backdrop": tmdb_img(raw.get("backdrop_path"), "w1280"),
        "genres": genres[:3],
    }
    if kind == "movie" and raw.get("runtime"):
        try:
            item["runtime"] = int(raw["runtime"]) * 60
        except (TypeError, ValueError):
            pass
    if include_kind:
        item["kind"] = kind
    return item


def title_server_options(opts):
    cur = str(opts.get("server") or "auto").strip().lower()
    valid = {"auto", "jennifer", "zendaya", "sadie", "berlin"}
    if cur not in valid:
        cur = "auto"
    return [
        {
            "id": "server",
            "label": "Server",
            "choices": [
                {"id": "auto", "label": "Auto"},
                {"id": "jennifer", "label": "Jennifer 4K"},
                {"id": "zendaya", "label": "Zendaya"},
                {"id": "sadie", "label": "Sadie"},
                {"id": "berlin", "label": "Berlin"},
            ],
            "default": cur,
        }
    ]


# ===================================================================== discover & filtering

def build_discover_params(kind, page, opts):
    is_movie = kind == "movie"
    order = str(opts.get("order") or "popular").strip().lower()
    service = str(opts.get("service") or "any").strip().lower()
    genre = str(opts.get("genre") or "any").strip().lower()
    decade = str(opts.get("decade") or "any").strip().lower()
    orig_lang = str(opts.get("orig_lang") or "any").strip().lower()

    has_filters = any(v not in ("", "any") for v in (service, genre, decade, orig_lang))

    # Pure trending mode with no extra filters
    if order == "trending" and not has_filters:
        path = "trending/movie/week" if is_movie else "trending/tv/week"
        return path, {"page": page}

    today = datetime.date.today().isoformat()
    date_field = "primary_release_date" if is_movie else "first_air_date"
    sort_map = {
        "popular": "popularity.desc",
        "trending": "popularity.desc",
        "rating": "vote_average.desc",
        "newest": f"{date_field}.desc",
        "oldest": f"{date_field}.asc",
        "az": "original_title.asc" if is_movie else "name.asc",
    }
    params = {
        "page": page,
        "include_adult": "false",
        "sort_by": sort_map.get(order, "popularity.desc"),
    }

    if order == "rating":
        params["vote_count.gte"] = 300 if is_movie else 150
    elif order == "newest":
        params[f"{date_field}.lte"] = today
        params["vote_count.gte"] = 10 if is_movie else 5
    elif order == "oldest":
        params[f"{date_field}.gte"] = "1920-01-01"
        params["vote_count.gte"] = 50 if is_movie else 20

    if service.isdigit():
        params["with_watch_providers"] = service
        params["watch_region"] = "US"
        params["with_watch_monetization_types"] = "flatrate"

    if genre in GENRE_FILTER_MAP:
        gid = GENRE_FILTER_MAP[genre][0] if is_movie else GENRE_FILTER_MAP[genre][1]
        params["with_genres"] = gid

    if decade in DECADE_RANGES:
        gte, lte = DECADE_RANGES[decade]
        params[f"{date_field}.gte"] = gte
        params[f"{date_field}.lte"] = min(lte, today) if order == "newest" else lte

    if orig_lang and orig_lang != "any":
        params["with_original_language"] = orig_lang

    return ("discover/movie" if is_movie else "discover/tv"), params


# ===================================================================== rows, lists, search, details

def cmd_rows(opts):
    cached = read_json("rows.json")
    now = int(time.time())
    if isinstance(cached, dict) and cached.get("rows") and now - int(cached.get("at") or 0) < ROWS_TTL:
        answer({"rows": cached["rows"]})

    row_specs = [
        ("Trending Today", "trending/all/day", {}, None),
        ("Trending This Week", "trending/all/week", {}, None),
        ("Now Playing", "movie/now_playing", {}, "movie"),
        ("Airing Today", "tv/airing_today", {}, "show"),
        ("Popular Movies", "movie/popular", {}, "movie"),
        ("Popular TV Shows", "tv/popular", {}, "show"),
        ("Top Rated Movies", "movie/top_rated", {}, "movie"),
        ("Top Rated TV Shows", "tv/top_rated", {}, "show"),
        (
            "Hidden Gems",
            "discover/movie",
            {
                "sort_by": "vote_average.desc",
                "vote_count.gte": 150,
                "vote_count.lte": 1500,
                "vote_average.gte": 7.3,
                "include_adult": "false",
            },
            "movie",
        ),
        (
            "Anime",
            "discover/tv",
            {
                "with_genres": 16,
                "with_original_language": "ja",
                "sort_by": "popularity.desc",
                "include_adult": "false",
            },
            "show",
        ),
    ]

    def fetch_row(spec):
        title, path, params, fixed_kind = spec
        try:
            data = tmdb_get(path, params, timeout=12)
            out = []
            for r in (data.get("results") or [])[:20]:
                if fixed_kind:
                    k = fixed_kind
                else:
                    mt = r.get("media_type")
                    if mt == "movie":
                        k = "movie"
                    elif mt == "tv":
                        k = "show"
                    else:
                        continue
                item = format_list_item(r, k, include_kind=True)
                if item and item["cover"]:
                    out.append(item)
            return title, out
        except Exception:
            return title, []

    rows = []
    with ThreadPoolExecutor(max_workers=8) as ex:
        for title, items in ex.map(fetch_row, row_specs):
            if items:
                rows.append({"title": title, "items": items})

    if not rows:
        if isinstance(cached, dict) and cached.get("rows"):
            answer({"rows": cached["rows"]})
        fail("unavailable", "Could not load rows from SweetFox.")

    write_json("rows.json", {"at": now, "rows": rows})
    answer({"rows": rows})


def cmd_list(kind, page_arg, opts):
    page = int(page_arg) if page_arg and page_arg.isdigit() and int(page_arg) > 0 else 1
    path, params = build_discover_params(kind, page, opts)
    try:
        data = tmdb_get(path, params)
    except Exception as e:
        map_network_error(e)

    items = []
    for r in data.get("results") or []:
        it = format_list_item(r, kind, include_kind=False)
        if it:
            items.append(it)

    if str(opts.get("order") or "").lower() == "az":
        items.sort(key=lambda x: x["title"].lower())

    total_pages = min(int(data.get("total_pages") or 1), 500)
    nxt = str(page + 1) if page < total_pages and items else None
    answer({"items": items, "next": nxt})


def cmd_movie(mid, opts):
    mid = str(mid or "").strip()
    if not mid.isdigit():
        fail("not_found", "Invalid movie id.")
    try:
        raw = tmdb_get(f"movie/{mid}")
    except Exception as e:
        map_network_error(e, "This movie is not available on SweetFox.")

    item = format_list_item(raw, "movie", include_kind=False)
    if not item:
        fail("not_found", "This movie is not available on SweetFox.")
    item["options"] = title_server_options(opts)
    answer(item)


def cmd_show(tid, opts):
    tid = str(tid or "").strip()
    if not tid.isdigit():
        fail("not_found", "Invalid show id.")
    try:
        raw = tmdb_get(f"tv/{tid}")
    except Exception as e:
        map_network_error(e, "This show is not available on SweetFox.")

    item = format_list_item(raw, "show", include_kind=False)
    if not item:
        fail("not_found", "This show is not available on SweetFox.")

    raw_seasons = [s for s in (raw.get("seasons") or []) if isinstance(s, dict)]
    regular = [s for s in raw_seasons if int(s.get("season_number") or 0) > 0]
    specials = [s for s in raw_seasons if int(s.get("season_number") or 0) == 0]
    target_seasons = regular if regular else specials
    # Cap very long-running daily shows at 50 seasons to stay well under timeout
    target_seasons = target_seasons[:50]

    today = datetime.date.today().isoformat()

    def fetch_season(smeta):
        snum = int(smeta.get("season_number") or 0)
        try:
            sd = tmdb_get(f"tv/{tid}/season/{snum}", timeout=12)
        except Exception:
            return None
        eps = []
        for e in sd.get("episodes") or []:
            if not isinstance(e, dict):
                continue
            ep_num = int(e.get("episode_number") or 0)
            if ep_num <= 0:
                continue
            air = e.get("air_date") or ""
            # Skip far-future unaired episodes
            if air and air > today:
                continue
            rt = int(e.get("runtime") or 0) * 60 if e.get("runtime") else 0
            eps.append({
                "id": f"{tid}-{snum}-{ep_num}",
                "number": ep_num,
                "title": (e.get("name") or f"Episode {ep_num}").strip(),
                "description": (e.get("overview") or "").strip(),
                "thumb": tmdb_img(e.get("still_path"), "w500"),
                "runtime": rt,
            })
        if not eps:
            return None
        return {
            "number": snum,
            "name": (sd.get("name") or smeta.get("name") or f"Season {snum}").strip(),
            "poster": tmdb_img(sd.get("poster_path") or smeta.get("poster_path"), "w500"),
            "episodes": eps,
        }

    seasons = []
    with ThreadPoolExecutor(max_workers=min(8, max(1, len(target_seasons)))) as ex:
        for s in ex.map(fetch_season, target_seasons):
            if s:
                seasons.append(s)

    if not seasons:
        fail("not_found", "No aired episodes were found for this show.")

    seasons.sort(key=lambda s: s["number"])
    item["seasons"] = seasons
    item["options"] = title_server_options(opts)

    # Save lightweight show metadata for anime Skip intro fallback
    meta_cache = read_json("show_meta.json")
    if not isinstance(meta_cache, dict):
        meta_cache = {}
    is_anime = (
        raw.get("original_language") == "ja"
        and any((g.get("id") == 16) for g in (raw.get("genres") or []) if isinstance(g, dict))
    )
    meta_cache[tid] = {"title": item["title"], "anime": is_anime, "at": int(time.time())}
    if len(meta_cache) > 1000:
        for k in sorted(meta_cache, key=lambda x: int((meta_cache.get(x) or {}).get("at") or 0))[:200]:
            meta_cache.pop(k, None)
    write_json("show_meta.json", meta_cache)

    answer(item)


def cmd_search(query, page_arg, opts):
    q = (query or "").strip()
    if not q:
        answer({"items": [], "next": None})
    page = int(page_arg) if page_arg and page_arg.isdigit() and int(page_arg) > 0 else 1

    try:
        data = tmdb_get("search/multi", {"query": q, "page": page, "include_adult": "false"})
    except Exception as e:
        map_network_error(e)

    genre = str(opts.get("genre") or "any").strip().lower()
    decade = str(opts.get("decade") or "any").strip().lower()
    orig_lang = str(opts.get("orig_lang") or "any").strip().lower()

    items = []
    for r in data.get("results") or []:
        mt = r.get("media_type")
        if mt == "movie":
            kind = "movie"
        elif mt == "tv":
            kind = "show"
        else:
            continue

        # Apply active tab filters to search results
        if genre in GENRE_FILTER_MAP:
            want_gid = GENRE_FILTER_MAP[genre][0] if kind == "movie" else GENRE_FILTER_MAP[genre][1]
            if want_gid not in (r.get("genre_ids") or []):
                continue
        if orig_lang and orig_lang != "any" and (r.get("original_language") or "").lower() != orig_lang:
            continue
        if decade in DECADE_RANGES:
            yr = parse_year(r.get("release_date") if kind == "movie" else r.get("first_air_date"))
            lo, hi = int(DECADE_RANGES[decade][0][:4]), int(DECADE_RANGES[decade][1][:4])
            if not (lo <= yr <= hi):
                continue

        it = format_list_item(r, kind, include_kind=True)
        if it:
            items.append(it)

    total_pages = min(int(data.get("total_pages") or 1), 50)
    nxt = str(page + 1) if page < total_pages else None
    answer({"items": items, "next": nxt})


# ===================================================================== subtitles & skip intro

def normalize_lang(raw):
    s = re.sub(r"[^a-zA-Z]+", " ", str(raw or "")).strip().lower()
    if not s:
        return "en"
    first = s.split()[0]
    if s in LANG_CODE_MAP:
        return LANG_CODE_MAP[s]
    if first in LANG_CODE_MAP:
        return LANG_CODE_MAP[first]
    return first[:2] if len(first) >= 2 else "en"


def fetch_external_subtitles(kind, tid, season=0, episode=0):
    url = (
        f"https://sub.vdrk.site/v1/tv/{tid}/{season}/{episode}"
        if kind == "tv"
        else f"https://sub.vdrk.site/v1/movie/{tid}"
    )
    try:
        _, _, body = http_get_text(url, headers={"Referer": SWEETFOX + "/"}, timeout=4.0)
        arr = json.loads(body)
        if not isinstance(arr, list):
            return []
        out = []
        seen_lang_count = {}
        for s in arr:
            if not isinstance(s, dict):
                continue
            f = (s.get("file") or s.get("url") or "").strip()
            if not f.startswith(("http://", "https://")):
                continue
            lang = normalize_lang(s.get("label") or s.get("lang") or s.get("language"))
            # Keep at most 2 variants per language so we don't crowd out other languages
            cnt = seen_lang_count.get(lang, 0)
            if cnt >= 2:
                continue
            seen_lang_count[lang] = cnt + 1
            out.append({"url": f, "lang": lang})
        return out
    except Exception:
        return []


def fetch_sweetfox_segments(kind, tid, season=0, episode=0):
    """Query SweetFox's /api/segments for intro & outro."""
    qs = (
        f"tmdbId={tid}&type=tv&season={season}&episode={episode}"
        if kind == "tv"
        else f"tmdbId={tid}&type=movie"
    )
    intro = None
    outro = None
    try:
        _, _, body = http_get_text(
            f"{SWEETFOX}/api/segments?{qs}",
            headers={"Referer": SWEETFOX + "/"},
            timeout=3.0,
        )
        data = json.loads(body)
        for seg in data.get("segments") or []:
            if not isinstance(seg, dict):
                continue
            st_type = str(seg.get("type") or seg.get("category") or seg.get("name") or "").lower()
            s = int(round(float(seg.get("start") or seg.get("startTime") or 0)))
            e = int(round(float(seg.get("end") or seg.get("endTime") or 0)))
            if e <= s or s < 0:
                continue
            if ("intro" in st_type or st_type in ("op", "opening")) and intro is None:
                intro = {"start": s, "end": e}
            elif any(k in st_type for k in ("outro", "credit", "ending")) or st_type == "ed":
                if outro is None:
                    outro = {"start": s, "end": e}
    except Exception:
        pass

    return intro, outro


def hls_duration(url, headers):
    """Best-effort total duration in seconds from an HLS media playlist."""
    if not url or ".m3u8" not in url.lower():
        return 0.0
    try:
        _, final_url, body = http_get_text(url, headers=headers, timeout=6)
        if "#EXT-X-STREAM-INF:" in body:
            lines = [l.strip() for l in body.splitlines() if l.strip()]
            for i, line in enumerate(lines):
                if line.startswith("#EXT-X-STREAM-INF:") and i + 1 < len(lines):
                    _, _, body = http_get_text(urllib.parse.urljoin(final_url, lines[i + 1]), headers=headers, timeout=6)
                    break
        if "#EXTINF:" in body:
            total = sum(float(m.group(1)) for m in re.finditer(r"#EXTINF:([0-9.]+)", body))
            if 10.0 <= total <= 36000.0:
                return total
    except Exception:
        pass
    return 0.0


def aniskip_lookup(title, season_num, ep_num, video_dur):
    """Best-effort AniSkip lookup matched against the resolved video's real duration."""
    if not title or ep_num <= 0 or video_dur < 60:
        return None, None
    cache_al = read_json("anilist.json") or {}
    now = int(time.time())
    key = f"{re.sub(r'[^a-z0-9]+', '', title.lower())}::s{season_num}"
    mal_id = 0
    hit = cache_al.get(key)
    if isinstance(hit, dict) and now - int(hit.get("at") or 0) < ANILIST_TTL:
        mal_id = int(hit.get("mal_id") or 0)
    else:
        search_q = f"{title} Season {season_num}" if season_num > 1 else title
        payload = json.dumps({
            "query": "query($s:String){Media(search:$s,type:ANIME){idMal}}",
            "variables": {"s": search_q},
        }).encode("utf-8")
        try:
            req = urllib.request.Request(
                "https://graphql.anilist.co",
                data=payload,
                headers={"Content-Type": "application/json", "Accept": "application/json", "User-Agent": API_UA},
            )
            with urllib.request.urlopen(req, timeout=2.5) as r:
                d = json.loads(r.read().decode("utf-8"))
            mal_id = int(((d.get("data") or {}).get("Media") or {}).get("idMal") or 0)
            if mal_id > 0:
                cache_al[key] = {"at": now, "mal_id": mal_id}
                write_json("anilist.json", cache_al)
        except Exception:
            return None, None

    if mal_id <= 0:
        return None, None

    req_len = int(round(video_dur))
    dur_bucket = int(round(video_dur / 5.0) * 5)
    cache_sk = read_json("aniskip.json") or {}
    skey = f"v5:{mal_id}:{ep_num}:{dur_bucket}"
    shit = cache_sk.get(skey)
    if isinstance(shit, dict) and now - int(shit.get("at") or 0) < ANISKIP_TTL:
        return shit.get("intro"), shit.get("outro")

    intro = None
    outro = None
    try:
        req = urllib.request.Request(
            f"https://api.aniskip.com/v2/skip-times/{mal_id}/{ep_num}?types=op&types=ed&episodeLength={req_len}",
            headers={"User-Agent": API_UA, "Accept": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=2.5) as r:
            d = json.loads(r.read().decode("utf-8"))
        if d.get("found"):
            for res in d.get("results") or []:
                stype = res.get("skipType")
                iv = res.get("interval") or {}
                st = int(round(float(iv.get("startTime") or 0)))
                en = int(round(float(iv.get("endTime") or 0)))
                ln = int(round(float(res.get("episodeLength") or 0)))
                if ln > 0 and abs(video_dur - ln) > 25:
                    continue
                if st >= video_dur or en > video_dur + 10:
                    continue
                if en > st >= 0:
                    if stype == "op" and intro is None:
                        intro = {"start": st, "end": en}
                    elif stype == "ed" and outro is None:
                        outro = {"start": st, "end": en, **({"length": ln} if ln >= en else {})}
    except urllib.error.HTTPError as e:
        if e.code != 404:
            return None, None
    except Exception:
        return None, None
    cache_sk[skey] = {"at": now, "intro": intro, "outro": outro}
    write_json("aniskip.json", cache_sk)
    return intro, outro


# ===================================================================== multi-server stream resolvers

def res_label_from_dims(w, h):
    if w >= 3000 or h >= 2000:
        return "4K"
    if w >= 2200 or h >= 1300:
        return "1440p"
    if w >= 1600 or h >= 900:
        return "1080p"
    if w >= 1100 or h >= 650:
        return "720p"
    if w >= 750 or h >= 440:
        return "480p"
    if h > 0:
        return f"{h}p"
    return "Auto"


def parse_m3u8_variants(m3u8_url, headers):
    """Fetch an HLS playlist and return (has_separate_audio, [(w, h, abs_url)])."""
    try:
        _, final_url, body = http_get_text(m3u8_url, headers=headers, timeout=8)
    except Exception:
        return False, []
    if "#EXTM3U" not in body:
        return False, []

    has_sep_audio = "#EXT-X-MEDIA:TYPE=AUDIO" in body
    variants = []
    lines = [l.strip() for l in body.splitlines() if l.strip()]
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.startswith("#EXT-X-STREAM-INF:") and i + 1 < len(lines):
            uri = urllib.parse.urljoin(final_url, lines[i + 1])
            rm = re.search(r"RESOLUTION=(\d+)x(\d+)", line)
            w, h = (int(rm.group(1)), int(rm.group(2))) if rm else (0, 0)
            variants.append((w, h, uri))
            i += 1
        i += 1
    variants.sort(key=lambda x: -(x[0] * x[1] or x[1]))
    return has_sep_audio, variants


def resolve_jennifer(kind, tid, season, episode, uhd_on):
    url = (
        f"https://punkflix.net/tv/{tid}/{season}/{episode}.json"
        if kind == "tv"
        else f"https://punkflix.net/movie/{tid}.json"
    )
    hdrs = {
        "User-Agent": UA,
        "Referer": CINEZO_ORIGIN + "/",
        "Origin": CINEZO_ORIGIN,
    }
    try:
        _, _, body = http_get_text(url, headers=hdrs, timeout=10)
        d = json.loads(body)
    except Exception:
        return None

    stream_obj = d.get("stream") or {}
    remux_url = (stream_obj.get("remux") or "").strip()
    hls_url = (stream_obj.get("hls") or stream_obj.get("original") or "").strip()
    if not remux_url and not hls_url:
        return None

    res_str = str((d.get("quality") or {}).get("resolution") or "")
    rm = re.match(r"(\d+)x(\d+)", res_str)
    orig_label = res_label_from_dims(int(rm.group(1)), int(rm.group(2))) if rm else "HD"

    qualities = []
    seen_labels = set()

    def add_q(label, link):
        if link and label and label not in seen_labels:
            seen_labels.add(label)
            qualities.append({"label": label[:20], "url": link})

    # Direct remux works cleanly in both mpv AND ffmpeg downloads (even with 4K + multi-audio)
    if remux_url:
        add_q(f"{orig_label} Direct", remux_url)

    if hls_url:
        has_sep_audio, variants = parse_m3u8_variants(hls_url, hdrs)
        if variants and not has_sep_audio:
            for w, h, vurl in variants:
                add_q(res_label_from_dims(w, h), vurl)
        else:
            # Separate-audio master HLS: keep full master playlist so audio+subs stay intact
            hls_lbl = f"{orig_label} HLS" if remux_url else orig_label
            add_q(hls_lbl, hls_url)

    # Pick Auto URL based on 4K/UHD preference
    if remux_url and (uhd_on or orig_label != "4K" or not hls_url):
        chosen = remux_url
    else:
        chosen = hls_url or remux_url

    subs = []
    for s in d.get("subtitles") or []:
        if isinstance(s, dict) and (s.get("url") or "").startswith(("http://", "https://")):
            subs.append({"url": s["url"], "lang": normalize_lang(s.get("language") or s.get("title") or "en")})

    return {
        "server": "jennifer",
        "url": chosen,
        "headers": hdrs,
        "qualities": qualities,
        "subtitles": subs,
        "duration": float(d.get("duration_ms") or 0) / 1000.0,
    }


def resolve_proxy_server(server_id, kind, tid, season, episode):
    if server_id == "zendaya":
        base = "https://proxy.yenime.net"
    else:
        base = "https://proxy1.flikhub.net"

    if kind == "tv":
        url = f"{base}/tv?id={tid}&season={season}&episode={episode}&mode=json&sources={server_id}&hevc=1"
    else:
        url = f"{base}/movie?id={tid}&mode=json&sources={server_id}&hevc=1"

    hdrs = {
        "User-Agent": UA,
        "Referer": CINEZO_ORIGIN + "/",
        "Origin": CINEZO_ORIGIN,
    }
    try:
        _, _, body = http_get_text(url, headers=hdrs, timeout=12)
        d = json.loads(body)
    except Exception:
        return None

    src = d.get("source")
    if not isinstance(src, dict) or not (src.get("url") or "").startswith(("http://", "https://")):
        return None

    stream_url = src["url"].strip()
    stype = str(src.get("type") or "").lower()
    qualities = []

    if ".m3u8" in stream_url.lower() or stype == "hls":
        has_sep_audio, variants = parse_m3u8_variants(stream_url, hdrs)
        if variants and not has_sep_audio:
            seen = set()
            for w, h, vurl in variants:
                lbl = res_label_from_dims(w, h)
                if lbl not in seen:
                    seen.add(lbl)
                    qualities.append({"label": lbl, "url": vurl})
        else:
            m = re.search(r"/(2160|1440|1080|720|480|360)/", urllib.parse.unquote(stream_url))
            lbl = f"{m.group(1)}p" if m else "HLS"
            qualities.append({"label": lbl, "url": stream_url})
    elif ".mpd" in stream_url.lower() or stype == "dash":
        m = re.search(r"_(2160|1440|1080|720|480|360)_", urllib.parse.unquote(stream_url))
        lbl = f"{m.group(1)}p DASH" if m else "DASH"
        qualities.append({"label": lbl, "url": stream_url})
    else:
        qualities.append({"label": server_id.title(), "url": stream_url})

    subs = []
    for s in d.get("subtitles") or []:
        if isinstance(s, dict):
            su = (s.get("url") or s.get("file") or "").strip()
            if su.startswith(("http://", "https://")):
                subs.append({"url": su, "lang": normalize_lang(s.get("lang") or s.get("language") or s.get("label") or "en")})

    return {
        "server": server_id,
        "url": stream_url,
        "headers": hdrs,
        "qualities": qualities,
        "subtitles": subs,
    }


def cmd_stream(media_kind, remote_id, opts):
    if media_kind == "movie":
        tid = str(remote_id or "").strip()
        if not tid.isdigit():
            fail("not_found", "Invalid movie id.")
        kind, season, episode = "movie", 0, 0
    else:
        m = re.fullmatch(r"(\d+)-(\d+)-(\d+)", str(remote_id or "").strip())
        if not m:
            fail("not_found", "Invalid episode id.")
        kind, tid, season, episode = "tv", m.group(1), int(m.group(2)), int(m.group(3))

    pref_server = str(opts.get("server") or "auto").strip().lower()
    uhd_on = str(opts.get("uhd") or "on").strip().lower() != "off"
    sub_pref = str(opts.get("sub_lang") or "all").strip().lower()

    # Run subtitles + skip intro/credits lookups concurrently while resolving stream servers
    # (TV Mode's own per-show player setting controls whether Skip intro / Skip credits are shown).
    bg_ex = ThreadPoolExecutor(max_workers=2)
    fut_subs = bg_ex.submit(fetch_external_subtitles, kind, tid, season, episode) if sub_pref != "off" else None
    fut_segs = bg_ex.submit(fetch_sweetfox_segments, kind, tid, season, episode)

    if pref_server == "auto":
        order = ["jennifer", "sadie", "zendaya", "berlin"]
    else:
        order = [pref_server]

    picked = None
    extra_qualities = []

    for srv in order:
        if srv == "jennifer":
            res = resolve_jennifer(kind, tid, season, episode, uhd_on)
        else:
            res = resolve_proxy_server(srv, kind, tid, season, episode)
        if res:
            picked = res
            break

    # In Auto mode, if primary server only offered 1 resolution (e.g. 1080p) or backup is fast,
    # check one lightweight backup only if primary failed (already handled above).
    if not picked:
        bg_ex.shutdown(wait=False)
        if pref_server != "auto":
            fail("not_found", f"Server {pref_server.title()} doesn't have this title. Switch Server to Auto or try another.")
        fail("not_found", "No working stream was found for this title on SweetFox right now.")

    # Merge subtitles (server's own first, then external vdrk.site)
    merged_subs = []
    seen_sub_urls = set()
    ext_subs = []
    if fut_subs is not None:
        try:
            ext_subs = fut_subs.result(timeout=2.0) or []
        except Exception:
            ext_subs = []

    all_subs = (picked.get("subtitles") or []) + ext_subs
    if sub_pref != "off":
        for s in all_subs:
            u = s.get("url") or ""
            l = s.get("lang") or "en"
            if not u or u in seen_sub_urls:
                continue
            if sub_pref != "all" and l != sub_pref:
                continue
            seen_sub_urls.add(u)
            merged_subs.append({"url": u, "lang": l})
        # Put English first when showing all languages
        if sub_pref == "all":
            merged_subs.sort(key=lambda x: (0 if x["lang"] == "en" else 1, x["lang"]))

    intro = None
    outro = None
    if fut_segs is not None:
        try:
            intro, outro = fut_segs.result(timeout=3.5)
        except Exception:
            intro, outro = None, None
    bg_ex.shutdown(wait=False)

    # Duration-matched AniSkip fallback for Japanese anime episodes when /api/segments has none
    if not intro and not outro and kind == "tv" and episode > 0:
        meta_cache = read_json("show_meta.json") or {}
        info = meta_cache.get(str(tid))
        if isinstance(info, dict) and info.get("anime") and info.get("title"):
            video_dur = float(picked.get("duration") or 0.0)
            if video_dur < 60:
                video_dur = hls_duration(picked.get("url") or "", picked.get("headers") or {})
            if video_dur >= 60:
                intro, outro = aniskip_lookup(info["title"], season, episode, video_dur)

    out = {
        "url": picked["url"],
        "headers": picked["headers"],
        "subtitles": merged_subs[:20],
        "qualities": (picked.get("qualities") or []) + extra_qualities,
    }
    if intro:
        out["intro"] = intro
    if outro:
        out["outro"] = outro
    answer(out)


def main():
    args = sys.argv[1:]
    if not args:
        fail("failed", "No command given.")

    opts = load_options()
    cmd = args[0]

    if cmd == "rows":
        cmd_rows(opts)
    elif cmd == "movies":
        cmd_list("movie", args[1] if len(args) > 1 else "", opts)
    elif cmd == "shows":
        cmd_list("show", args[1] if len(args) > 1 else "", opts)
    elif cmd == "movie":
        cmd_movie(args[1] if len(args) > 1 else "", opts)
    elif cmd == "show":
        cmd_show(args[1] if len(args) > 1 else "", opts)
    elif cmd == "search":
        cmd_search(args[1] if len(args) > 1 else "", args[2] if len(args) > 2 else "", opts)
    elif cmd == "stream" and len(args) >= 3 and args[1] in ("movie", "episode"):
        cmd_stream(args[1], args[2], opts)
    else:
        fail("failed", f"Unknown command: {' '.join(args)}")


if __name__ == "__main__":
    main()
