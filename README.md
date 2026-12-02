# Arnex Video Downloader — Render deployment

## Deploy on Render (free)
1. Create a GitHub repository and upload these four files: `app.py`, `requirements.txt`, `Dockerfile`, `.gitignore`.
2. In Render, choose **New → Web Service** and connect the repository.
3. Select **Docker** as the runtime/environment and choose the **Free** instance type.
4. Leave Dockerfile path as `./Dockerfile`; no build command is needed.
5. Set the health check path to `/health` (optional), then click **Deploy Web Service**.
6. Open the `https://YOUR-SERVICE.onrender.com` URL after the deploy succeeds.

## Notes
- The Docker image installs FFmpeg and Python dependencies.
- The service uses a unique temporary folder per request and deletes it after the response closes.
- Upload limit for local video-to-MP3 conversion: 250 MB.
- Render Free services sleep after 15 minutes without traffic, can take about a minute to wake, and have ephemeral storage. Do not use this free setup for guaranteed production availability.
- Use this downloader only for videos you own or are authorized to download. Platform terms and copyright restrictions still apply.
- The free instance has limited CPU/RAM; large downloads/conversions may fail or time out.
