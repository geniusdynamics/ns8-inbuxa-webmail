# Inbuxa Webmail for NethServer 8

This module runs [Inbuxa Webmail](https://docs.inbuxa.org/install/webmail/) on
NS8 3.20.1 or later. Traefik serves HTTPS and forwards to a rootless Podman
pod listening on the node's loopback interface. No database is required.

**Compatibility:** Inbuxa Webmail talks JMAP and signs in through the mail
server's OAuth flow. It cannot use NethServer 6 (NS6) or any IMAP/SMTP-only
server directly. An installation would need a compatible JMAP/OAuth service
in front of its mail data, or a separate IMAP webmail client. SOGo, WebTop and
Roundcube are products to evaluate independently; this module does not
verify them as direct substitutes for a particular NS6 installation.

## Install and configure

Install from the NS8 Software Center when available, or use
`add-module ghcr.io/geniusdynamics/inbuxa-webmail:<published-tag> 1`. In
**Settings**, enter the public Webmail host, enable the HTTP redirect if
needed, and select a certificate option. Use a trusted HTTPS certificate
for Webmail and for any server that will receive OAuth credentials.

- **Discovered JMAP provider:** choose a module publishing `srv/http/jmap`.
  Webmail reads its public JMAP base URL, primary mail domain and optional
  Admin URL from the service record. No provider action permissions are needed.
  The selection follows the provider's UUID. If the record is unavailable
  during an event or restore, Webmail retains the last usable endpoint.
- **Manual JMAP settings:** enter the server base URL, without
  `/.well-known/jmap`, and optionally a browser-facing Inbuxa Admin URL.
- **Domain routes:** add domain, base URL, and optional Admin URL for each
  additional server. Webmail chooses the server from the sign-in address
  domain; there is no per-user server picker. Explicit routes override
  discovery for the same domain. Unlisted domains use the default provider.
  All mapped servers must accept the same client ID and secret.

## Pair the OAuth client

For Inbuxa Server, set `INBUXA_WEBMAIL_URL` to `https://<webmail-host>` and
install the shared value through the server's protected
`INBUXA_WEBMAIL_CLIENT_SECRET_FILE` setting. In the NS8 Server module, stage
the value with `runagent -m inbuxa1 inbuxa-stage-secret webmail` via protected
stdin, then save Server Settings to activate it. The default client ID is
`ihasmail-inbuxa`; the registered redirect URI must be exactly
`https://<webmail-host>/api/auth/callback`. For other compatible providers,
register that client and redirect URI with the provider.

On the NS8 Webmail node, install the same secret with the hidden prompt:

```bash
runagent -m inbuxa-webmail1 set-webmail-oauth-secret
```

The same command accepts stdin from a protected file for automation. If the
provider has no registration action, or until there is a shared protected
transfer contract, use this manual pairing procedure. Settings and
`configure-module` never transport credentials through NS8 tasks. Webmail
generates initial credentials into `state/webmail-secrets.env` (0600) and
`get-configuration` reports presence flags only. A generated OAuth value
does not indicate that any server has registered it.

### Container networking and TLS

Each Webmail container must resolve and reach the configured Server hostname
over HTTPS and trust the CA that issued its certificate. Browser and NS8 host
reachability alone do not prove that discovery, token exchange, or JMAP calls
will work from Podman. With split DNS, make sure the container sees a reachable
TLS listener for the same hostname; keep the hostname intact for certificate
verification and virtual host routing. Browsers also need to reach the Server's
advertised OAuth authorization endpoint.

For diagnostics, fetch the OAuth discovery document with the container's Node
runtime. Replace the example hostname with the configured Server hostname:

```bash
runagent -m inbuxa-webmail1 podman exec inbuxa-webmail node -e \
  'fetch("https://mail.example.org/.well-known/oauth-authorization-server", {signal: AbortSignal.timeout(5000)}).then(r => { console.log(r.status); if (!r.ok) process.exitCode = 1 }).catch(e => { console.error(e.cause?.code || e.message); process.exitCode = 1 })'
```

In an isolated same-node verifier, the node's primary IP refused the connection
from the container. Mapping the Server name to the Podman host gateway and
providing the fixture CA to Node fixed that fixture. Neither change is an NS8
Webmail default. Use normal deployment DNS/routing and a trusted certificate.
If you use a private CA, configure the container runtime to provide its CA to
Node (for example, a read-only PEM and `NODE_EXTRA_CA_CERTS` in a managed
deployment); Webmail does not import the host trust store. Keep TLS
verification enabled. Cross-node NS8 pairing was not verified.

### Rotate the OAuth client secret

Schedule a short maintenance window. Stage the same new value on every
applicable Server and save Server Settings, then supply it to
`set-webmail-oauth-secret` on each Webmail replica over protected stdin.
The helper restarts the running Webmail app. While the values differ, new
sign-ins and token refreshes can fail. Verify a new sign-in through the public
URL after the change. This secret is separate from the application key that
seals browser cookies.

See [Gen Workspace documentation](https://github.com/geniusdynamics/gen-workspace)
for the companion app. A workspace configured for Inbuxa uses the **mail
server's** JMAP URL (`INBUXA_INTERNAL_URL`), the Admin public URL
(`INBUXA_ADMIN_PUBLIC_URL`), and `DEFAULT_PROVIDER_MAIL=inbuxa` when supported
by the installed version. The Webmail URL is for browser access, not the JMAP
API.

## Release candidate and replica mode

This branch pins Webmail `27.1-rc.21`. Webmail and Server are versioned
independently. The [Webmail release notes](https://github.com/inbuxa/inbuxa-webmail/releases/tag/inbuxa-v27.1-rc.21)
name Server `27.1-rc.71`; see [replica setup](docs/replicas.md) for the
session, load-balancer, and rotation requirements for Server `27.1-rc.74`.
In-memory sessions remain the default.

## Backup, restore and troubleshooting

Back up the module with NS8 Backup. Its configuration and private credentials
are included. In-memory sessions end on restart. Restore or
clone reapplies the route and regenerates the runtime files. Let's Encrypt is
disabled during restore or clone; re-enable it after checking DNS. If the
Webmail host changes, update the OAuth redirect URI on every backend before
testing sign-in.

```bash
runagent -m inbuxa-webmail1 systemctl --user status inbuxa-webmail-app.service
runagent -m inbuxa-webmail1 journalctl --user -u inbuxa-webmail-app.service
curl -fsS https://webmail.example.org/api/health
remove-module --no-preserve inbuxa-webmail1
```

`/api/health` checks the Webmail process, not mail server connectivity or
OAuth configuration. Confirm sign-in separately for each configured domain.
