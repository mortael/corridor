# Module: api
# Handles login and HTTP requests to corridordigital.com
# Login uses /v2/account/login JWT endpoint (no reCAPTCHA/Firebase needed).
#
# The JWT is cached in a Kodi Home-window property (memory only, never written
# to settings: settings caching is unreliable on CoreELEC/embedded Kodi). It is
# reused until shortly before its own `exp`, and dropped if the credentials
# change or the server answers 401.

import base64
import hashlib
import json
import time
import uuid

import requests
import xbmcgui

from resources.lib import kodi
from resources.lib import constants
from resources.lib.constants import LOGIN_URL, DEVICE_ID_SETTING, \
    WATCH_HISTORY_URL, VIDEO_REPORT_URL, BASE_HEADERS, UA, ORIGIN

TOKEN_MARGIN_SECS = 300

# Per-process state (each plugin invocation is a fresh interpreter)
_login_failed = False
_notified = False


# ---------------------------------------------------------------- token cache

def _home():
    return xbmcgui.Window(10000)


def _jwt_exp(token):
    try:
        payload = token.split('.')[1]
        payload += '=' * (-len(payload) % 4)
        return int(json.loads(base64.urlsafe_b64decode(payload)).get('exp', 0))
    except Exception:
        return 0


def _cred_fingerprint(email, password):
    return hashlib.sha256('{0}\0{1}'.format(email, password).encode('utf-8')).hexdigest()


def _cached_token(fingerprint):
    home = _home()
    token = home.getProperty(constants.TOKEN_PROP)
    if (token and home.getProperty(constants.TOKEN_CRED_PROP) == fingerprint
            and _jwt_exp(token) - time.time() > TOKEN_MARGIN_SECS):
        return token
    return None


def invalidate_token():
    home = _home()
    home.clearProperty(constants.TOKEN_PROP)
    home.clearProperty(constants.TOKEN_CRED_PROP)


def _notify_once(msg):
    global _notified
    if not _notified:
        _notified = True
        kodi.notify(msg)


def get_token():
    """
    Return a valid JWT, or None when not logged in / login failed.
    Reuses the in-memory cached token when it is still valid.
    A failed login notifies the user once and is not retried in this run.
    """
    global _login_failed
    email = kodi.get_setting('email')
    password = kodi.get_setting('password')
    if not email:
        return None
    if not password:
        _notify_once('Login failed: no password set in addon settings')
        return None
    if _login_failed:
        return None

    fingerprint = _cred_fingerprint(email, password)
    token = _cached_token(fingerprint)
    if token:
        return token

    token, reason = _login(email, password)
    if token:
        home = _home()
        if _jwt_exp(token):
            home.setProperty(constants.TOKEN_PROP, token)
            home.setProperty(constants.TOKEN_CRED_PROP, fingerprint)
        return token

    _login_failed = reason == 'credentials'
    if reason == 'credentials':
        _notify_once('Login failed: check email and password in addon settings')
    else:
        _notify_once('Login failed: could not reach corridordigital.com')
    return None


def _get_device_id():
    device_id = kodi.get_setting(DEVICE_ID_SETTING)
    if not device_id:
        device_id = str(uuid.uuid4())
        kodi.set_setting(DEVICE_ID_SETTING, device_id)
    return device_id


def _login(email, password):
    """Return (token, None) or (None, reason) with reason 'credentials' or 'network'."""
    payload = {
        'email': email,
        'password': password,
        'device': {
            'deviceIdentifier': _get_device_id(),
            'isActive': True,
            'platform': 'web',
            'model': 'Windows Chrome',
        }
    }
    headers = dict(BASE_HEADERS)
    headers['Content-Type'] = 'application/json'

    try:
        r = requests.post(LOGIN_URL, json=payload, headers=headers, timeout=30)
    except Exception as e:
        kodi.log('Login exception: ' + str(e), level=4)
        return None, 'network'

    if r.status_code != 200:
        kodi.log('Login failed: HTTP {0} - {1}'.format(r.status_code, r.text[:200]))
        return None, ('credentials' if r.status_code in (400, 401, 403) else 'network')
    try:
        token = r.json().get('token')
    except Exception:
        token = None
    if token:
        kodi.log('Login successful')
        return token, None
    kodi.log('Login: no token in response')
    return None, 'network'


