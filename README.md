# wrestling-provider

A Plex metadata provider for weekly wrestling television: the territory shows, the syndicated shows and the weekend shows that other databases have little more than dates for.

A custom metadata provider for Plex Media Server 1.43.0 and later. It gives each episode its number, its air date, the match card as a summary, and the wrestlers as its cast. No API key needed.

## Why

TheTVDB has all 1,075 episodes of CWA Championship Wrestling, and as of December 2026 a summary for 52 of them. Smoky Mountain Wrestling has two summaries out of 209. People have written about these shows week by week for years, just not in a database. This provider reads two of those sites and gives Plex who was on each episode.

It's a niche thing. If your wrestling library is Raw and pay-per-views, TheTVDB and TMDB already cover you.

## Shows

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

Every episode gets its number and date. Not every episode has a recap somewhere, so not every episode gets a summary: the CWA recaps, for instance, only cover 1986 to mid-1988. `/shows` lists what's in the catalog, and you can add your own (see below).

## What an episode looks like

Smoky Mountain Wrestling, season 2, episode 2:

> **January 9, 1993**
>
> Chris Comet vs. Jeff Daniels; Ron Garvin & Tim Horner vs. SMW Heavyweight Champion Dirty White Boy & Paul Orndorff. From Morristown, TN.
>
> Cast: Chris Comet, Jeff Daniels, Dirty White Boy, Paul Orndorff, Ron Garvin, Tim Horner

Winners aren't given away. Half the recaps name the winner first, so each match is listed alphabetically instead of in the order it was written. Set `WRESTLING_SPOILERS=true` if you'd rather have the results.

## Quick start

```bash
mkdir -p ~/wrestling-provider/data && cd ~/wrestling-provider
sudo chown 1000:1000 data
curl -o docker-compose.yml \
  https://raw.githubusercontent.com/o51r15/Wrestling-Provider/main/docker-compose.yml
docker compose up -d
```

Check it: `http://your-server:8084/wrestling` should return a `MediaProvider` document, and `http://your-server:8084/wrestling/selftest` should come back with `"status": "ok"` and a sample episode.

Keep it on your LAN. Plex sends custom providers unauthenticated requests.

From source:

```bash
pip install -r requirements.txt
python3 wsgi.py
```

## Plex setup

1. **Settings → Metadata Agents → Add Provider**, and enter `http://your-server:8084/wrestling`
2. **Add Agent**, give it a name, and choose this provider. It can be the primary for a wrestling library, or a secondary under another TV provider, where it only fills in what the primary leaves empty
3. Pick that agent for your library under **Advanced**, and refresh metadata

It has no artwork. The sites' pictures aren't theirs to hand out, so posters have to come from another provider or your own files.

The first refresh of a season takes up to a minute, because the sites are read slowly on purpose. If a season isn't finished in time, its episodes come up with dates only and the next Refresh Metadata has the rest.

### File names

Episodes are numbered the way TheTVDB numbers them, so files named by Sonarr or for TheTVDB line up: season 1 is the first year, and episodes count up week by week. If your seasons are folders by year (`Season 1993`), that works too. A show's **Edit → Advanced → Episode ordering** has both.

## Settings

All optional, in a `.env` file next to the compose file. [.env.example](.env.example) has the full list.

| Setting | Default | |
|---|---|---|
| `WRESTLING_SPOILERS` | `false` | Say who won, where the source does |
| `WRESTLING_EPISODE_TITLES` | `date` | `date` (January 2, 1993) or `match` (the last match on the card) |
| `WRESTLING_INCLUDE_CAST` | `true` | Wrestlers as cast |
| `WRESTLING_RECAPS`, `WRESTLING_411` | `true` | Switch a source off |
| `WRESTLING_REQUEST_DELAY` | `3` | Seconds between requests to a site, never under 2 |
| `WRESTLING_CACHE_FILE` | set in the compose file | Keeps what was read across restarts |
| `WRESTLING_SHOWS_FILE` | | Your own shows, below |

## Adding a show

A show is a few lines of JSON: when it was on, and what its recaps are called on Wrestling Recaps. Put it in a file, mount it, and point `WRESTLING_SHOWS_FILE` at it.

```json
{"shows": [{
  "key": "powerhour",
  "title": "WCW Power Hour",
  "year": 1992,
  "runs": [["1992-01-04", "1992-12-26"]],
  "off": [],
  "recaps": ["WCW Power Hour"]
}]}
```

`runs` are pairs of first and last air dates, a week apart in between, and `off` is any week it wasn't on. Check the numbers at `/shows` before pointing Plex at it. A show that skipped a lot of weeks is a lot of `off` dates, which is why Nitro and Thunder aren't here.

## Where it comes from

[Wrestling Recaps](https://wrestlingrecaps.com), written by Bob Colling and others, and [411mania](https://411mania.com)'s reviews of Mid-South Wrestling. If you use this, go and read them.

Their writing is theirs. The provider takes facts from a recap (who wrestled whom, where it was, who hosted) and throws the text away. It isn't stored, it isn't sent to Plex, and nothing from either site is in this repository. Each install reads the sites for itself, one request at a time with a pause between them, and keeps the result for six months. If you run one of these sites and would rather this didn't read it, open an issue and it comes out.

This is for your own library at home. It isn't affiliated with WWE, either site, or Plex.

## License

MIT
