"""Walk the whole chain with a real show and name the step that broke.

The failure that matters most is silent: if a provider answers an empty
container, Plex logs 'Primary provider failed to return a result, skipping
item' and quietly reverts the library to its built-in agent.
"""
from . import catalog, matching, maze, series, sources, tmdb
from .config import config


def run(query, identifier):
    steps = {}
    report = {'query': query, 'identifier': identifier, 'steps': steps}

    def fail(message):
        report.update(status='error', error=message)
        return report

    steps['catalog'] = {'shows': len(catalog.shows())}
    if not catalog.shows():
        return fail('the catalog is empty')
    try:
        found = matching.find({'title': query})
        if found:
            catalog.rows(found[0][0]['key'])
    except maze.Unavailable:
        return fail('TVmaze did not answer')
    except tmdb.Unavailable:
        return fail('TMDB did not answer')
    if not found or found[0][1] < matching.SCORE_FLOOR:
        return fail('no wrestling show named %r' % query)
    show = found[0][0]
    rows = catalog.rows(show['key'])
    steps['show'] = {'key': show['key'], 'title': show['title'],
                     'episodes': len(rows), 'seasons': rows[-1]['season']}

    # The season with most recaps in it, where the lists can be read.
    counts = {}
    if config.recaps:
        for prefix in show.get('recaps') or []:
            listed = sources.index(prefix)
            if listed is None:
                return fail('Wrestling Recaps did not answer')
            steps.setdefault('recaps', {})[prefix] = len(listed)
            for day, _ in listed:
                row = catalog.slot(show['key'], day)
                if row:
                    counts[row['season']] = counts.get(row['season'], 0) + 1
    season = max(counts, key=counts.get) if counts else rows[0]['season']
    cards, state = sources.read(show['key'], season)
    steps['season'] = {'number': season, 'state': state,
                       'episodes': sum(r['season'] == season for r in rows),
                       'episodesWithACard': len(cards)}
    if state == 'failed':
        return fail('a recap site did not answer')
    sample = next((r for r in rows if r['id'] in cards), rows[0])
    steps['sample'] = series.episode_to_item(
        show, sample, identifier, series.AIRED, cards.get(sample['id']))
    report['status'] = 'ok'
    return report
