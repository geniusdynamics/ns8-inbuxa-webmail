# Webmail replicas on 27.1

The [upstream chart](https://github.com/inbuxa/inbuxa-charts/blob/f1d9e298cd0aa950ab0bb61b84b21be306fc508d/charts/inbuxa/templates/webmail.yaml)
uses `SESSION_BACKEND=cookie` and shared application and OAuth client secrets.
In the [pinned Webmail source](https://github.com/inbuxa/inbuxa-webmail/tree/d34063d692c2c60a6f31725dea465540f415eb8a/server/src),
`sessions.ts` carries the encrypted session in the browser, and `oauth.ts`
seals the pending OAuth flow (including its verifier) into a short-lived
browser cookie. A callback can land on a different replica if both use the
same application key, client configuration and public origin. Memory mode
keeps established sessions in one process. Changing backends requires a
fresh sign-in.

## Deploy

- Install separate Webmail module instances. Give each its own NS8 Traefik
  host name, then choose **Encrypted cookies (OAuth only)** and set the same
  **Shared public host name** on each. This is the external HTTPS host
  registered on the Server as `https://<public-host>/api/auth/callback`.
- Provide an external HTTPS load balancer with a health check against
  `/api/health` on each target. Route by the target's NS8 Traefik host name
  (including the correct TLS SNI and certificate when proxying via HTTPS).
  Forward the same public path without a prefix rewrite, preserve
  cookies and `Set-Cookie`, and support streaming responses for mail events.
  Accept public traffic at the load balancer and restrict target ingress to
  the load balancer. The module does not create the balancer, publish its
  loopback backend, or manage placement, target DNS or failover.
- Keep provider URLs and domain routes, OAuth client ID/secret, and session
  policies consistent. Provision the same `APP_SECRET` on every replica.
  Each instance otherwise generates its own key. Use the
  [protected OAuth procedure](../README.md#pair-the-oauth-client) and verify
  container-side DNS and TLS independently on every target.
- Leave the push callback URL blank. Cookie mode enables relay push and
  Secure cookies. Upstream's subscription tokens are process-local;
  the chart rejects `PUSH_URL` with multiple replicas. OAuth metadata,
  JMAP/session-detail caches, rate limits and refresh coalescing are also
  process-local; size the Server for duplicate cache fills and relay streams,
  and enforce any shared rate limits at the balancer. No Redis session or
  cache service is required or provisioned.

Cookie mode holds OAuth tokens only and cannot list or revoke other Webmail
sessions. Sign-out depends on Server token revocation; use a compatible 27.1
Server. Do not treat cookie mode as proof of Server or load-balancer HA.

## Provision and rotate the application key

Generate a cryptographically random base64url key (for example, using Python's
`secrets.token_urlsafe(48)` into a file created under `umask 077`). Distribute
it through your protected secret mechanism, then on each node use
`runagent -m inbuxa-webmail1 set-webmail-app-secret < /secure/path/keys`.
The file contains the active key on line one and, optionally, a secondary
key on line two. The helper writes the protected local env file and restarts
the running app. It takes no secret value in arguments or NS8 tasks. Both
keys are included in NS8 backup while configured.

To rotate without dropping cookies during a rolling restart:

1. Deploy **old, new** to every replica. All still issue cookies with the old
   key but can already read cookies sealed by the new one.
2. Deploy **new, old** to every replica. They now issue with the new key and
   can still accept older sessions and pending sign-ins. Drain a target before
   restarting it if clients must stay connected to a healthy target.
3. After the longest old session lifetime and the OAuth callback window have
   elapsed, deploy **new** alone. Dormant cookies sealed by the old key then
   require a fresh sign-in. If the old key was compromised, retire it promptly
   and expect users to sign in again rather than using a grace period.

See [OAuth client secret rotation](../README.md#rotate-the-oauth-client-secret)
for coordinating the confidential client credential with Server. The
two-key procedure applies only to the application key, not to the OAuth
client secret.
