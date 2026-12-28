"""
Authentication and security management for Deemon Remote application.
"""
from flask_login import UserMixin
from werkzeug.security import check_password_hash


class User(UserMixin):
    """User class for Flask-Login"""
    def __init__(self, username):
        self.id = username


def load_user_from_config(user_id, cfg):
    """Load user from config by user_id"""
    for u in cfg.get("security", {}).get("users", []):
        if u.get("username") == user_id:
            return User(user_id)
    return None


def verify_user_credentials(username, password, cfg):
    """Verify username and password against config"""
    for u in cfg.get("security", {}).get("users", []):
        if u.get("username") == username:
            if check_password_hash(u.get("password_hash", ""), password):
                return u
    return None


def client_ip(request):
    """Get client IP address from request"""
    xff = request.headers.get("X-Forwarded-For", "")
    return (xff.split(",")[0].strip() if xff else request.remote_addr or "")


def check_ip_access(ip, cfg):
    """Check if IP is allowed or denied"""
    deny = set(cfg.get("security", {}).get("ip_denylist", []))
    allow = cfg.get("security", {}).get("ip_allowlist", [])
    
    if ip in deny:
        return False, "IP denied"
    
    if allow and ip not in allow:
        return False, "IP not in allowlist"
    
    return True, None