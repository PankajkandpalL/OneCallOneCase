# One Call, One Case

Report several civic issues on one street and track them together.

## Reviewer quick start

From the repository folder with Docker running:

```sh
docker compose up --build
```

Open [the resident app](http://localhost:3000) and [the ward dashboard](http://localhost:3000/ward). The app starts without a `.env` file.

To test without credentials, choose **Try a sample**, then **Apply to report**. Clarify the gate, review the draft, confirm the declaration, and submit. The ward dashboard shows the linked work orders. Update an order, then open **Check my report** on the resident page to see the change.

## Live ElevenLabs voice

On a demo host, set `ELEVENLABS_API_KEY` in the server environment or in a local `.env` file created from `.env.example`. Run the same Compose command. Compose passes the key to FastAPI at runtime. The browser never receives it.

Open the resident app, choose **Speak**, allow the microphone, then choose **Stop recording** after speaking. ElevenLabs transcribes the recording and reads back the app’s reply. A reviewer opening a fresh clone can use typed reporting. For live ElevenLabs voice, give reviewers the HTTPS URL of a running demo with the key configured on its server. Keep the key out of the public repository and the Docker image.
