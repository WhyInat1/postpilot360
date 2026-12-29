# Connect LinkedIn

PostPilot 360 posts to LinkedIn with the official versioned REST APIs: the **Videos API** for uploads and the **Posts API** for the post itself. It can post as you (a member) and, with extra approval, as a Company Page.

Time needed: about 15 minutes for posting as yourself. Posting as a Company Page needs LinkedIn's approval for the **Community Management API**, which can take weeks.

## What you need

- A LinkedIn account.
- A **LinkedIn Company Page** (any page works; LinkedIn uses it to "own" the developer app). For posting as the company, you must be a **Super admin or Content admin** of that page.

## Step 1. Create a LinkedIn app

1. Go to [LinkedIn Developers > My apps](https://www.linkedin.com/developers/apps) and click **Create app**.
2. Enter the app name, link it to your Company Page, upload a logo and accept the terms.
3. Ask the page admin to **verify** the app from the link LinkedIn shows (Settings tab).

## Step 2. Add products

On the **Products** tab, request:

| Product | Gives you | Approval |
|---|---|---|
| **Sign In with LinkedIn using OpenID Connect** | `openid`, `profile` (to learn your member ID) | Instant |
| **Share on LinkedIn** | `w_member_social` (post as yourself) | Instant |
| **Community Management API** | `w_organization_social` (post as a Company Page), `r_organization_social` (read the page's posts and comments), `r_organization_admin` (page statistics for analytics) | Application and review |

Note about the Community Management API: LinkedIn reviews each application, may ask for company details and a description of the use case, and has in the past required it to be the only product on its app. If LinkedIn tells you that, create a **second app** just for company posting.

## Step 3. Add the redirect URL

On the **Auth** tab, under **Authorized redirect URLs for your app**, add:

```
http://localhost:8765/callback
```

LinkedIn's docs say redirect URLs should be HTTPS; LinkedIn accepts `http://localhost` for local tools like this one. The redirect must match exactly, port included. Copy the **Client ID** and **Primary Client Secret** from the same tab.

## Step 4. Connect PostPilot 360

As yourself:

```bash
postpilot connect linkedin
```

As yourself and a Company Page (after Community Management API approval). This adds the `w_organization_social`, `r_organization_social` and `r_organization_admin` scopes:

```bash
postpilot connect linkedin --organization urn:li:organization:12345678
```

Find the number in your Company Page admin URL (`linkedin.com/company/12345678/admin`).

PostPilot 360 asks for the Client ID and Client Secret (typed without showing), opens your browser to LinkedIn's consent page, and catches the reply on `http://localhost:8765/callback`. It checks a random `state` value so a forged reply is rejected, swaps the code for an access token, reads your member ID, and stores everything in your OS keychain.

## Step 5. Choose who the post is from

By default posts go out as you. To post as the company, set `extra.author` on the draft to `"organization"` (or to a full URN such as `urn:li:organization:12345678`).

## Token expiry: reconnect every 60 days

LinkedIn access tokens last **60 days**. Refresh tokens are only given to a limited set of approved partners. So for most apps: when PostPilot 360 says the token expired, run `postpilot connect linkedin` again. If you are still signed in to LinkedIn, it takes one click. If your app does get refresh tokens, PostPilot 360 uses them automatically.

## What PostPilot 360 checks and sends

- **Text**: up to 3,000 characters. LinkedIn uses a "little text" format where characters like `( ) [ ] { } @ # * _ ~ < > | \` have special meaning; PostPilot 360 escapes them so your text appears exactly as written, and turns `#words` into real hashtags.
- **Video**: MP4, **3 seconds to 30 minutes**, **75 KB to 500 MB**.
- **Text-only posts** work too (no video needed).
- **Visibility**: public, or connections-only for member posts. Company posts must be public.
- No scheduling in the Posts API. The API has no scheduling, so PostPilot 360 does it: set `schedule_at` (with a timezone) on the draft, approve it, and `postpilot scheduler run` (every 5 minutes once you run `postpilot scheduler install`) publishes it at that time through the same approval gate. `postpilot queue publish` refuses it before then unless you add `--now`.

How the video upload works: PostPilot 360 calls `initializeUpload`, LinkedIn answers with one upload URL per 4 MB part, and each part is read from disk and sent on its own (retried with backoff if it fails, without resending the parts that already went through). Then `finalizeUpload` with each part's ETag, a wait until the video is `AVAILABLE`, and finally the post.

## API version

Every call sends the `LinkedIn-Version` header (format `YYYYMM`). PostPilot 360 defaults to `202605`. LinkedIn supports each monthly version for at least a year, then retires it, so bump it in `config.toml` (`linkedin_version = "202605"`) about once a year.

## Analytics

For a connected company page, `postpilot analytics` and `postpilot report360` read each post's impressions, unique impressions, clicks, likes, comments and shares (`organizationalEntityShareStatistics`), video views where available, and the follower count. Listing the page's posts needs `r_organization_social`; the statistics need `r_organization_admin` and a page admin login. Without the statistics permission, posts are listed with a note. LinkedIn does not give general apps analytics for personal profile posts.

Comments: `postpilot comments fetch -p linkedin --post urn:li:share:...` reads comments on company page posts, and approved replies are posted as the company page (`w_organization_social`). Comments on personal profile posts are not available through the API.

## Troubleshooting

- **"redirect_uri does not match"**: the URL on the Auth tab must be exactly `http://localhost:8765/callback`.
- **"unauthorized_scope_error"**: the product for that scope is not approved yet (step 2).
- **403 on company posts**: you are not an admin of that page, or the Community Management API is not approved.
- **426 / version errors**: the `LinkedIn-Version` value is retired; set a newer one.

## Official sources

- [Videos API](https://learn.microsoft.com/en-us/linkedin/marketing/community-management/shares/videos-api)
- [Posts API](https://learn.microsoft.com/en-us/linkedin/marketing/community-management/shares/posts-api)
- [Little text format](https://learn.microsoft.com/en-us/linkedin/marketing/community-management/shares/little-text-format)
- [API versioning](https://learn.microsoft.com/en-us/linkedin/marketing/versioning)
- [Authorization code flow (60-day tokens)](https://learn.microsoft.com/en-us/linkedin/shared/authentication/authorization-code-flow)
- [Programmatic refresh tokens](https://learn.microsoft.com/en-us/linkedin/shared/authentication/programmatic-refresh-tokens)
- [Share on LinkedIn](https://learn.microsoft.com/en-us/linkedin/consumer/integrations/self-serve/share-on-linkedin)
- [Sign In with LinkedIn using OpenID Connect](https://learn.microsoft.com/en-us/linkedin/consumer/integrations/self-serve/sign-in-with-linkedin-v2)
