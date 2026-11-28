"""Run explicitly selected adapters once; deterministic storage, no AI dependencies."""
import time

from .adapters.domain import Collection, now
from .adapters.ingestion_sources import build_sources, source_catalog
from .adapters.sources import PublicHTTP
from .storage import Journal


def list_sources():
    http = PublicHTTP()
    try:
        return source_catalog(build_sources(http))
    finally:
        http.client.close()


def collect(selected, database, force=False, http=None):
    owned = http is None
    http = http or PublicHTTP()
    journal = None
    try:
        sources = {source.id: source for source in build_sources(http)}
        unknown = set(selected) - set(sources)
        if unknown:
            raise ValueError('Unknown source IDs: ' + ', '.join(sorted(unknown)))
        journal, summaries = Journal(database), []
        for identity in dict.fromkeys(selected):
            source, state = sources[identity], journal.state(identity)
            clock = time.time()
            if not force and clock < state['next_due']:
                summaries.append({'source': identity, 'status': 'scheduled_wait', 'next_due': state['next_due']})
                continue
            try:
                result = source.collect(state['cursor'])
            except Exception as error:
                result = Collection(source_id=identity, status='failed', documents=[], cursor=state['cursor'],
                    coverage='Read failed; previous records retained.',
                    error='HTTP_' + str(error.response.status_code) if hasattr(error, 'response') else type(error).__name__)
            failures = state['failures'] + 1 if result.error else 0
            delay = min(3600, 300 * 2 ** min(failures, 4)) if failures else getattr(source, 'interval_seconds', 300)
            summaries.append(journal.save(result, now(), clock + delay, failures))
        return summaries
    finally:
        if journal is not None:
            journal.close()
        if owned:
            http.client.close()
