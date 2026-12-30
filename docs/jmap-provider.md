# NS8 JMAP discovery contract

A provider publishes a non-secret hash at `module/<id>/srv/http/jmap`.
Webmail requires `url` (the public JMAP base URL) and reads optional `label`,
`mail_domain` (or `domain`), and `admin_url`. NS8 supplies the module UUID from
its cluster registry. Inbuxa Server uses image name `inbuxa` and instance IDs
such as `inbuxa1`. `jmap-changed` and `mail-settings-changed` refresh the
selected provider. Add domains other than the published primary domain as
explicit routes if they need dedicated routing.

Webmail discovers providers without calling their actions or requesting a
`reader` grant. NS8 expands `inbuxa@any:reader` to a prefix match over
`module/inbuxa*/roles/reader`, which would include Admin and Webmail instances
as well as Server.

Discovery is not credential provisioning. Never publish client secrets in a
service hash or send them through NS8 task data or results. A future
`register-webmail-client` action needs a provider-side authorization role and
a protected secret transfer supported by both modules. Use the node-local
pairing procedure in the README until the companion server supplies that
contract.

Manually added route entries take precedence over discovered domains. Other
discovered providers are presented as choices rather than silently added to
the routing table.
