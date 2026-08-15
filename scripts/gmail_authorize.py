"""One-time (or re-run-when-expired) Gmail OAuth bootstrap.

Starts a local server and prints the Google consent URL. A human still has
to complete the actual sign-in/consent in a browser - this script only
captures the resulting authorization code and exchanges it for a token,
saved read-only-scoped to gmail_token.json (gitignored).
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from google_auth_oauthlib.flow import InstalledAppFlow

from gs_pms.gmail_client import CLIENT_SECRET_PATH, SCOPES, TOKEN_PATH

flow = InstalledAppFlow.from_client_secrets_file(str(CLIENT_SECRET_PATH), SCOPES)
credentials = flow.run_local_server(port=0, open_browser=False)

TOKEN_PATH.write_text(credentials.to_json())
print(f"Saved {TOKEN_PATH}")
