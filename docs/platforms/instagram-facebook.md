# Connect Instagram and Facebook

Instagram Reels and Facebook Page videos both go through Meta's **Graph API**, so they share one setup: one Meta app, one Facebook Page, and (for Instagram) an Instagram professional account linked to that Page.

Time needed: about 30 minutes for setup. Meta's **App Review** (step 6) can take days to weeks.

## What you need

- A **Facebook Page** you manage (Admin, or a role that can create content).
- For Instagram: an **Instagram Business or Creator account** linked to that Page. Link it in Meta Business Suite > Settings > Instagram accounts.
- A Facebook account that is a developer on the app.

## Step 1. Create a Meta app

1. Go to [Meta for Developers > My Apps](https://developers.facebook.com/apps/) and click **Create app**.
2. Use case: choose the option for managing Pages / Instagram content (Meta renames these options from time to time; pick the one that includes **Facebook Login for Business** and the **Instagram Graph API**).
3. Connect the app to your **Business portfolio** if asked.
4. In **App settings > Basic**, note the **App ID** and **App Secret**. The secret is a password; never paste it into chats or commits.

## Step 2. Add the permissions

PostPilot 360 needs these permissions:

| Permission | Used for |
|---|---|
| `pages_show_list` | Find your Pages |
| `pages_read_engagement` | Read Page details and post engagement |
| `read_insights` | Optional: Facebook Page video insights (views, reach, watch time) in `postpilot analytics` and `report360` |
| `pages_read_user_content` | Optional: read comments on Page posts (`postpilot comments`) |
| `pages_manage_engagement` | Optional: post approved replies to Page comments |
| `pages_manage_posts` | Publish Page videos |
| `instagram_basic` | Read the linked Instagram account |
| `instagram_content_publish` | Publish Reels |
| `instagram_manage_insights` | Read reach, views, likes, comments (account and per post) |
| `instagram_manage_comments` | Optional: read comments and post approved replies (`postpilot comments`) |
| `business_management` | Sometimes needed when the Page sits in a Business portfolio |

## Step 3. Get a user token (one time)

1. Open the [Graph API Explorer](https://developers.facebook.com/tools/explorer/).
2. Top right, pick **your app**.
3. Click **Generate Access Token**, sign in, and tick the permissions from step 2. Choose your Page and Instagram account when Facebook asks.
4. Copy the token. It is short-lived (about an hour), which is fine.

## Step 4. Connect PostPilot 360

```bash
postpilot connect instagram   # for Reels
postpilot connect facebook    # for Page videos
```

PostPilot 360 asks for the App ID, App Secret and the token from step 3. Secret values are typed without showing on screen. Then it:

1. Swaps the short token for a **long-lived user token** (about 60 days).
2. Reads your Pages and takes the **Page token**. A Page token made from a long-lived user token has no fixed expiry; it stops working if you lose your role on the Page, change your Facebook password, or remove the app.
3. For Instagram, finds the linked Instagram account ID.
4. Stores everything in your OS keychain. If you manage several Pages, it asks which one to use.

Every call also sends an `appsecret_proof` (a signature made from the token and your App Secret), which Meta recommends so a stolen token alone is less useful.

## Step 5. Test with your own accounts

While the app is in **Development mode**, it works for people who have a role on the app (admins, developers, testers). That is enough for a brand to publish to its own Page and Instagram.

## Step 6. App Review (for anyone outside your app's roles)

To let accounts that do not have a role on your app use it, or to switch the app to **Live**, Meta requires **App Review** for `instagram_content_publish`, `pages_manage_posts` and the other advanced permissions. You will usually need:

- **Business verification** of your company in Meta Business Suite.
- A **screencast** showing the exact flow: connect, draft, human approval, publish.
- A short written explanation of why each permission is needed.

Plan for at least a week; rejections with requests for a better video are common.

## Instagram Reels: what PostPilot 360 checks

- **Caption**: up to 2,200 characters, 5 hashtags (Instagram's limit since December 2025) and 20 @mentions.
- **Video**: MP4 or MOV, H.264 or HEVC, AAC audio, 23-60 fps, up to 1920 px wide, **3 seconds to 15 minutes**, up to **300 MB**. 9:16 is recommended; other shapes are accepted but get cropped or letterboxed in the Reels feed.
- Instagram posts are always public. The API has no scheduling, so PostPilot 360 does it: set `schedule_at` (with a timezone) on the draft, approve it, and `postpilot scheduler run` (every 5 minutes once you run `postpilot scheduler install`) publishes it at that time through the same approval gate. `postpilot queue publish` refuses it before then unless you add `--now`.
- Meta limits how many posts one account can publish through the API in 24 hours, and how many containers it can create (currently 400 in 24 hours). Containers expire after 24 hours.

How the upload works: PostPilot 360 creates a **resumable container**, then streams the file to `rupload.facebook.com` straight from disk (never the whole file in memory). If the connection drops, it asks Meta how many bytes arrived (`bytes_transferred`) and sends only the rest. It then waits until Meta reports `FINISHED` and calls `media_publish`.

## Facebook Page videos: what PostPilot 360 checks

- Up to **10 GB** and **240 minutes**.
- Title up to 255 characters; description is the post text.
- **Scheduling** works: 10 minutes to 30 days ahead. Privacy "private" or "unlisted" uploads the video unpublished (only Page admins can see it).

How the upload works: the chunked **start / transfer / finish** session on `graph-video.facebook.com`. Facebook tells PostPilot 360 which byte range to send next, so after a failure it resends only the range Facebook asks for.

## Analytics

`postpilot analytics` reads Instagram account totals: reach, views, likes, comments, shares, saves and total interactions. One query covers at most 30 days, and Meta may delay data by up to 48 hours. Facebook Page videos get per-video numbers (views, impressions or views where Meta has retired impressions, unique reach, watch time, reactions, shares, comments) from `GET /{video-id}/video_insights`; account totals are the sum over the period. Without `read_insights`, the public like and comment counts are used and the report says what is missing.

## API version

PostPilot 360 calls Graph API **v26.0** by default. Meta supports each version for about two years. Change it in `config.toml` with `graph_api_version = "v26.0"`.

## Troubleshooting

- **"No Facebook Pages found"**: the token lacks `pages_show_list`, or your account has no role on the Page.
- **"no linked Instagram professional account"**: link the Instagram account to the Page, then connect again.
- **Error code 190**: the token expired or was revoked. Run `postpilot connect instagram` (or `facebook`) again.
- **Error code 10 or 200 (permission)**: the permission is missing, or the app needs App Review for that account.

## Official sources

- [Instagram content publishing](https://developers.facebook.com/docs/instagram-platform/content-publishing/)
- [Instagram resumable uploads](https://developers.facebook.com/documentation/instagram-platform/content-publishing/resumable-uploads)
- [IG User Media reference (Reels specs, caption limits, container limits)](https://developers.facebook.com/docs/instagram-platform/instagram-graph-api/reference/ig-user/media)
- [Instagram account insights](https://developers.facebook.com/docs/instagram-platform/api-reference/instagram-user/insights)
- [Page videos reference (chunked upload, permissions)](https://developers.facebook.com/docs/graph-api/reference/page/videos/)
- [Video API publishing guide](https://developers.facebook.com/documentation/video-api/guides/publishing)
- [Long-lived access tokens](https://developers.facebook.com/docs/facebook-login/guides/access-tokens/get-long-lived)
- [Securing requests (appsecret_proof)](https://developers.facebook.com/docs/graph-api/securing-requests)
- [App Review](https://developers.facebook.com/docs/app-review)
- [Graph API versions](https://developers.facebook.com/docs/graph-api/changelog/versions)
