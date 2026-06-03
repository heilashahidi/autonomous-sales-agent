# Deploy — GCP Cloud Run

The voice demo deploys as a Docker container to **Google Cloud Run**. This
matches the PRD's stack (GCP + Docker) and gives the two things a browser mic
demo needs for free: an **HTTPS** URL (`getUserMedia` refuses HTTP) and native
**WebSocket** support (the `/voice` socket).

The container is defined by the repo-root `Dockerfile`. Cloud Run builds it for
you from source — no local `docker build`/`push` required.

## One-time setup

```bash
# Install the CLI if needed: https://cloud.google.com/sdk/docs/install
gcloud auth login
gcloud config set project YOUR_PROJECT_ID

# Enable the services Cloud Run + source builds + secrets need.
gcloud services enable \
  run.googleapis.com \
  cloudbuild.googleapis.com \
  secretmanager.googleapis.com
```

## Store the API keys as secrets

Keep keys out of the image and out of git. Cloud Run mounts them as env vars at
runtime.

```bash
# Reads the values from your local .env without echoing them to the shell.
set -a; source .env; set +a
printf '%s' "$OPENAI_API_KEY"     | gcloud secrets create OPENAI_API_KEY     --data-file=-
printf '%s' "$ELEVENLABS_API_KEY" | gcloud secrets create ELEVENLABS_API_KEY --data-file=-
```

To rotate later: `gcloud secrets versions add OPENAI_API_KEY --data-file=-`.

## Deploy

```bash
gcloud run deploy nerdy-voice-agent \
  --source . \
  --region us-central1 \
  --allow-unauthenticated \
  --max-instances 1 \
  --timeout 3600 \
  --set-secrets OPENAI_API_KEY=OPENAI_API_KEY:latest,ELEVENLABS_API_KEY=ELEVENLABS_API_KEY:latest \
  --set-env-vars VOICE_SILENCE_TIMEOUT=30
```

On success gcloud prints a `https://nerdy-voice-agent-….run.app` URL. Open it in
Chrome, click Start, talk.

### Why these flags

- `--source .` — Cloud Build builds the `Dockerfile` and pushes the image; no
  local Docker step.
- `--allow-unauthenticated` — public demo link (anyone with the URL). Drop this
  for a private deploy.
- `--max-instances 1` — the voice session holds state **in memory on one
  instance**. Capping at 1 instance keeps every request on the same process, so
  there's no cross-instance session loss. This is the documented single-session
  limit (see TODOS: "multi-session concurrency hardening"); fine for the demo,
  must change before real traffic.
- `--timeout 3600` — Cloud Run's max request timeout (60 min). A WebSocket is one
  long-lived request, so the default 5-min timeout would drop calls mid-session.
- `--set-secrets` — mounts the Secret Manager values as `OPENAI_API_KEY` /
  `ELEVENLABS_API_KEY` env vars.
- `--set-env-vars VOICE_SILENCE_TIMEOUT=30` — matches the local demo (don't
  re-prompt too fast on a deliberate pause).

## Notes & gotchas

- **Cold starts.** With `--max-instances 1` and the default `--min-instances 0`,
  the first request after idle pays a few-seconds cold start. For a live grading
  session add `--min-instances 1` to keep one warm (small standing cost).
- **VAD tuning is client-side.** The `web/app.js` VAD constants are hand-tuned
  for one mic/room and ship in the browser bundle unchanged — re-tune there, not
  in the deploy, if a grader's hardware behaves differently.
- **Scaling past the demo.** Lifting `--max-instances` requires session affinity
  (`--session-affinity`) plus the async/cancellation work in TODOS, and ideally
  the WebRTC transport swap for robust barge-in over real networks.
