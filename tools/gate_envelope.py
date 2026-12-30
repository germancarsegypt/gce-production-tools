#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""الـrunner: بيشغّل بوابة موجودة، وبيحوّل نتيجتها لظرف، وبيطبّق الحكم.

الفرق بينه وبين إنك تنادي البوابة على طول: الترتيب. **القاطع والتكرار بيتقاسوا
قبل التنفيذ**، والظرف بيتحكم عليه بعده. بوابة رجعت ٠ ومفيش ظرف = واقفة (الفشل
مايعديش)، وبوابة رجعت ظرف فيه فحص False وstatus=ok = واقفة كمان.

    python3 tools/gate_envelope.py --gate source --ep queue/ep47 --cycle c1 --item ep47
    python3 tools/gate_envelope.py --chain source,sched --ep queue/ep47 --cycle c1
    python3 tools/gate_envelope.py --gate label --ep queue/ep47 -- --manifest caps.tsv

الظروف والحالة بيتكتبوا في `--state-dir` (افتراضي `state/`): ERROR_LOG.jsonl ·
DEAD_LETTER.jsonl · IDEMPOTENCY.jsonl · breakers/*.json

كود الخروج: ٠ الظرف ok وسليم · ٣ رفض/معلّق · ٢ استخدام غلط.
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import handoff  # noqa: E402

PY = sys.executable
REPO = os.path.dirname(HERE)

# البوابات الحقيقية في الريبو. كل واحدة: (سكربت، وسائط ثابتة، وسيط العنصر).
GATES = {
    'source':       ('source_gate.py',    [], ['--ep', '{ep}']),
    'source_fetch': ('source_gate.py',    ['--check-http', '--verify-quote'], ['--ep', '{ep}']),
    'claims':       ('claim_check.py',    [], ['--claims', '{ep}/claims.txt']),
    'vo':           ('vo_manifest.py',    ['--verify'], ['{ep}']),
    'label':        ('caption_check.py',  [], ['--manifest', '{ep}/captions.tsv']),
    'sched':        ('sched_gate.py',     [], []),
    'publish':      ('publish_pack.py',   [], ['--episode', '{ep}']),
}
CHAIN_ORDER = ['source', 'claims', 'vo', 'label', 'sched', 'publish']


def build_cmd(gate, ep, extra):
    script, fixed, item_args = GATES[gate]
    cmd = [PY, os.path.join(HERE, script)] + fixed
    cmd += [a.replace('{ep}', ep or '') for a in item_args]
    return cmd + list(extra or [])


def run_gate(gate, cmd, cycle, item, from_stage, timeout=1800):
    """ينفّذ البوابة ويرجّع ظرفها. البوابة اللي مابتكتبش ظرف = واقفة."""
    out = os.path.join(tempfile.mkdtemp(prefix='gce-env-'), 'envelope.json')
    env = dict(os.environ)
    env.update({'GCE_ENVELOPE_OUT': out, 'GCE_CYCLE_ID': cycle,
                'GCE_ITEM_ID': item, 'GCE_FROM_STAGE': from_stage or 'prev',
                'PYTHONIOENCODING': 'utf-8'})
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                           env=env, cwd=REPO)
        rc, so, se = p.returncode, p.stdout or '', p.stderr or ''
    except subprocess.TimeoutExpired:
        rc, so, se = 124, '', 'timeout بعد %d ثانية' % timeout

    got = None
    if os.path.isfile(out):
        try:
            with open(out, encoding='utf-8') as fh:
                got = json.load(fh)
        except ValueError:
            got = None
    if not isinstance(got, dict):
        got = handoff.make_envelope(cycle, item, from_stage or 'prev', gate,
                                    status='blocked', checks={'envelope_present': False},
                                    confidence=0.0,
                                    reasons=['البوابة %s مارجّعتش ظرف (كود خروج %s)'
                                             % (gate, rc)])
    got['exit_code'] = rc
    got['gate'] = gate
    got['gate_stderr_tail'] = se[-600:]
    got['gate_stdout_tail'] = so[-600:]

    # تعارض بين كود الخروج والظرف: الظرف هو الحكم، والتعارض بيوقف
    if got.get('status') == 'ok' and rc != 0:
        got['status'] = 'blocked'
        got.setdefault('checks', {})['exit_code_zero'] = False
        got.setdefault('reasons', []).append('الظرف قال ok والبواية خرجت بـ%s' % rc)
    if got.get('status') != 'ok' and rc == 0:
        got.setdefault('reasons', []).append('البوابة خرجت ٠ بس ظرفها %s — الظرف هو الحكم'
                                             % got.get('status'))
    return got


def run_one(gate, ep, cycle, item, state_dir, from_stage='', extra=None, now=None,
            key_scope=''):
    """بوابة واحدة بظرفها.

    `key_scope` بيفصل مفتاح البوابة عن مفتاح القسم اللي بيلفّها. من غيره، قسم
    `publish` بيلفّ `Stage('publish')` وبيتادى جواه `run_one('publish')` — نفس
    المفتاح بالظبط، فالبوابة بتقرا صف `inflight` اللي القسم لسه كاتبه وتقول
    «الأثر مش معروف» وترفض. يعني الحاجز كان بيقفل نفسه. (٣٠ ديسمبر)
    """
    st = handoff.Stage(gate, state_dir, now=now)
    key = handoff.idem_key(cycle, item or 'local', gate + (':' + key_scope if key_scope else ''))
    cmd = build_cmd(gate, ep, extra)
    env = st.run(cycle_id=cycle, item_id=item or 'local', from_stage=from_stage or 'prev',
                 to_stage=gate, idempotency_key=key,
                 fn=lambda: run_gate(gate, cmd, cycle, item or 'local', from_stage or 'prev'))
    env['cmd'] = ' '.join(os.path.basename(c) if i == 1 else c for i, c in enumerate(cmd))
    return env


def main():
    ap = argparse.ArgumentParser(description='تشغيل بوابة وظرفها والحكم عليها')
    ap.add_argument('--gate', choices=sorted(GATES))
    ap.add_argument('--chain', default='', help='بوابات بالترتيب مفصولة بفاصلة')
    ap.add_argument('--ep', default='')
    ap.add_argument('--cycle', default='')
    ap.add_argument('--item', default='')
    ap.add_argument('--from-stage', default='')
    ap.add_argument('--state-dir', default=os.environ.get('GCE_STATE_DIR', 'state'))
    ap.add_argument('--json', action='store_true')
    ap.add_argument('rest', nargs=argparse.REMAINDER)
    a = ap.parse_args()

    extra = [x for x in a.rest if x != '--']
    gates = [g.strip() for g in a.chain.split(',') if g.strip()] or ([a.gate] if a.gate else [])
    if not gates:
        print('محتاج --gate أو --chain', file=sys.stderr)
        return 2
    if any(g not in GATES for g in gates):
        print('بوابة مش معروفة: %s (المعروف: %s)'
              % (','.join(g for g in gates if g not in GATES), ','.join(sorted(GATES))),
              file=sys.stderr)
        return 2
    cycle = a.cycle or 'cycle-%s' % os.environ.get('GITHUB_RUN_ID', 'local')
    item = a.item or a.ep or 'local'

    envs, prev = [], 'prev'
    for g in gates:
        env = run_one(g, a.ep, cycle, item, a.state_dir, from_stage=prev, extra=extra)
        envs.append(env)
        if not handoff.may_advance(env):
            # مفيش تقدّم بدون status=ok: الباقي في السلسلة مايتشغّلش
            break
        prev = g

    if a.json:
        print(json.dumps(envs, ensure_ascii=False, indent=1))
    else:
        for e in envs:
            print('%-12s %-8s %s%s' % (e.get('to'), e.get('status'),
                                       'ظرف سليم' if not handoff.well_formed(e) else 'ظرف ناقص',
                                       ' · متكرر' if e.get('replayed') else ''))
            for r in (e.get('reasons') or [])[:6]:
                print('    - ' + r)
    return 0 if envs and handoff.may_advance(envs[-1]) else 3


if __name__ == '__main__':
    sys.exit(main())
