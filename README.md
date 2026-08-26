# ClipScribe backend

Private FastAPI backend for ClipScribe. Render installs Docker, Python, yt-dlp,
and FFmpeg remotely; nothing needs to be installed on your phone or computer.

## Deploy from a phone

1. Extract `clipscribe-backend.zip` on your phone.
2. In GitHub, create a new **public** repository named `clipscribe-backend`.
3. Choose **Add file → Upload files** and upload the five extracted files.
   Upload `.dockerignore` too if your phone's file picker shows hidden files.
4. Open Render, choose **New → Web Service**, connect GitHub, and select the repo.
5. Set **Language/Runtime** to `Docker` and **Instance type** to `Free`.
6. Add these Render environment variables:
   - `API_KEY`: a long random private value (at least 32 characters)
   - `PUBLIC_URL`: initially leave this out
7. Deploy. When Render gives you an address such as
   `https://clipscribe-backend.onrender.com`, add it as `PUBLIC_URL` and redeploy.
8. Test `https://YOUR-ADDRESS.onrender.com/health`; it should return `{"ok":true}`.
9. Send ChatGPT the Render address. Do **not** send the API key in a normal
   message; add it directly to the ClipScribe Site settings when instructed.

## Notes

- The API accepts only HTTPS YouTube URLs.
- Generated files are temporary and deleted after delivery or expiry.
- Keep the Render URL and API key private. This backend is meant for personal use.
- Download only videos you own or have permission to download.
