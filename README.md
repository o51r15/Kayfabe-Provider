# kayfabe-provider

A Plex metadata provider for professional wrestling television, from Raw and Dynamite back to Mid-South and Memphis, with match cards taken from wrestling sites.

[![Build](https://img.shields.io/github/actions/workflow/status/o51r15/Kayfabe-Provider/build.yml?label=build)](https://github.com/o51r15/Kayfabe-Provider/actions)
[![GHCR](https://img.shields.io/badge/ghcr.io-kayfabe--provider-blue?logo=docker&logoColor=white)](https://github.com/o51r15/Kayfabe-Provider/pkgs/container/kayfabe-provider)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

## Development

There's no release yet, only the `:dev` image, which follows the latest commit. So far it has run on one Plex server, in a small test library and on one show in a real one. Start with a test library of your own, since things can still change before the first release. What was tested and how is on [Development](https://github.com/o51r15/Kayfabe-Provider/wiki/Development).

## Why

The general databases treat a weekly wrestling show like any other series. You get an episode number, a date, and if you're lucky a sentence. What you want to know about an episode of Nitro is who wrestled on it, and people have been writing that down week by week for years, just not in a database. This provider reads four of the sites where they do and tells Plex who was on each episode.

## What it does

It knows 52 shows by name, back to 1971. A season is a calendar year and episodes count up through it, which is how TheTVDB numbers weekly wrestling, though the two [drift apart](https://github.com/o51r15/Kayfabe-Provider/wiki/Episode-Ordering) where their dates differ. Each episode has its air date, the match card as a summary, and the wrestlers as its cast, with photos of many of them. No API key needed (PMS 1.43.0 and later). With a free TMDB key, or TMDB through a server I run, you also get [episode pictures, scores and more of the cast](https://github.com/o51r15/Kayfabe-Provider/wiki/Sources#tmdb).

| | Shows |
|---|---|
| WWE | Raw, SmackDown, NXT, Main Event, Evolve, NXT UK, Level Up, 205 Live, Saturday Night's Main Event, Lucha Libre AAA, Velocity, Heat, Metal, Superstars (both), Wrestling Challenge, Shotgun Saturday Night, Mania, Action Zone, Prime Time Wrestling, Tuesday Night Titans, All American Wrestling, All-Star Wrestling, Championship Wrestling, Morning Slam |
| AEW and ROH | Dynamite, Collision, Rampage, Dark, Elevation, Ring of Honor |
| TNA and today's NWA | Impact, Xplosion, Powerrr |
| WCW and the NWA | Nitro, Thunder, Saturday Night, World Championship Wrestling on TBS, Worldwide, Main Event, Power Hour, Georgia Championship Wrestling |
| ECW | Hardcore TV, ECW on TNN, and the WWE's version |
| Territories | Smoky Mountain, Memphis, Mid-South, Power Pro, World Class |
| The rest | Lucha Underground |

Any other wrestling show is looked up on TVmaze, so Dark Side of the Ring, WWE Rivals or Total Divas match too, with TVmaze's titles and summaries. With TMDB on, shows only TMDB has are found as well. Anything that isn't wrestling is left alone.

This is Smoky Mountain Wrestling, season 2, episode 2:

> January 9, 1993
>
> Chris Comet vs. Jeff Daniels; Ron Garvin & Tim Horner vs. SMW Heavyweight Champion Dirty White Boy & Paul Orndorff. From Morristown, TN.

Winners aren't given away unless you ask for them with `KAYFABE_SPOILERS=true`.

Every episode gets a number and a date, but only the weeks somebody has written up get a card. That's nearly all of Nitro, Thunder, Dynamite and Collision, and Raw and SmackDown up to 2012 and since 2020. From 2014 to 2019 there's hardly anything. Where nobody has written the week up you get TVmaze's summary if there is one. [Shows](https://github.com/o51r15/Kayfabe-Provider/wiki/Shows) has the count for every show, and how to add your own.

Posters come from TVmaze and wrestlers' photos from Wikimedia Commons. The wrestling sites' pictures aren't theirs to hand out, so those aren't used.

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
3. Pick the agent in the Advanced settings of a TV library that holds your wrestling. Other shows won't match, so give wrestling a library of its own
4. If your seasons are folders by year, such as `Season 1993`, open the show's Edit, Advanced, Episode ordering, pick Wrestling (By Year), then Refresh Metadata

The sites are read slowly on purpose. Most seasons from before 2002 are on one page and come straight away. A recent season of a weekly show is about fifty pages and takes five or six minutes the first time, longer than Plex waits. Its episodes come up without cards at first, and Refresh Metadata a while later has the rest. After that it's all kept.

Files can be named `S02E02` or by air date, such as `Smoky Mountain Wrestling - 1993-01-09`. Dates are the safer of the two: files numbered by Sonarr or for TheTVDB line up for some shows and not for others, see [Episode Ordering](https://github.com/o51r15/Kayfabe-Provider/wiki/Episode-Ordering).

## Settings

Everything is an environment variable, and none are required. The ones most people set:

| Variable | Default | What it does |
|---|---|---|
| `KAYFABE_SPOILERS` | `false` | Say who won, where the recap does |
| `KAYFABE_EPISODE_TITLES` | `date` | `date` (January 9, 1993) or `match` (the last match on the card) |
| `KAYFABE_INCLUDE_CAST` | `true` | The wrestlers as each episode's cast |
| `KAYFABE_IMAGES` | `true` | Posters, backgrounds and episode pictures |
| `TMDB_API_KEY` | | Adds TMDB's episode pictures, scores, age ratings, logos and cast. Free at [TMDB](https://www.themoviedb.org/settings/api) |
| `KAYFABE_METAMIRROR` | `false` | The same without a key of your own, through a server I run. See [Sources](https://github.com/o51r15/Kayfabe-Provider/wiki/Sources#tmdb-without-a-key-of-your-own) |
| `KAYFABE_SHOWS_FILE` | | A file with your own shows in it |
| `KAYFABE_CACHE_FILE` | | Keeps what was read across restarts. The compose file sets it to `/data/cache.db` |

The rest are on [Configuration](https://github.com/o51r15/Kayfabe-Provider/wiki/Configuration).

## Documentation

- [Installation](https://github.com/o51r15/Kayfabe-Provider/wiki/Installation): Docker, source, image tags
- [Configuration](https://github.com/o51r15/Kayfabe-Provider/wiki/Configuration): every setting
- [Shows](https://github.com/o51r15/Kayfabe-Provider/wiki/Shows): what's covered, and adding your own
- [Episode Ordering](https://github.com/o51r15/Kayfabe-Provider/wiki/Episode-Ordering): how episodes are numbered, and seasons by year
- [Matching](https://github.com/o51r15/Kayfabe-Provider/wiki/Matching): scores and id hints, and shows that aren't in the catalog
- [Sources](https://github.com/o51r15/Kayfabe-Provider/wiki/Sources): the sites, what's taken from them and how they're read
- [Troubleshooting](https://github.com/o51r15/Kayfabe-Provider/wiki/Troubleshooting): start here when something's missing
- [Endpoints](https://github.com/o51r15/Kayfabe-Provider/wiki/Endpoints): the HTTP side, and the same data split up by source

## Requirements

Plex Media Server 1.43.0 or later, and Docker (x86-64 or ARM64) or Python 3.9+. Plex has to reach the provider over the network, and the provider has to reach the sites it reads (they're listed on [Installation](https://github.com/o51r15/Kayfabe-Provider/wiki/Installation)).

## Related projects

[TheTVDB-Provider](https://github.com/o51r15/TheTVDB-Provider) and [TVmaze-Provider](https://github.com/o51r15/TVmaze-Provider) do the same for everything else on television. This one is modelled on them.

More tools for Plex, Sonarr, Radarr and home servers are on [projects.sickbot.org](https://projects.sickbot.org/).

## Contributing

Corrections help most: a wrong date, a name read wrongly, a show that should be in the catalog. [CONTRIBUTING.md](CONTRIBUTING.md) covers issues and running the tests, and [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) applies.

## License and credits

[MIT](LICENSE). This is an independent project, not affiliated with Plex, any wrestling promotion, TheTVDB, TMDB, TVmaze, Wikimedia or the sites it reads.

The match cards come from [The History of WWE](https://thehistoryofwwe.com), [CrazyMax](https://crazymax.org), [Wrestling Recaps](https://wrestlingrecaps.com), written by Bob Colling and others, and [411mania](https://411mania.com)'s reviews and live reports. If you use this, go and read them. Their writing is theirs: the provider takes the facts from a recap (who wrestled whom, and where) and throws the text away. None of their writing is in this repository. If you run one of them and would rather this didn't read it, open an issue and it comes out.

Air dates of running shows, posters, and the titles and summaries of shows those sites don't cover come from [TVmaze](https://www.tvmaze.com), under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/).

Wrestlers' photos are from [Wikimedia Commons](https://commons.wikimedia.org), found through [Wikidata](https://www.wikidata.org). Each has its own licence, and `/kayfabe/credits` lists the photographer and licence of every one.

<a href="https://www.themoviedb.org/"><img src="https://www.themoviedb.org/assets/v4/logos/v2/blue_long_2-9665a76b1ae401a510ec1e0ca40ddcb3b0cfe45f1d51b77a308fea0845885648.svg" alt="TMDB" width="180"></a>

This product uses the TMDB API but is not endorsed or certified by TMDB.
