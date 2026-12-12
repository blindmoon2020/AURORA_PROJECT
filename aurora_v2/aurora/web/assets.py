"""Same-origin page scripts, served as files so the CSP can forbid inline script.

The pages used to carry their JavaScript inside the HTML. That looked self-contained and
was quietly broken: the security headers set `default-src 'none'` with no `script-src`, so
the browser blocked every inline handler. On the login page the visible result was a form
that fell back to a native GET submit and put the password in the URL. Serving the same
strings from `/static/*.js` keeps the pages dependency-free while letting the policy name
`'self'` and nothing else.

The strings stay in the page modules (one place per page); this module only maps URLs to them.
"""
from __future__ import annotations

from typing import Dict

from aurora.web import login, mobile, portal

SCRIPTS: Dict[str, str] = {
    "/static/login.js": login.SCRIPT,
    "/static/portal.js": portal.SCRIPT,
    "/static/mobile.js": mobile.INSTALL_SCRIPT,
}
