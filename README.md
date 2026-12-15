# LOCK IN desktop companion

This Python process watches for a timer started in the [LA Hacks web app](https://github.com/evantofu/LockIn). During a session it sends a reference photo, webcam frames, screenshots and task context to Gemini. It stores notes and alert counts in Firestore. Use a private test desktop with no sensitive content.

## Installation

Use a trusted desktop with camera, screen capture, speech and GUI support. The Firebase Admin credential has privileged access. Keep it on your own development machine.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

Enable email/password sign-in and Firestore in the web app's Firebase test project. Put its service account file in `creds.json` and save your own reference photo as `calibration.jpg` in the repository root. Use the lowercase filename on case-sensitive systems. Set these variables in a local `.env` file.

```dotenv
FIREBASE_WEB_API_KEY=your-firebase-web-api-key
GENAI_API_KEY=your-gemini-api-key
GEMINI_MODEL=your-available-multimodal-model
```

## Run a session

1. Create a test account in the web app. Remove any password fields from older profiles and reset affected credentials.
2. Run `python main.py` and sign in with that account. Firebase verifies the credentials. The verified token identifies the user document.
3. Wait for **Ready** before starting a timer. The first snapshot establishes the history length so existing sessions stay idle.
4. Check the dashboard for notes. Press **q** in the camera window between samples to stop monitoring the current timer. Ctrl+C exits the companion.

The companion processes timers sequentially. Each feedback transaction finds the session by its ISO start timestamp and appends a timestamp and message to its notes. This shared array is intended for short demos. Long histories can outgrow a Firestore document.

Model feedback is experimental. Alerts use speech and dialogs and leave open windows alone.
