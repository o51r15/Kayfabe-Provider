# Security

## Reporting

Open a [private security advisory](https://github.com/o51r15/Kayfabe-Provider/security/advisories/new),
or a normal issue if the problem is not sensitive.

## Keep it on your LAN

Plex sends custom metadata providers unauthenticated requests. There is no
provider-side auth in the API yet, and Plex's own guidance is to wait before
publishing a public API.

So this service has no authentication of its own. Anyone who can reach port
8084 can query it, and can make it read the recap sites from your address. Do
not publish it through a reverse proxy, tunnel or port forward.

## Credentials

There aren't any. It uses no API key and doesn't ask for your Plex token.

## Scope

This service makes outbound HTTPS calls to wrestlingrecaps.com and 411mania.com
only. It does not read your media files and does not write to your library. The
one thing it writes to disk is its cache, and only when `KAYFABE_CACHE_FILE` is
set.
