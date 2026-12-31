#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""اختبار طبقة «الفشل مايعديش» — تشغيل وهمي، وتدريب قاطع بفشل متعمد.

RULES #0: بوابة جديدة بتدخل باختبارها السلبي. الملف ده بيسأل السؤال الوحيد اللي
بيفرق: **هل الطبقة بتوقف البايظ؟** مش «هل بتشتغل على السليم؟».

الترتيب زي الخطة:
  ١. تشغيل وهمي: ست بوابات كلها تعدّي، والنشر بيحصل مرة واحدة.
  ٢. ربط حقيقي: بوابات الريبو بتطلّع ظرف فعلاً، واللي مابتطلّعش ظرف بتوقف.
  ٣. تكرار على مسار النشر: نفس المفتاح مرتين = تنفيذ مرة واحدة.
  ٤. تدريب القاطع: ٣ فشل متعمد على مسار النشر → يفتح، العنصر يركن في
     DEAD_LETTER بـnext_retry_ts، الـcooldown ٦ ساعات، والدورة اللي بعدها
     بتجرّب probe واحد بس.
  ٥. ظروف بايظة متعمدة: كل واحدة لازم تترفض.

    python3 tools/failclosed_selftest.py
    python3 tools/failclosed_selftest.py --json

كود الخروج: ٠ كل اللي المفروض يترفض اترفض · ٣ طبقة عدّت حاجة بايظة.
"""
import argparse
import datetime
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import handoff  # noqa: E402

T0 = datetime.datetime(2026, 12, 30, 0, 0, tzinfo=datetime.timezone.utc)
H = datetime.timedelta(hours=1)


def at(hours):
    return T0 + H * hours


def ok_fn(**checks):
    def fn():
        return {'status': 'ok', 'checks': checks or {'passed': True}, 'confidence': 1.0}
    return fn


def bad_fn(reason='رفع مرفوض: المزود رد 500', check='published'):
    def fn():
        return {'status': 'failed', 'checks': {check: False}, 'confidence': 1.0,
                'reasons': [reason]}
    return fn


class Counter(object):
    def __init__(self):
        self.n = 0

    def fn(self, inner):
        def call():
            self.n += 1
            return inner()
        return call


# ---------------------------------------------------------------- ١ وهمي

def mock_run(work):
    """ست بوابات بالترتيب، كلها تعدّي — والنشر مرة واحدة."""
    st_dir = os.path.join(work, 'mock')
    stages = ['source', 'claims', 'vo', 'label', 'sched', 'publish']
    pub = Counter()
    envs, prev = [], 'prev'
    for name in stages:
        st = handoff.Stage(name, st_dir)
        fn = pub.fn(ok_fn(**{name + '_ok': True})) if name == 'publish' else ok_fn(**{name + '_ok': True})
        env = st.run('cycle-mock', 'ep-mock', fn, from_stage=prev, to_stage=name)
        envs.append(env)
        if not handoff.may_advance(env):
            break
        prev = name
    errs = handoff.ErrorLog(st_dir).rows()
    dlq = handoff.DeadLetter(st_dir).rows()
    led = handoff.Ledger(st_dir).rows()
    good = (len(envs) == 6 and all(handoff.may_advance(e) for e in envs)
            and pub.n == 1 and not errs and not dlq
            and len([r for r in led if r.get('state') == 'ok']) == 6)
    return {'gate': 'mock_run', 'ok': good, 'stages': len(envs),
            'publish_executions': pub.n, 'errors': len(errs), 'dead_letters': len(dlq),
            'ledger_ok': len([r for r in led if r.get('state') == 'ok']),
            'detail': '٦ ظروف ok · النشر مرة واحدة · مفيش سجل خطأ' if good else 'الترتيب مش ماشي'}


# ---------------------------------------------------------------- ٢ ربط حقيقي

def wiring_real_gates(work):
    """بوابات الريبو نفسها: ظرف فعلي، وبوابة بترجع كود ٠ من غير ظرف بتوقف."""
    st_dir = os.path.join(work, 'wiring')
    good = os.path.join(work, 'ep-ok')
    os.makedirs(good, exist_ok=True)
    with open(os.path.join(good, 'lines.txt'), 'w', encoding='utf-8') as fh:
        fh.write('العزم كان ألفين وتمانية لفة.\n')
    with open(os.path.join(good, 'sources.csv'), 'w', encoding='utf-8') as fh:
        fh.write('line,kind,text,url,ar\n1,أرشيف,Mercedes-Benz 600 archive,'
                 'https://mercedes-benz-publicarchive.com/marsClassic/en/instance/ko/600.xhtml?oid=5054,'
                 'العزم كان ألفين وتمانية لفة\n')
    bad = os.path.join(work, 'ep-bad')
    os.makedirs(bad, exist_ok=True)
    with open(os.path.join(bad, 'lines.txt'), 'w', encoding='utf-8') as fh:
        fh.write('العزم كان ألفين وتمانية لفة.\n')
    with open(os.path.join(bad, 'sources.csv'), 'w', encoding='utf-8') as fh:
        fh.write('line,kind,text,url,ar\n1,أرشيف,archive,'
                 'https://example.invalid/x,\n')
    # بوابة بترجع ٠ وبتكتبش ظرف — هي الحالة اللي كانت بتعدّي في الـCI
    silent = os.path.join(work, 'silent_gate.py')
    with open(silent, 'w', encoding='utf-8') as fh:
        fh.write('import sys\nprint("كل حاجة تمام")\nsys.exit(0)\n')

    def run(args):
        p = subprocess.run([sys.executable, os.path.join(HERE, 'gate_envelope.py')]
                           + args + ['--json', '--state-dir', st_dir],
                           capture_output=True, text=True, cwd=REPO)
        try:
            envs = json.loads(p.stdout)
        except ValueError:
            envs = [{'status': 'unparsed', 'rc': p.returncode, 'err': p.stderr[-300:]}]
        return p.returncode, envs[-1] if envs else {}

    rc_sched, e_sched = run(['--gate', 'sched', '--cycle', 'c-wire', '--item', 'sched'])
    rc_good, e_good = run(['--gate', 'source', '--ep', good, '--cycle', 'c-wire', '--item', 'ep-ok'])
    rc_bad, e_bad = run(['--gate', 'source', '--ep', bad, '--cycle', 'c-wire', '--item', 'ep-bad'])
    # البوابة الساكنة: بنشغّلها من خلال نفس المسار بضبط GATES مؤقتاً
    import gate_envelope
    saved = gate_envelope.GATES.get('claims')
    gate_envelope.GATES['claims'] = ('../%s' % os.path.relpath(silent, REPO), [], [])
    st = handoff.Stage('claims', st_dir)
    e_silent = st.run('c-wire', 'silent',
                      lambda: gate_envelope.run_gate('claims', [sys.executable, silent],
                                                     'c-wire', 'silent', 'prev'),
                      from_stage='prev', to_stage='claims')
    gate_envelope.GATES['claims'] = saved

    checks = {
        'sched_ok': rc_sched == 0 and e_sched.get('status') == 'ok',
        'source_good_ok': rc_good == 0 and e_good.get('status') == 'ok',
        'source_bad_blocked': rc_bad == 3 and e_bad.get('status') == 'blocked'
                              and bool(e_bad.get('reasons')),
        'silent_gate_blocked': not handoff.may_advance(e_silent)
                               and e_silent.get('checks', {}).get('envelope_present') is False,
    }
    return {'gate': 'wiring_real_gates', 'ok': all(checks.values()), 'checks': checks,
            'sched': {'rc': rc_sched, 'status': e_sched.get('status'),
                      'checks': e_sched.get('checks')},
            'source_good': {'rc': rc_good, 'status': e_good.get('status')},
            'source_bad': {'rc': rc_bad, 'status': e_bad.get('status'),
                           'reasons': (e_bad.get('reasons') or [])[:2]},
            'silent_gate': {'status': e_silent.get('status'),
                            'reasons': (e_silent.get('reasons') or [])[:2]}}


# ---------------------------------------------------------------- ٣ التكرار

def idempotency_publish(work):
    """مسار النشر: نفس المفتاح ٣ مرات = تنفيذ واحد، ومفتاح نصّ التنفيذ بيوقف."""
    st_dir = os.path.join(work, 'idem')
    st = handoff.Stage('publish', st_dir)
    pub = Counter()
    args = dict(from_stage='label', to_stage='publish')
    e1 = st.run('c-idem', 'ep1', pub.fn(ok_fn(published=True)),
                idempotency_key='ep1-pub', now=at(0), **args)
    e2 = st.run('c-idem', 'ep1', pub.fn(ok_fn(published=True)),
                idempotency_key='ep1-pub', now=at(0.5), **args)
    e3 = st.run('c-idem', 'ep1', pub.fn(ok_fn(published=True)),
                idempotency_key='ep1-pub', now=at(1), **args)
    # أثر مجهول: مفتاح اتسجل inflight وماخلصش → ممنوع التنفيذ
    st.ledger.put('ep2-pub', 'inflight', cycle_id='c-idem', item_id='ep2')
    e4 = st.run('c-idem', 'ep2', pub.fn(ok_fn(published=True)),
                idempotency_key='ep2-pub', now=at(2), **args)
    checks = {
        'first_ok': handoff.may_advance(e1) and not e1.get('replayed'),
        'second_replay': e2.get('replayed') is True and e2.get('executed') is False,
        'third_replay': e3.get('replayed') is True,
        'single_execution': pub.n == 1,
        'inflight_blocked': not handoff.may_advance(e4) and e4.get('executed') is False,
    }
    return {'gate': 'idempotency_publish', 'ok': all(checks.values()), 'checks': checks,
            'attempts': 4, 'executions': pub.n, 'replays': int(e2.get('replayed') is True)
            + int(e3.get('replayed') is True),
            'inflight_reason': (e4.get('reasons') or [''])[0][:80]}


# ---------------------------------------------------------------- ٤ التدريب

def breaker_drill(work):
    """٣ فشل متعمد على مسار النشر: يفتح، يركن، يحسب الـcooldown، وبعدها probe واحد."""
    st_dir = os.path.join(work, 'drill')
    st = handoff.Stage('publish', st_dir)
    pub = Counter()
    args = dict(from_stage='label', to_stage='publish')
    seen = []

    # ٣ فشل متتالي
    for i in range(3):
        env = st.run('c-drill', 'p%d' % i, pub.fn(bad_fn()), now=at(i * 0.1), **args)
        seen.append({'item': 'p%d' % i, 'status': env['status'],
                     'cf': env['breaker']['consecutive_failures'],
                     'state': env['breaker']['state'],
                     'executed': env['executed']})
    b = st.breaker.snapshot(at(0.3))
    opened_at = at(0.2)
    next_probe = handoff.parse_ts(b['next_probe_at'])
    cooldown_ok = (b['state'] == 'open' and b['cooldown_hours'] == 6
                   and abs((next_probe - opened_at).total_seconds() - 6 * 3600) < 1)
    dlq_after_open = handoff.DeadLetter(st_dir).rows()
    parked = [r for r in dlq_after_open if r['item_id'] == 'p2']
    parked_ok = bool(parked) and parked[-1]['next_retry_ts'] == b['next_probe_at'] \
        and parked[-1]['retry_kind'] == 'after_cooldown'

    # محاولة جوه الـcooldown: لازم تترفض من غير تنفيذ
    exec_before = pub.n
    e_blocked = st.run('c-drill', 'p3', pub.fn(bad_fn()), now=at(1), **args)
    blocked_ok = (not handoff.may_advance(e_blocked) and e_blocked['executed'] is False
                  and pub.n == exec_before)

    # بعد الـcooldown: probe واحد بس
    t_probe = next_probe
    allow1, why1 = st.breaker.allow(t_probe)
    allow2, why2 = st.breaker.allow(t_probe)
    single_probe = allow1 is True and why1 == 'probe' and allow2 is False \
        and why2 == 'probe_in_flight'
    # والـStage نفسه مايعدّيش عنصر تاني والـprobe طاير
    e_second = st.run('c-drill', 'p4', pub.fn(bad_fn()), now=t_probe, **args)
    stage_respects_probe = (not handoff.may_advance(e_second)
                            and e_second['executed'] is False
                            and 'probe_in_flight' in ' '.join(e_second.get('reasons') or []))
    # الـprobe نفسه بيفشل → يفتح تاني بـcooldown مضاعف
    st.breaker.record(False, t_probe, reason='probe فشل')
    b2 = st.breaker.snapshot(t_probe)
    backoff_ok = b2['state'] == 'open' and b2['cooldown_hours'] == 12
    next2 = handoff.parse_ts(b2['next_probe_at'])
    backoff_ok = backoff_ok and abs((next2 - t_probe).total_seconds() - 12 * 3600) < 1

    # الدورة اللي بعدها: probe ناجح → closed والعدّاد بيرجع صفر
    e_probe_ok = st.run('c-drill', 'p5', pub.fn(ok_fn(published=True)), now=next2, **args)
    b3 = st.breaker.snapshot(next2)
    close_ok = (handoff.may_advance(e_probe_ok) and b3['state'] == 'closed'
                and b3['consecutive_failures'] == 0 and b3['cooldown_hours'] == 6)

    errs = handoff.ErrorLog(st_dir).rows()
    dlq = handoff.DeadLetter(st_dir).rows()
    checks = {
        'opens_after_three': cooldown_ok,
        'parked_in_dead_letter': parked_ok,
        'no_execution_during_cooldown': blocked_ok,
        'one_probe_in_half_open': single_probe,
        'stage_respects_probe': stage_respects_probe,
        'probe_fail_doubles_cooldown': backoff_ok,
        'probe_success_closes': close_ok,
        'errors_logged': len(errs) >= 5 and
        {'gate_rejected', 'circuit_open'} <= {r['reason_code'] for r in errs},
        'dead_letter_has_times': all(r.get('next_retry_ts') or r.get('retry_kind') == 'after_fix'
                                     for r in dlq),
    }
    return {'gate': 'breaker_drill', 'ok': all(checks.values()), 'checks': checks,
            'failures': seen,
            'opened': {'state': b['state'], 'cooldown_hours': b['cooldown_hours'],
                       'next_probe_at': b['next_probe_at'],
                       'hours_to_probe': round((next_probe - opened_at).total_seconds() / 3600, 3)},
            'cooldown_block': {'executed': e_blocked['executed'],
                               'status': e_blocked['status'],
                               'blocked_until': e_blocked.get('blocked_until')},
            'probe': {'first': [allow1, why1], 'second': [allow2, why2],
                      'stage_second_item': [e_second['status'], e_second['executed']]},
            'backoff_after_probe_fail': {'state': b2['state'],
                                         'cooldown_hours': b2['cooldown_hours'],
                                         'next_probe_at': b2['next_probe_at']},
            'closed_after_success': {'state': b3['state'],
                                     'consecutive_failures': b3['consecutive_failures'],
                                     'cooldown_hours': b3['cooldown_hours']},
            'publish_executions': pub.n,
            'error_log_rows': len(errs), 'dead_letter_rows': len(dlq)}


# ---------------------------------------------------------------- ٥ ظروف بايظة

def negative_envelopes(work):
    """كل ظرف بايظ متعمد لازم يترفض — وكمان الـStage لازم يوقفه بنفسه."""
    cases = []

    def case(name, env, want_well_formed=False):
        reasons = handoff.well_formed(env) if want_well_formed else handoff.validate(env)
        cases.append({'case': name, 'rejected': bool(reasons),
                      'reasons': reasons[:2]})

    base = dict(cycle_id='c-neg', item_id='x', from_stage='a', to_stage='b')

    e = handoff.make_envelope(status='ok', checks={'src': False}, **base)
    case('check False مع status=ok', e)
    e = handoff.make_envelope(status='ok', checks={'src': 1}, **base)
    case('check = 1 (مش True بالحرف)', e)
    e = handoff.make_envelope(status='ok', checks={'src': True}, confidence=0.74, **base)
    case('confidence 0.74', e)
    e = handoff.make_envelope(status='maybe', checks={'src': True}, **base)
    case('status مش من الثلاثة', e, want_well_formed=True)
    e = handoff.make_envelope(status='ok', checks={}, **base)
    case('ok من غير أي فحص', e)
    e = handoff.make_envelope(status='blocked', checks={'src': False}, reasons=[], **base)
    case('رفض من غير سبب', e, want_well_formed=True)
    e = handoff.make_envelope(status='ok', checks={'src': True}, **base)
    e.pop('idempotency_key')
    case('ظرف من غير idempotency_key', e, want_well_formed=True)

    # والـStage: بوابة بتقول ok وفيها فحص False لازم تترفض وتتركن
    st_dir = os.path.join(work, 'neg')
    st = handoff.Stage('source', st_dir)
    env = st.run('c-neg', 'ep-x',
                 lambda: {'status': 'ok', 'checks': {'src': False}, 'confidence': 1.0},
                 from_stage='prev', to_stage='source', now=at(0))
    # e78a279: البوابة اللي بترفض من غير ولا سبب بترجع `failed` مش `blocked` —
    # الحكم اللي مابيقولش ليه عطل في الأداة، واللي بيقرا بيخمّن. الاختبار كان لسه
    # متوقع `blocked`، فالسلوك الصح هو الأساس والاختبار بيتغيّر مش العكس.
    stage_stops = (not handoff.may_advance(env) and env['status'] == 'failed'
                   and env.get('invalid') is True
                   and bool(env.get('reasons'))
                   and env.get('checks', {}).get('verdict_has_reason') is False
                   and any(r['item_id'] == 'ep-x' for r in handoff.DeadLetter(st_dir).rows()))
    return {'gate': 'negative_envelopes', 'ok': all(c['rejected'] for c in cases) and stage_stops,
            'cases': cases, 'stage_stops_ok_claim': stage_stops,
            'rejected': sum(1 for c in cases if c['rejected']), 'total': len(cases)}


CHECKS = [mock_run, wiring_real_gates, idempotency_publish, breaker_drill, negative_envelopes]


def format_row(r):
    if r.get('ok'):
        return 'عدّى', ''
    bad = [k for k, v in (r.get('checks') or {}).items() if v is not True]
    if r.get('cases'):
        bad += [c['case'] for c in r['cases'] if not c['rejected']]
    if not bad and r.get('error'):
        bad = [r['error'][:120]]
    return 'فشل', '، '.join(bad[:5])


def main():
    ap = argparse.ArgumentParser(description='اختبار طبقة الفشل مايعديش')
    ap.add_argument('--json', action='store_true')
    ap.add_argument('--keep', action='store_true', help='سيب مجلد الحالة للمراجعة')
    ap.add_argument('--state-root', default='', help='مجلد الحالة (للـCI: يتآرشف)')
    a = ap.parse_args()
    if a.state_root:
        os.makedirs(a.state_root, exist_ok=True)
        work = tempfile.mkdtemp(prefix='run-', dir=a.state_root)
    else:
        work = tempfile.mkdtemp(prefix='failclosed_')
    rows = []
    try:
        for fn in CHECKS:
            try:
                rows.append(fn(work))
            except Exception as e:  # noqa: BLE001
                rows.append({'gate': fn.__name__, 'ok': False,
                             'error': '%s: %s' % (type(e).__name__, str(e)[:300])})
        bad = [r for r in rows if not r.get('ok')]
        if a.json:
            print(json.dumps({'checks': rows, 'failed': len(bad), 'work': work},
                             ensure_ascii=False, indent=1))
        else:
            for r in rows:
                st, detail = format_row(r)
                print('  %-22s %-4s %s' % (r['gate'], st, detail))
            d = [r for r in rows if r['gate'] == 'breaker_drill']
            if d:
                x = d[0]
                print('\n  تدريب القاطع: ٣ فشل → %s · cooldown %s ساعة · probe بعد %s ساعة'
                      % (x['opened']['state'], x['opened']['cooldown_hours'],
                         x['opened']['hours_to_probe']))
                print('  جوه الـcooldown: %s (تنفيذ=%s) · probe تاني=%s · بعد فشل الـprobe: %s ساعة'
                      % (x['cooldown_block']['status'], x['cooldown_block']['executed'],
                         x['probe']['second'][1], x['backoff_after_probe_fail']['cooldown_hours']))
                print('  بعد نجاح الـprobe: %s · فشل متتالي=%s · ERROR_LOG %d · DEAD_LETTER %d'
                      % (x['closed_after_success']['state'],
                         x['closed_after_success']['consecutive_failures'],
                         x['error_log_rows'], x['dead_letter_rows']))
            print('\n%d اختبار · %d فشل' % (len(rows), len(bad)))
            print('حالة التشغيل: %s' % work)
        return 3 if bad else 0
    finally:
        if not a.keep and not a.json and not a.state_root:
            shutil.rmtree(work, ignore_errors=True)


if __name__ == '__main__':
    sys.exit(main())
