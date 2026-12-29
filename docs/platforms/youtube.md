# Connect YouTube

PostPilot 360 uploads to YouTube with the official **YouTube Data API v3** and reads numbers with the **YouTube Analytics API**. It uses your own Google Cloud project, so the upload quota and the approval status belong to you.

Time needed: about 15 minutes, plus Google's audit if you want public uploads (see step 6).

## What you need

- A Google account that owns (or manages) the YouTube channel.
- A browser on the same computer where PostPilot 360 runs.

## Step 1. Create a Google Cloud project

1. Open the [Google Cloud console](https://console.cloud.google.com/).
2. Top bar, project picker, **New project**. Give it a name such as `postpilot360-yourbrand`.
3. Make sure the new project is selected before you go on.

## Step 2. Turn on the two APIs

1. Go to **APIs & Services > Library**.
2. Search for **YouTube Data API v3** and click **Enable**.
3. Search for **YouTube Analytics API** and click **Enable**.

## Step 3. Set up the consent screen

1. Go to **APIs & Services > OAuth consent screen** (newer consoles call it **Google Auth Platform > Branding / Audience**).
2. User type: **External**.
3. Fill in the app name, your support email and developer email.
4. Under **Audience**, add your own Google account (and anyone else who will connect) as a **Test user**. While the app is in "Testing", only test users can sign in, and Google may ask them to sign in again after 7 days. Publishing the app to "In production" removes the 7-day limit; Google may ask for verification because the YouTube scopes are sensitive.

## Step 4. Create the OAuth client

1. Go to **APIs & Services > Credentials > Create credentials > OAuth client ID**.
2. Application type: **Desktop app**. Name it anything.
3. Click **Download JSON**. This is your `client_secret_....json` file. Treat it like a password.

## Step 5. Connect PostPilot 360

```bash
postpilot connect youtube --client-secret ~/Downloads/client_secret_XXXX.json
```

What happens:

1. Your browser opens Google's sign-in page. Pick the account that owns the channel and allow access.
2. PostPilot 360 keeps the **refresh token** and the client details in your OS keychain (macOS Keychain, Windows Credential Manager or Linux Secret Service). Nothing is written to a config file.
3. You can now delete the downloaded JSON file. PostPilot 360 no longer needs it.

Permissions (scopes) it asks for:

| Scope | Why |
|---|---|
| `youtube.upload` | Upload videos and set thumbnails |
| `youtube.readonly` | Read your channel and video details |
| `yt-analytics.readonly` | Read views, watch time, likes and comments |
| `youtube.force-ssl` | Only if you run `--enable-playlists` or `--enable-comments`. Needed to add videos to playlists and to reply to comments (`comments.insert`) |

## Step 6. The audit: why your first uploads are private

This is the most important limit to understand.

Google locks every video uploaded through an **unverified API project created after 28 July 2020** to **private**. That is Google's rule ([YouTube Help](https://support.google.com/youtube/answer/7300965)), not a PostPilot 360 setting. To lift it, your project has to pass the **YouTube API Services audit**:

1. Fill in the [YouTube API Services audit and quota extension form](https://support.google.com/youtube/contact/yt_api_form).
2. Explain the use: "Internal tool that uploads our own company's videos to our own channel after a human approves each one."
3. Google reviews the project against the YouTube API Services Terms. It can take a few weeks.

Until then, PostPilot 360 still uploads. You make the video public by hand in YouTube Studio. If YouTube returns a different privacy than you asked for, PostPilot 360 says so in the publish result.

## What PostPilot 360 sends

- **Title**: up to 100 characters, no `<` or `>`.
- **Description**: up to 5,000 characters, no `<` or `>`. Lines starting with `00:00` timestamps become chapters.
- **Tags**: up to 500 characters in total. YouTube counts the commas between tags, and a tag with a space counts as if it had quotes around it. PostPilot 360 checks this the same way before upload.
- **Category**: defaults to 28 (Science & Technology).
- **Privacy**: public, unlisted or private.
- **Scheduling**: set `schedule_at` and privacy `private`. YouTube makes it public at that time. A scheduled video must be uploaded as private; PostPilot 360 refuses the draft otherwise.
- **Made for kids** and **altered or synthetic content** disclosure flags.
- **Thumbnail** (JPG or PNG, up to 50 MB; 2 MB for the Movies category) and **playlist**, after the upload. If either fails, the video stays up and the result tells you what went wrong.

## How big a file can it upload?

Up to **256 GB** and **12 hours**. The upload is **resumable**: the file is sent in 32 MB pieces, read from disk one piece at a time. If the network drops, PostPilot 360 waits (with growing gaps between tries), asks YouTube how much it already has, and carries on from there instead of starting again.

## Quota

Uploads use a separate "Video Uploads" quota on your project. Google's reference page currently lists a default of 100 uploads per day per project. Check yours in the console under **APIs & Services > YouTube Data API v3 > Quotas**.

## Analytics

`postpilot analytics` reads channel totals for the last N days: views, estimated minutes watched, likes, comments, subscribers gained and shares. Numbers usually lag by a day or two.

## Troubleshooting

- **"Google did not return a refresh token"**: open [your Google account permissions](https://myaccount.google.com/permissions), remove the app, then connect again.
- **"access_denied" or "app not verified"**: add your account as a test user (step 3).
- **Uploads always private**: see step 6.
- **"Adding to a playlist needs the youtube.force-ssl scope"**: run `postpilot connect youtube --enable-playlists`.
- **"Replying on YouTube needs the youtube.force-ssl scope"**: run `postpilot connect youtube --enable-comments`. Reading comments only needs the default scopes.

## Official sources

- [Videos: insert](https://developers.google.com/youtube/v3/docs/videos/insert) (quota, 256 GB limit)
- [YouTube Help: API Services audit](https://support.google.com/youtube/answer/7300965) (videos from unverified API projects are locked to private until the audit passes)
- [Videos resource](https://developers.google.com/youtube/v3/docs/videos) (title, description, tags, publishAt, containsSyntheticMedia)
- [Thumbnails: set](https://developers.google.com/youtube/v3/docs/thumbnails/set)
- [Resumable uploads](https://developers.google.com/youtube/v3/guides/using_resumable_upload_protocol)
- [OAuth 2.0 for desktop apps](https://developers.google.com/identity/protocols/oauth2/native-app)
- [YouTube Analytics reports.query](https://developers.google.com/youtube/analytics/reference/reports/query)
- [YouTube API Services audit form](https://support.google.com/youtube/contact/yt_api_form)
