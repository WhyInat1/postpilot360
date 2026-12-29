# Connect X (Twitter)

PostPilot 360 posts to X with the official **X API v2**: chunked media upload, then `POST /2/tweets`. It signs in with **OAuth 2.0 + PKCE**, so it never sees your X password.

Time needed: about 15 minutes.

## Read this first: posting costs money

X does not offer free posting through its API any more. The current model is **pay-per-use**: you buy credits in the X Developer Console and each request is charged. At the time of writing X's pricing page lists a standard post at **$0.015**, and a post that contains a URL at **$0.20**. Prices change, so check the [pricing page](https://docs.x.com/x-api/getting-started/pricing) before you rely on it, and set a spending limit in the console.

## Step 1. Create a project and app

1. Sign in at the [X Developer Console](https://developer.x.com/) and accept the developer terms.
2. Create a **Project** and an **App** inside it.
3. Add credits (or a plan) so write requests are allowed.

## Step 2. Set up user authentication

In your app, open **User authentication settings > Set up**:

1. **App permissions**: **Read and write**.
2. **Type of app**:
   - **Native App** (public client): no client secret. Simplest for a local tool.
   - **Web App / Automated App** (confidential client): has a client secret. Also works.
3. **Callback URI / Redirect URL**: `http://127.0.0.1:8765/callback` (must match exactly).
4. **Website URL**: any page about your company.
5. Save. Copy the **OAuth 2.0 Client ID** (and the **Client Secret** if you chose a confidential client).

## Step 3. Connect PostPilot 360

```bash
postpilot connect x
```

PostPilot 360 asks for the Client ID and, optionally, the Client Secret (leave it empty for a Native App). Your browser opens X's consent page; after you approve, PostPilot 360 catches the reply on `127.0.0.1:8765`, checks the `state` value, and exchanges the code using the PKCE verifier. Tokens go to your OS keychain.

Scopes it asks for:

| Scope | Why |
|---|---|
| `tweet.read`, `tweet.write` | Create posts |
| `users.read` | Required alongside the tweet scopes |
| `media.write` | Upload images and video |
| `offline.access` | Get a refresh token so you don't have to sign in every two hours |

Access tokens last **two hours**. PostPilot 360 refreshes them automatically with the refresh token and saves the new refresh token X hands back (X rotates them).

## What PostPilot 360 checks and sends

- **Text**: 280 characters by default. Every link counts as 23 characters, as X counts them. Accounts with longer-post access can raise the limit per draft with `extra.max_chars`.
- **Video**: MP4 or MOV, up to **512 MB**, up to **140 seconds** (set `extra.long_video` if the account can post longer videos).
- **Images**: JPG, PNG, WEBP up to 5 MB; GIF up to 15 MB.
- **Text-only posts** work.
- Posts are public. The API has no scheduling, so PostPilot 360 does it: set `schedule_at` (with a timezone) on the draft, approve it, and `postpilot scheduler run` (every 5 minutes once you run `postpilot scheduler install`) publishes it at that time through the same approval gate. `postpilot queue publish` refuses it before then unless you add `--now`.

How the upload works: `POST /2/media/upload/initialize`, then the file is sent in 4 MB pieces (`/append`, one piece read from disk at a time, each retried with backoff), then `/finalize`. If X needs time to process a video, PostPilot 360 checks `STATUS` and waits as long as X's `check_after_secs` says, then posts with the `media_ids`.

## Analytics

`postpilot analytics` and `postpilot report360` read your own posts (`GET /2/users/{id}/tweets`): impressions, likes, replies, reposts and quotes, bookmarks, video views, and link clicks for posts under 30 days old. Replies and reposts are skipped. Reading posts depends on your X API plan and is billed per request; when the plan does not allow it, the report says so.

Comments: `postpilot comments fetch -p x --post <post id>` reads replies to your post from the last 7 days (recent search), and approved replies are posted with `reply.in_reply_to_tweet_id`. Each reply counts as a post for billing and limits.

## Troubleshooting

- **"Something went wrong" on the consent page**: the callback URL in the app settings does not match `http://127.0.0.1:8765/callback` exactly.
- **401 Unauthorized**: the token was revoked; run `postpilot connect x` again.
- **402 / 403 with a credits or plan message**: add credits or check the app's access level.
- **429 Too Many Requests**: PostPilot 360 waits and retries when X asks for a short wait. If X asks for a long wait, it stops and tells you when to try again.

## Official sources

- [Chunked media upload quickstart](https://docs.x.com/x-api/media/quickstart/media-upload-chunked)
- [Initialize media upload](https://docs.x.com/x-api/media/initialize-media-upload)
- [OAuth 2.0 authorization code flow with PKCE](https://docs.x.com/resources/fundamentals/authentication/oauth-2-0/authorization-code)
- [Pricing](https://docs.x.com/x-api/getting-started/pricing)
