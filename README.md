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
`INBUXA_WEBMAIL_CLIENT_SECRET_FILE` setting. The default client ID is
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

See [Gen Workspace documentation](https://github.com/geniusdynamics/gen-workspace)
for the companion app. A workspace configured for Inbuxa uses the **mail
server's** JMAP URL (`INBUXA_INTERNAL_URL`), the Admin public URL
(`INBUXA_ADMIN_PUBLIC_URL`), and `DEFAULT_PROVIDER_MAIL=inbuxa` when supported
by the installed version. The Webmail URL is for browser access, not the JMAP
API.

## Backup, restore and troubleshooting

Back up the module with NS8 Backup. Its configuration and private credentials
are included; its sessions live in memory and end on restart. Restore or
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
