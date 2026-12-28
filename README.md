# kayfabe-provider

A Plex metadata provider for weekly wrestling television, with a match card and cast for shows other databases have little more than dates for.

[![Build](https://img.shields.io/github/actions/workflow/status/o51r15/Kayfabe-Provider/build.yml?label=build)](https://github.com/o51r15/Kayfabe-Provider/actions)
[![GHCR](https://img.shields.io/badge/ghcr.io-kayfabe--provider-blue?logo=docker&logoColor=white)](https://github.com/o51r15/Kayfabe-Provider/pkgs/container/kayfabe-provider)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

## Development

There's no release yet, only the `:dev` image, which follows the latest commit. The numbering has been checked against TheTVDB and the recaps against the live sites, but it hasn't been run in a Plex library yet, so try it on a test library first. What was tested and how is on [Development](https://github.com/o51r15/Kayfabe-Provider/wiki/Development).

## Why

TheTVDB has all 1,075 episodes of CWA Championship Wrestling, and as of December 2026 a summary for 52 of them. People have written about these shows week by week for years, just not in a database. This provider reads two of those sites and tells Plex who was on each episode.

It's a niche thing. If your wrestling library is Raw and pay-per-views, TheTVDB and TMDB already cover you.

## What it does

It matches eleven weekly shows and sends Plex their seasons and episodes, numbered the way TheTVDB numbers them. Each episode has its air date, the match card as a summary, and the wrestlers as its cast. No API key needed (PMS 1.43.0 and later).

| Show | Years | Episodes |
|---|---|---|
| Smoky Mountain Wrestling | 1992 to 1995 | 200 |
| CWA Championship Wrestling (Memphis) | 1977 to 1997 | 1,075 |
| Mid-South Wrestling / UWF | 1979 to 1987 | 433 |
| World Class Championship Wrestling | 1981 to 1991 | 493 |
| WWF Superstars | 1986 to 2001 | 781 |
| WWF Wrestling Challenge | 1986 to 1995 | 469 |
| WWF Shotgun Saturday Night | 1997 to 1999 | 138 |
| WWF Sunday Night Heat | 1998 to 2005 | 387 |
| WWE Velocity | 2002 to 2006 | 212 |
| WCW Saturday Night | 1992 to 2000 | 435 |
| ECW on TNN | 1999 to 2000 | 59 |

This is Smoky Mountain Wrestling, season 2, episode 2:

> January 9, 1993
>
> Chris Comet vs. Jeff Daniels; Ron Garvin & Tim Horner vs. SMW Heavyweight Champion Dirty White Boy & Paul Orndorff. From Morristown, TN.

Winners aren't given away unless you ask for them with `KAYFABE_SPOILERS=true`.

Every episode gets a number and a date, but an episode nobody has written up gets no summary. The CWA recaps, for instance, only cover 1986 to mid-1988. [Shows](https://github.com/o51r15/Kayfabe-Provider/wiki/Shows) has the coverage we saw, and how to add a show of your own.

There's no artwork. The sites' pictures aren't theirs to hand out, so posters have to come from another provider or your own files.

## Quick start

```bash
mkdir -p ~/kayfabe-provider/data && cd ~/kayfabe-provider
sudo chown 1000:1000 data
curl -o docker-compose.yml \
  https://raw.githubusercontent.com/o51r15/Kayfabe-Provider/main/docker-compose.yml
# set TZ in docker-compose.yml, then:
docker compose up -d
```

`http://your-server:8084/kayfabe` should return a `MediaProvider` document, and `http://your-server:8084/kayfabe/selftest` reads a season from the sites and shows you an episode from it. To update: `docker compose pull && docker compose up -d`.

Running from source, image tags and ARM are on [Installation](https://github.com/o51r15/Kayfabe-Provider/wiki/Installation).

Keep it on your LAN. Plex sends custom providers unauthenticated requests, and Plex itself advises against a public provider for now.

## Plex setup

1. Settings, Metadata Agents, Add Provider: `http://your-server:8084/kayfabe`. It shows up as Wrestling
2. Add Agent, name it, and set that provider as Primary
3. Pick the agent in the Advanced settings of a TV library that holds these shows. A library's other shows won't match, so give wrestling its own
4. If your seasons are folders by year, such as `Season 1993`, open the show's Edit, Advanced, Episode ordering, pick Wrestling (By Year), then Refresh Metadata

The first refresh of a season can take a minute, because the sites are read slowly on purpose. If a season isn't finished in time its episodes come up with dates only, and the next Refresh Metadata has the rest.

Your files need `S02E02` in their names. Files named by Sonarr or for TheTVDB line up as they are, see [Episode Ordering](https://github.com/o51r15/Kayfabe-Provider/wiki/Episode-Ordering).

## Settings

Everything is an environment variable, and none are required. The ones most people set:

| Variable | Default | What it does |
|---|---|---|
| `KAYFABE_SPOILERS` | `false` | Say who won, where the recap does |
| `KAYFABE_EPISODE_TITLES` | `date` | `date` (January 9, 1993) or `match` (the last match on the card) |
| `KAYFABE_INCLUDE_CAST` | `true` | The wrestlers as each episode's cast |
| `KAYFABE_SHOWS_FILE` | | A file with your own shows in it |
| `KAYFABE_CACHE_FILE` | | Keeps what was read across restarts. The compose file sets it to `/data/cache.db` |

The rest are on [Configuration](https://github.com/o51r15/Kayfabe-Provider/wiki/Configuration).

## Documentation

- [Installation](https://github.com/o51r15/Kayfabe-Provider/wiki/Installation): Docker, source, image tags
- [Configuration](https://github.com/o51r15/Kayfabe-Provider/wiki/Configuration): every setting
- [Shows](https://github.com/o51r15/Kayfabe-Provider/wiki/Shows): what's covered, and adding your own
- [Episode Ordering](https://github.com/o51r15/Kayfabe-Provider/wiki/Episode-Ordering): how episodes are numbered, and seasons by year
- [Matching](https://github.com/o51r15/Kayfabe-Provider/wiki/Matching): scores and id hints
- [Sources](https://github.com/o51r15/Kayfabe-Provider/wiki/Sources): the two sites, what's taken from them and how they're read
- [Troubleshooting](https://github.com/o51r15/Kayfabe-Provider/wiki/Troubleshooting): start here when something's missing
- [Endpoints](https://github.com/o51r15/Kayfabe-Provider/wiki/Endpoints): the HTTP side

## Requirements

Plex Media Server 1.43.0 or later, and Docker (x86-64 or ARM64) or Python 3.9+. Plex has to reach the provider over the network, and the provider has to reach the two sites.

## Related projects

[TheTVDB-Provider](https://github.com/o51r15/TheTVDB-Provider) and [TVmaze-Provider](https://github.com/o51r15/TVmaze-Provider) do the same for everything else on television. This one is modelled on them.

More tools for Plex, Sonarr, Radarr and home servers are on [projects.sickbot.org](https://projects.sickbot.org/).

## Contributing

Corrections help most: a wrong date, a name read wrongly, a show that should be in the catalog. [CONTRIBUTING.md](CONTRIBUTING.md) covers issues and running the tests, and [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) applies.

## License and credits

[MIT](LICENSE). This is an independent project, not affiliated with Plex, WWE, TheTVDB or either site.

The match cards come from [Wrestling Recaps](https://wrestlingrecaps.com), written by Bob Colling and others, and from [411mania](https://411mania.com)'s reviews of Mid-South Wrestling. If you use this, go and read them. Their writing is theirs: the provider takes the facts from a recap (who wrestled whom, and where) and throws the text away. Nothing from either site is in this repository. If you run one of them and would rather this didn't read it, open an issue and it comes out.
