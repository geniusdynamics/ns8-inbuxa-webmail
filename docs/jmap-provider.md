# NS8 JMAP discovery contract

A provider publishes a non-secret hash at `module/<id>/srv/http/jmap` with
`url` (the JMAP base URL) and, optionally, `label`, `domain` and `admin_url`.
NS8 supplies the module UUID from its cluster registry. Webmail can also read
`host`, `public_url`, `mail_domain` and `admin_url` from `get-configuration`
and an array of `{"domain": "example.org"}` entries from `list-domains`. Those
actions are optional; publishing `url` keeps a provider discoverable without
them. `jmap-changed` and `mail-settings-changed` refresh the selected provider.
Webmail requests the `reader` role for Inbuxa Server instances. For other
modules, service records work without action access; action-based enrichment
requires read permission on the corresponding provider.

Discovery is not credential provisioning. Never publish client secrets in a
service hash or send them through NS8 task data or results. A future
`register-webmail-client` action needs a provider-side authorization role and
a protected secret transfer supported by both modules. Use the node-local
pairing procedure in the README until the companion server supplies that
contract.

Manually added route entries take precedence over discovered domains. Other
discovered providers are presented as choices rather than silently added to
the routing table.
