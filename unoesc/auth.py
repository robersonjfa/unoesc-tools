"""
Session handling for the UNOESC portal.

Credential resolution order:
  1. Environment variables UNOESC_USUARIO and UNOESC_SENHA (headless / CI)
  2. ~/.unoesc_config.json plus a macOS dialog (interactive use)

Session cookies are stored in ~/.unoesc_session.json (mode 600).
The password is never written to disk.

The config file keeps the key ``usuario`` so an existing file still loads.
"""
import json
import os
import subprocess
import sys
import requests
from requests import Session
from .errors import LoginFailed

BASE_URL = "https://acad.unoesc.edu.br/academico"
SESSION_FILE = os.path.expanduser("~/.unoesc_session.json")
CONFIG_FILE = os.path.expanduser("~/.unoesc_config.json")
_CONFIG_USERNAME_KEY = "usuario"


def _dialog(message, title="UNOESC", hidden=False):
    """Native macOS dialog. Unavailable in a headless environment."""
    hidden_clause = "with hidden answer" if hidden else ""
    script = (
        f'display dialog "{message}" default answer "" {hidden_clause} '
        f'with title "{title}" buttons {{"Cancel", "OK"}} default button "OK"'
    )
    result = subprocess.run(["osascript", "-e", script], capture_output=True, text=True)
    if result.returncode != 0:
        print("Cancelled.")
        sys.exit(0)
    return result.stdout.strip().split("text returned:")[-1]


def _load_config():
    if not os.path.exists(CONFIG_FILE):
        return {}
    with open(CONFIG_FILE) as handle:
        return json.load(handle)


def _save_config(config):
    with open(CONFIG_FILE, "w") as handle:
        json.dump(config, handle)
    os.chmod(CONFIG_FILE, 0o600)


def _get_username():
    if os.environ.get("UNOESC_USUARIO"):
        return os.environ["UNOESC_USUARIO"]
    config = _load_config()
    if _CONFIG_USERNAME_KEY not in config:
        if sys.platform != "darwin":
            raise RuntimeError(
                "Set the UNOESC_USUARIO environment variable to your code or CPF."
            )
        username = _dialog("UNOESC code or CPF:", title="UNOESC - Identification")
        config[_CONFIG_USERNAME_KEY] = username.strip()
        _save_config(config)
        print(f"Code saved: {config[_CONFIG_USERNAME_KEY]}")
    return config[_CONFIG_USERNAME_KEY]


def _get_password():
    if os.environ.get("UNOESC_SENHA"):
        return os.environ["UNOESC_SENHA"]
    if sys.platform != "darwin":
        raise RuntimeError(
            "Set the UNOESC_SENHA environment variable to your password."
        )
    return _dialog("UNOESC password:", title="UNOESC - Login", hidden=True)


def _save_session(cookies):
    with open(SESSION_FILE, "w") as handle:
        json.dump(cookies, handle)
    os.chmod(SESSION_FILE, 0o600)


def _load_session():
    if not os.path.exists(SESSION_FILE):
        return None
    with open(SESSION_FILE) as handle:
        return json.load(handle)


def new_session(cookies: dict | None = None) -> Session:
    session = requests.Session()
    session.headers.update({"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)"})
    if cookies:
        requests.utils.add_dict_to_cookiejar(session.cookies, cookies)
    return session


def _session_valid(session):
    try:
        resp = session.get(
            f"{BASE_URL}/portal/modules/prof/aulaOnlineMoodlerooms.jspa?t=1",
            allow_redirects=False,
        )
        return resp.status_code == 200
    except Exception:
        return False


def _do_login():
    username = _get_username()
    password = _get_password()
    session = new_session()
    session.get(BASE_URL)
    resp = session.post(
        f"{BASE_URL}/j_security_check",
        data={"j_username": username, "j_password": password, "acessar": "Entrar"},
        allow_redirects=True,
    )
    if "j_security_check" in resp.url or "login" in resp.url.lower():
        if not os.environ.get("UNOESC_USUARIO"):
            config = _load_config()
            config.pop(_CONFIG_USERNAME_KEY, None)
            _save_config(config)
        if sys.platform == "darwin" and not os.environ.get("UNOESC_SENHA"):
            print("Incorrect credentials. Try again.")
            return _do_login()
        raise LoginFailed("Login failed. Check UNOESC_USUARIO and UNOESC_SENHA.")
    _save_session(requests.utils.dict_from_cookiejar(session.cookies))
    print("Login succeeded.")
    return session


def open_session() -> Session:
    """Return an authenticated HTTP session for the UNOESC portal.

    Reuses saved cookies while the session is still valid.
    On macOS, asks for the code or CPF once and for the password whenever
    the session expires. Headless runs read UNOESC_USUARIO and UNOESC_SENHA.

    Returns:
        Authenticated ``requests.Session``, valid for the portal and Moodle.
    """
    cookies = _load_session()
    if cookies:
        session = new_session(cookies)
        if _session_valid(session):
            print("Reused an active session.")
            return session
    print("Session expired. Logging in...")
    return _do_login()