def login():
    """Compatibility wrapper: log in (ignoring the cache) and return the token or None."""
    token, _ = _login(kodi.get_setting('email'), kodi.get_setting('password'))
    return token


# ------------------------------------------------------------------ requests

def _auth_headers(token, extra=None):
    headers = dict(BASE_HEADERS)
    if extra:
        headers.update(extra)
    if token:
        headers['Authorization'] = 'bearer ' + token
    return headers


def get_json(url, token=None, extra_headers=None, timeout=30):
    """
    GET a JSON document. On 401 with a token, drop the cached token, log in
    again and retry once. Raises requests exceptions on other HTTP errors.
    """
    r = requests.get(url, headers=_auth_headers(token, extra_headers), timeout=timeout)
    if r.status_code == 401 and token:
        kodi.log('401 from {0}: refreshing token'.format(url.split('?')[0]))
        cached = _cached_token(_cred_fingerprint(
            kodi.get_setting('email'), kodi.get_setting('password')))
        if cached and cached != token:
            token = cached
        else:
            invalidate_token()
            token = get_token()
        r = requests.get(url, headers=_auth_headers(token, extra_headers), timeout=timeout)
    r.raise_for_status()
    return r.json()


def get_watch_history(token):
    """
    Fetch full watch history.
    Returns dict keyed by str(mediaId): {percentage, startTimeMs, position}
    """
    if not token:
        return {}
    try:
        history = {str(item['mediaId']): item for item in get_json(WATCH_HISTORY_URL, token, timeout=15)}
        kodi.log('Watch history: {0} entries'.format(len(history)))
        return history
    except Exception as e:
        kodi.log('get_watch_history error: ' + str(e), level=4)
        return {}


def get_video_info(video_id, token):
    """Video record (dashUrl, widevineUrl, hlsUrl, subtitles, uid, videoId, startTimeMs)."""
    extra = {'device-identifier': _get_device_id()}
    return get_json(constants.VIDEO_URL.format(video_id=video_id), token, extra_headers=extra)


def report_progress(token, uid, video_id, current_ms, total_ms, duration_watched_ms, retries=0):
    """
    POST playback progress (all values in milliseconds). Returns True on success.
    Failed attempts are retried `retries` times; the periodic reports use 0
    because the next tick resends anyway, the final report uses more.
    """
    if not token:
        return False
    url = VIDEO_REPORT_URL.format(uid=uid, video_id=video_id)
    payload = {
        'currentTime': int(current_ms),
        'totalTime': int(total_ms),
        'durationWatched': int(duration_watched_ms),
    }
    headers = _auth_headers(token, {'Content-Type': 'application/json'})

    for attempt in range(retries + 1):
        try:
            r = requests.post(url, json=payload, headers=headers, timeout=10)
            kodi.log('Progress report {0}ms/{1}ms -> HTTP {2}'.format(
                int(current_ms), int(total_ms), r.status_code))
            if r.status_code == 401:
                # Token expired mid-playback: log in again, keep using the new one
                invalidate_token()
                new_token = get_token()
                if new_token:
                    token = new_token
                    headers = _auth_headers(token, {'Content-Type': 'application/json'})
                    r = requests.post(url, json=payload, headers=headers, timeout=10)
            if r.status_code < 400:
                return True
            if r.status_code < 500 and r.status_code != 401:
                return False  # client error: retrying won't help
        except Exception as e:
            kodi.log('report_progress error: ' + str(e), level=4)
        if attempt < retries:
            time.sleep(1 + attempt)
    return False
