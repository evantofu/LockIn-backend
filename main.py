import datetime
import getpass
import json
import os
import queue
import time
from urllib.error import URLError
from urllib.request import Request, urlopen

import cv2
import pyautogui
import pyttsx3
from PIL import Image
from dotenv import load_dotenv
from firebase_admin import auth, credentials, firestore, initialize_app
from google import genai
from google.genai import types


def login():
    email = input("Email: ").strip()
    password = getpass.getpass("Password: ")
    endpoint = "https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword"
    payload = json.dumps({
        "email": email, "password": password, "returnSecureToken": True
    }).encode()
    request = Request(
        endpoint + "?key=" + os.environ["FIREBASE_WEB_API_KEY"],
        data=payload,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urlopen(request, timeout=15) as response:
            token = json.load(response)["idToken"]
        return auth.verify_id_token(token, check_revoked=True)["uid"]
    except (URLError, TimeoutError, KeyError, ValueError, auth.InvalidIdTokenError):
        raise SystemExit("Sign-in failed. Check the account and Firebase project.") from None


@firestore.transactional
def append_feedback(transaction, ref, timestamp, assessment):
    # The browser may have appended another session during the model call.
    data = ref.get(transaction=transaction).to_dict() or {}
    sessions = data.get("sessions", [])
    for session in reversed(sessions):
        if session["timestamp"] != timestamp:
            continue
        for flag, field in (("improper_posture", "postureAlerts"), ("stress", "emotionAlerts")):
            if assessment.get(flag):
                session[field] = session.get(field, 0) + 1
        session.setdefault("notes", []).extend([
            datetime.datetime.now().isoformat(timespec="seconds"),
            assessment["all_notes"],
        ])
        transaction.update(ref, {"sessions": sessions})
        return


def assess(client, images, instruction, flags):
    response = client.models.generate_content(
        model=os.getenv("GEMINI_MODEL", "gemini-2.0-flash"),
        contents=[*images, instruction],
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema={
                "type": "OBJECT",
                "properties": {
                    **{key: {"type": "BOOLEAN"} for key in flags},
                    "all_notes": {"type": "STRING"},
                },
                "required": [*flags, "all_notes"],
            },
        ),
    )
    return json.loads(response.text)


def monitor(db, ref, session, client, engine, calibration):
    started = datetime.datetime.fromisoformat(session["timestamp"].replace("Z", "+00:00"))
    deadline = started.timestamp() + session["duration"]
    if time.time() >= deadline:
        return

    cap = cv2.VideoCapture(0)
    previous = ""
    next_sample = 0
    try:
        if not cap.isOpened():
            print("Camera unavailable.")
            return
        while time.time() < deadline:
            ok, frame = cap.read()
            if not ok:
                break
            cv2.imshow("LOCK IN", frame)
            if cv2.waitKey(5) & 0xFF == ord("q"):
                break
            if time.monotonic() < next_sample:
                continue
            next_sample = time.monotonic() + 10
            posture = assess(
                client, [calibration, Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))],
                "Compare the current frame with the first reference image. "
                "Flag a posture change or visible tension only when clear. "
                "Give a short observation without diagnosing anything. Previous note: " + previous,
                ["improper_posture", "stress"],
            )
            previous = posture["all_notes"]
            append_feedback(db.transaction(), ref, session["timestamp"], posture)
            if time.time() >= deadline:
                break
            focus = assess(
                client, [pyautogui.screenshot()],
                "Does the screen match this task? Provide one short note. Task: " + session["task"],
                ["on_task"],
            )
            append_feedback(db.transaction(), ref, session["timestamp"], focus)
            alerts = []
            if posture["improper_posture"]:
                alerts.append("Check your posture.")
            if posture["stress"]:
                alerts.append("Consider a short break.")
            if not focus["on_task"]:
                alerts.append("Check your focus task.")
            if alerts:
                message = " ".join(alerts)
                engine.say(message)
                engine.runAndWait()
                pyautogui.alert(text=message, title="LOCK IN")
    finally:
        cap.release()
        cv2.destroyAllWindows()


def main():
    load_dotenv()
    initialize_app(credentials.Certificate("creds.json"))
    uid = login()
    db = firestore.client()
    ref = db.collection("users").document(uid)
    client = genai.Client(api_key=os.environ["GENAI_API_KEY"])
    engine = pyttsx3.init()
    engine.setProperty("rate", 150)
    calibration = Image.open("calibration.jpg").convert("RGB")
    pending = queue.Queue()
    count = None

    def on_snapshot(documents, changes, read_time):
        nonlocal count
        if not documents or not documents[0].exists:
            print("Missing user profile. Sign up in the web app first.")
            return
        sessions = documents[0].to_dict().get("sessions", [])
        # Firestore delivers existing history before new writes.
        if count is None:
            print("Ready. Start a timer in the web app.")
        else:
            for session in sessions[count:]:
                pending.put(session)
        count = len(sessions)

    watch = ref.on_snapshot(on_snapshot)
    try:
        while True:
            session = pending.get()
            monitor(db, ref, session, client, engine, calibration)
    except KeyboardInterrupt:
        pass
    finally:
        watch.unsubscribe()


if __name__ == "__main__":
    main()
