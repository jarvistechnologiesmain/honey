import json, os, re, tempfile, urllib.request
from pathlib import Path
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

GH_TOKEN = os.environ["GH_TOKEN"]
REPO = os.environ["REPO"]
ISSUE_NUMBER = os.environ["ISSUE_NUMBER"]
TOKEN_JSON = os.environ["YOUTUBE_TOKEN_JSON"]
PRIVACY_STATUS = os.environ.get("PRIVACY_STATUS", "unlisted")

HEADERS = {
    "Authorization": f"Bearer {GH_TOKEN}",
    "Accept": "application/vnd.github+json",
}

def gh_api(method: str, path: str, payload: dict | None = None):
    req = urllib.request.Request(
        f"https://api.github.com/repos/{REPO}{path}",
        data=json.dumps(payload).encode() if payload else None,
        headers={**HEADERS, "Content-Type": "application/json"},
        method=method,
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode())

issue = gh_api("GET", f"/issues/{ISSUE_NUMBER}")
body = issue.get("body") or ""
m = re.search(r"\{.*\}", body, re.S)
meta = json.loads(m.group(0)) if m else {}

video_url = meta.get("video_url")
title = (meta.get("title") or issue["title"].replace("[PREVIEW]", "").strip())[:100]
duration_sec = meta.get("duration_sec", "")
assert video_url, f"No video_url found in Issue #{ISSUE_NUMBER}"

with tempfile.TemporaryDirectory() as tmp:
    mp4_path = Path(tmp) / "short.mp4"
    req = urllib.request.Request(video_url, headers={"Authorization": f"Bearer {GH_TOKEN}"})
    with urllib.request.urlopen(req, timeout=180) as r:
        mp4_path.write_bytes(r.read())

    creds = Credentials.from_authorized_user_info(
        json.loads(TOKEN_JSON),
        scopes=["https://www.googleapis.com/auth/youtube.upload"],
    )
    youtube = build("youtube", "v3", credentials=creds)
    body_yt = {
        "snippet": {
            "title": title,
            "description": f"{title}\nDuration: {duration_sec}s\n#Shorts"[:4900],
            "tags": ["Shorts"],
            "categoryId": "22",
        },
        "status": {"privacyStatus": PRIVACY_STATUS, "selfDeclaredMadeForKids": False},
    }
    media = MediaFileUpload(str(mp4_path), mimetype="video/mp4", resumable=True)
    upload_req = youtube.videos().insert(part="snippet,status", body=body_yt, media_body=media)
    resp = None
    while resp is None:
        _, resp = upload_req.next_chunk()
    vid_id = resp["id"]

gh_api("POST", f"/issues/{ISSUE_NUMBER}/comments", {"body": f"Uploaded to YouTube: https://youtube.com/shorts/{vid_id}"})
labels = [l["name"] for l in issue.get("labels", []) if l["name"] != "status:approved"] + ["status:uploaded"]
gh_api("PATCH", f"/issues/{ISSUE_NUMBER}", {"labels": labels})
print("Uploaded:", vid_id)
