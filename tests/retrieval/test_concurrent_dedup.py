import copy
import threading
import time
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from kdb.retrieval.ingestion.conflict_jobs import DedupJob
from tests.retrieval.test_conflict_jobs import Store, Models, row


class CoordinatedModels(Models):
    def __init__(self, relation='different', paired=True):
        super().__init__(relation)
        self.usage = {'llm': {}, 'rerank': {}}
        self.paired = paired
        self.state = SimpleNamespace(lock=threading.Lock(), barrier=threading.Barrier(2),
                                     active=0, peak=0, failed_ids=set(), hook=None)

    def rerank(self, current, rows):
        with self.state.lock:
            self.state.active += 1
            self.state.peak = max(self.state.peak, self.state.active)
        try:
            if self.paired and threading.current_thread().name.startswith('dedup-analysis'):
                self.state.barrier.wait(timeout=5)
            time.sleep(.01)
            counters = self.usage['rerank']
            counters['calls'] = counters.get('calls', 0) + 1
            counters['total_tokens'] = counters.get('total_tokens', 0) + 20
            if current['_id'] in self.state.failed_ids:
                raise RuntimeError('rerank unavailable')
            return [.9] * len(rows)
        finally:
            with self.state.lock:
                self.state.active -= 1

    def judge_many(self, current, rows):
        counters = self.usage['llm']
        counters['calls'] = counters.get('calls', 0) + 1
        counters['total_tokens'] = counters.get('total_tokens', 0) + 100
        if self.state.hook:
            self.state.hook(current)
        return [self.judge(current, candidate) for candidate in rows]


def test_parallel_analysis_is_bounded_and_writes_are_ordered(monkeypatch):
    records = [row('n'+str(i), i+2) for i in range(4)]
    store = Store([row('old'), *records])
    original = store.patch
    parent = threading.get_ident()

    def patch(expected, fields):
        assert threading.get_ident() == parent
        return original(expected, fields)

    monkeypatch.setattr(store, 'patch', patch)
    models = CoordinatedModels()
    emitted = []
    report = DedupJob(store, models).run(records, record_concurrency=2, sink=emitted.append)
    assert report['status'] == 'complete' and report['processed'] == 4
    assert report['record_concurrency'] == 2 and report['analysis_rechecks'] == 0
    assert models.state.peak == 2
    assert [result['current']['_id'] for result in emitted] == ['n0','n1','n2','n3']
    assert [identifier for identifier, _ in store.changes] == ['n0','n1','n2','n3']
    assert report['usage']['llm'] == {'calls':4,'total_tokens':400}
    assert report['usage']['rerank'] == {'calls':4,'total_tokens':80}


@pytest.mark.parametrize('policy', ['keep_old','keep_new'])
def test_parallel_rechecks_after_deletion_and_keeps_survivor(policy):
    records = [row('old',1),row('new',2),row('newer',3)]
    store = Store(records)
    selected = records[1:] if policy=='keep_old' else records[:2]
    report = DedupJob(store, CoordinatedModels('duplicate')).run(selected,
        policy=policy, current_only=policy=='keep_old', record_concurrency=2)
    assert report['status'] == 'complete'
    survivor = 'old' if policy=='keep_old' else 'newer'
    assert [key for key,value in store.rows.items() if value['del_flag']==0] == [survivor]
    if policy=='keep_old':
        assert report['analysis_rechecks'] == 1
        assert [r['_id'] for r in report['results'][1]['candidates']] == ['old']
    else:
        # First record deletes both old/current and the second selected record.
        assert report['skipped'] == 1 and report['processed'] == 1


def test_parallel_selection_change_is_skipped():
    records = [row('a',2,audit_result=-1),row('b',3,audit_result=-1)]
    store = Store([row('old'),*records])
    models = CoordinatedModels()
    models.state.hook = lambda current: store.rows['a'].update(audit_result=1) if current['_id']=='a' else None
    report = DedupJob(store,models).run(records, record_concurrency=2)
    assert report['skipped'] == 1 and report['processed'] == 1 and report['failed'] == 0
    assert 'dedup_check' not in store.rows['a']
    assert store.rows['a']['del_flag'] == 0 and store.rows['a']['audit_result'] == 1


def test_parallel_failure_usage_is_counted_once():
    records=[row('a',2),row('b',3)]
    store=Store([row('old'),*records])
    models=CoordinatedModels()
    models.state.failed_ids={'a'}
    report=DedupJob(store,models).run(records,record_concurrency=2,dry_run=True)
    assert report['failed']==1 and report['processed']==2 and report['status']=='failed'
    assert report['usage']['rerank']=={'calls':2,'total_tokens':40}
    assert report['usage']['llm']=={'calls':1,'total_tokens':100}
    assert report['results'][0]['status']=='failed' and report['results'][1]['status']=='complete'
    assert store.changes==[]


def test_parallel_sink_failure_drains_usage():
    records=[row('a',2),row('b',3)]
    store=Store([row('old'),*records])
    models=CoordinatedModels()
    with pytest.raises(RuntimeError,match='sink unavailable'):
        DedupJob(store,models).run(records,record_concurrency=2,dry_run=True,
                                  sink=Mock(side_effect=RuntimeError('sink unavailable')))
    assert models.usage['llm']=={'calls':2,'total_tokens':200}
    assert models.usage['rerank']=={'calls':2,'total_tokens':40}
    assert store.changes==[]


def test_parallel_offline_inputs_remain_sequential():
    records=[row('a',2,_offline=True),row('b',3,_offline=True)]
    models=CoordinatedModels('duplicate')
    report=DedupJob(Store([]),models).run(records,record_concurrency=2,dry_run=True)
    assert report['status']=='complete' and report['record_concurrency']==1
    assert len(report['offline_records'])==2 and models.state.peak==1
    assert report['results'][1]['similarity_info'][0]['related_id']=='a'


@pytest.mark.parametrize('value',[0,5,True,None,'2',1.5])
def test_invalid_record_concurrency(value):
    with pytest.raises(ValueError,match='record_concurrency'):
        DedupJob(Store([]),Models()).run([],record_concurrency=value)
