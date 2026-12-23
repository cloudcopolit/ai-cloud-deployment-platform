"""The cookie of a session; what it stands for is in app.modules.auth.sessions."""

ACCESS_COOKIE = "access_token"
# sent by pages that refresh themselves: this request does not keep a session alive
BACKGROUND_HEADER = "X-Background"
