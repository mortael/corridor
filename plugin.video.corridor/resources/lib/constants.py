# All API endpoints discovered from HAR capture 2026-03-31

# Login endpoint
LOGIN_URL = 'https://user.corridordigital.com/v2/account/login?platform=web'

# Content endpoints
CONTENT_CACHE = 'https://content-cache.corridordigital.com'
CONTENT = 'https://content.corridordigital.com'

# Pages API
HOME_PAGE = CONTENT_CACHE + '/pages/v1/home?pageRowSize=50'
SHOWS_PAGE = CONTENT_CACHE + '/pages/v1/shows?pageRowSize=50'

# Season/channel API
SEASON_URL = CONTENT_CACHE + '/channels/v16/season/'

# Video info endpoint
VIDEO_URL = CONTENT + '/v5/video/{video_id}?platform=Web'

# Watch history: GET returns [{mediaId, percentage, startTimeMs, position}, ...]
WATCH_HISTORY_URL = 'https://user.corridordigital.com/v1/watchHistory'

# Video progress report: POST {currentTime, totalTime, durationWatched} (all ms)
# uid = video UUID from video info, video_id = numeric ID
VIDEO_REPORT_URL = 'https://user.corridordigital.com/v1/videoReport/{uid}?platform=Web&videoId={video_id}'

# Device identifier (stored in settings)
DEVICE_ID_SETTING = 'device_id'

# Percentage >= this = mark as watched in Kodi
WATCHED_THRESHOLD = 90

# ---- Shared HTTP identity (the one place to update when the site changes) ----
UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/146.0.0.0 Safari/537.36'
ORIGIN = 'https://www.corridordigital.com'
BASE_HEADERS = {
    'User-Agent': UA,
    'Accept': 'application/json, text/plain, */*',
    'Origin': ORIGIN,
    'Referer': ORIGIN + '/',
    'x-platform': 'web',
}

# Widevine license server (requests are relayed through the local proxy)
KMS_BASE = 'https://kms.corridordigital.com'

# Row paging: the home page returns the first PAGE_ROW_SIZE items of each row,
# further pages come from ROW_URL (page numbers start at 1, page 1 is inline).
PAGE_ROW_SIZE = 50
MAX_ROW_PAGES = 10
ROW_URL = CONTENT_CACHE + '/pages/v1/row/{row_id}?page={page}&count={count}'

# In-memory token cache (Kodi Home window properties; lost when Kodi quits)
TOKEN_PROP = 'corridor.token'
TOKEN_CRED_PROP = 'corridor.cred'
