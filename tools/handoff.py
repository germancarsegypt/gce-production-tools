#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""handoff — الظرف اللي بيحكم بين البوابات، وقاطع الدورة، والسجل اللي مابيغلطش.

القاعدة اللي بتحكم الملف ده: **البوابة اللي بترجّع كود خروج بس مش بوابة.** كود
الخروج بيقول «رفضت» ومابيقولش ليه ولا على أنهي فحص ولا على أنهي عنصر، فاللي بعدها
بيمشي على عماه. الظرف (`envelope`) بيقول كل حاجة في سطر واحد:

    {cycle_id, item_id, idempotency_key, from, to, status,
     artifact, checks, confidence, cost_usd, latency_ms}

والحكم فيه **مش رأي**: أي `check` مش `True` بالحرف = رفض · `confidence` أقل من
٠٫٧٥ = رفض · `status` لازم تكون واحدة من `ok`/`blocked`/`failed` · ومفيش تقدّم
للبوابة اللي بعدها غير بـ`status=ok`. كل رفض بيتكتب في `ERROR_LOG` بسببه، والعنصر
المعلّق بيروح `DEAD_LETTER` ومعاه `next_retry_ts` — **مفيش انتظار جوه التنفيذ**:
الدورة بترجع فوراً، والعنصر بيرجع في الدورة اللي بعدها.

    from handoff import Stage, make_envelope
    st = Stage('publish', state_dir='/tmp/gce-state')
    env = st.run(cycle_id='c1', item_id='ep47', from_stage='label',
                 to_stage='publish', fn=publish_once, idempotency_key='ep47-pub')

من سطر الأوامر (للتشخيص، مش للتنفيذ):

    python3 tools/handoff.py state  --state-dir /tmp/gce-state
    python3 tools/handoff.py dlq    --state-dir /tmp/gce-state
    python3 tools/handoff.py errors --state-dir /tmp/gce-state

أكواد الخروج (RULES 42): ٠ نضيف · ٢ استخدام غلط · ٣ فيه حاجة معلّقة.
"""
import argparse
import datetime
import fcntl
import hashlib
import json
import os
import sys
import time

STATUSES = ('ok', 'blocked', 'failed')
MIN_CONFIDENCE = 0.75
REQUIRED = ('cycle_id', 'item_id', 'idempotency_key', 'from', 'to', 'status',
            'artifact', 'checks', 'confidence', 'cost_usd', 'latency_ms')
FAIL_THRESHOLD = 3          # ٣ فشل متتالي بيفتح القاطع
COOLDOWN_BASE_H = 6         # أول فتح: ٦ ساعات
COOLDOWN_CAP_H = 48         # السقف: ٤٨ ساعة


def _now():
    return datetime.datetime.now(datetime.timezone.utc)


def iso(dt):
    return dt.astimezone(datetime.timezone.utc).replace(microsecond=0).isoformat()


def parse_ts(s):
    if not s:
        return None
    return datetime.datetime.fromisoformat(s.replace('Z', '+00:00'))


# صف `inflight` بلا صلاحية سجن: أي عملية تموت في نصها (timeout · kill · رن بيتقطع)
# بتقفل العنصر للأبد. أطول دورة اتشافت ٩د١٤ث، فالسقف ضعفها. بعد كده الصف
# بيتعلّم `stale` ويتنفّذ من جديد — مش بيتشال، عشان يفضل في السجل. (٣٠ ديسمبر)
INFLIGHT_MAX_AGE_MIN = int(os.environ.get('GCE_INFLIGHT_MAX_AGE_MIN', '20'))


def inflight_age_min(ts):
    """عمر صف inflight بالدقايق، أو None لو الوقت مش مقروء."""
    t = parse_ts(ts)
    if not t:
        return None
    return (datetime.datetime.now(datetime.timezone.utc) - t).total_seconds() / 60.0


def idem_key(*parts):
    """مفتاح ثابت لنفس (دورة، عنصر، مرحلة) — نفس المدخل = نفس المفتاح."""
    raw = '\x1f'.join(str(p) for p in parts)
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()[:24]


# ---------------------------------------------------------------- الظرف نفسه

def make_envelope(cycle_id, item_id, from_stage, to_stage, status='ok',
                  artifact='', checks=None, confidence=1.0, cost_usd=0.0,
                  latency_ms=0, idempotency_key=None, reasons=None, **extra):
    env = {
        'cycle_id': cycle_id,
        'item_id': item_id,
        'idempotency_key': idempotency_key or idem_key(cycle_id, item_id, to_stage),
        'from': from_stage,
        'to': to_stage,
        'status': status,
        'artifact': artifact or '',
        'checks': dict(checks or {}),
        'confidence': float(confidence),
        'cost_usd': float(cost_usd or 0.0),
        'latency_ms': int(latency_ms or 0),
        'reasons': list(reasons or []),
    }
    env.update(extra)
    return env


def well_formed(env):
    """مشاكل الشكل بس: مفاتيح ناقصة، نوع غلط، status مش معروف، رفض من غير سبب.

    دي عيوب في الظرف نفسه — مش رفض من البوابة. الرفض ليه status مش ok.
    """
    bad = []
    if not isinstance(env, dict):
        return ['الظرف مش قاموس (%s)' % type(env).__name__]
    for k in REQUIRED:
        if k not in env:
            bad.append('ناقص: %s' % k)
    if bad:
        return bad
    if env.get('status') not in STATUSES:
        bad.append('status مش من %s: %r' % ('/'.join(STATUSES), env.get('status')))
    if not isinstance(env.get('checks'), dict):
        bad.append('checks لازم تكون قاموس فحص→True/False، جات %s'
                   % type(env.get('checks')).__name__)
    try:
        float(env.get('confidence'))
    except (TypeError, ValueError):
        bad.append('confidence مش رقم: %r' % (env.get('confidence'),))
    for k in ('cost_usd', 'latency_ms'):
        v = env.get(k)
        if not isinstance(v, (int, float)) or isinstance(v, bool) or v < 0:
            bad.append('%s لازم رقم ≥ ٠، جات %r' % (k, v))
    for k in ('cycle_id', 'item_id', 'idempotency_key', 'from', 'to'):
        v = env.get(k)
        if not isinstance(v, str) or not v.strip():
            bad.append('%s فاضي أو مش نص: %r' % (k, v))
    if env.get('status') != 'ok' and not env.get('reasons'):
        bad.append('رفض من غير سبب — ERROR_LOG هيتكتب فاضي ومحدش هيعرف ليه')
    return bad


def validate(env):
    """(أسباب الرفض) — قايمة فاضية معناها الظرف سليم. مفيش رأي هنا: قواعد بس."""
    bad = well_formed(env)
    if bad:
        return bad

    st = env.get('status')
    checks = env.get('checks')
    # `is True` بالحرف: ١ و'yes' و[١] مش فحص ناجح. الفحص اللي مش True = رفض.
    not_true = [k for k, v in checks.items() if v is not True]
    if not_true:
        bad.append('فحوصات مش True: %s' % '، '.join(sorted(not_true)[:6]))
    # ظرف من غير فحص = «عدّى» من غير حكم. البوابة اللي مابتفحصش مش بوابة.
    if st == 'ok' and not checks:
        bad.append('status=ok من غير أي فحص — مفيش حكم يتعتمد عليه')

    try:
        conf = float(env.get('confidence'))
    except (TypeError, ValueError):
        conf = None
    if conf is not None and conf < MIN_CONFIDENCE:
        bad.append('confidence %.2f أقل من %.2f' % (conf, MIN_CONFIDENCE))
    return bad


def may_advance(env):
    """التقدّم مسموح بـstatus=ok وظرف سليم بس. أي حاجة تانية = واقف."""
    return env.get('status') == 'ok' and not validate(env)


def failed_checks(env):
    checks = env.get('checks') if isinstance(env.get('checks'), dict) else {}
    return sorted(k for k, v in checks.items() if v is not True)


# ---------------------------------------------------------------- الملفات

class _Jsonl(object):
    """ملف JSONL بيتكتب تحت قفل — قراءتين في نفس اللحظة مابيضيعوش سطر."""

    def __init__(self, path):
        self.path = path
        d = os.path.dirname(path)
        if d:
            os.makedirs(d, exist_ok=True)

    def append(self, row):
        line = json.dumps(row, ensure_ascii=False, sort_keys=True) + '\n'
        with open(self.path, 'a', encoding='utf-8') as fh:
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
            try:
                fh.write(line)
                fh.flush()
                os.fsync(fh.fileno())
            finally:
                fcntl.flock(fh.fileno(), fcntl.LOCK_UN)

    def rows(self):
        if not os.path.isfile(self.path):
            return []
        out = []
        with open(self.path, encoding='utf-8') as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    out.append(json.loads(line))
                except ValueError:
                    out.append({'unreadable': line[:200]})
        return out


def _atomic_json(path, obj):
    d = os.path.dirname(path)
    if d:
        os.makedirs(d, exist_ok=True)
    tmp = path + '.tmp.%d' % os.getpid()
    with open(tmp, 'w', encoding='utf-8') as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=1, sort_keys=True)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


class ErrorLog(object):
    """كل رفض بيتكتب هنا بسببه. الرفض اللي مش متسجل = رفض ضاع."""

    def __init__(self, state_dir):
        self.f = _Jsonl(os.path.join(state_dir, 'ERROR_LOG.jsonl'))

    def reject(self, env, reasons, reason_code='rejected'):
        row = {
            'ts': iso(_now()),
            'cycle_id': env.get('cycle_id'),
            'item_id': env.get('item_id'),
            'stage': env.get('to') or env.get('stage'),
            'from': env.get('from'),
            'status': env.get('status'),
            'reason_code': reason_code,
            'reasons': list(reasons or []),
            'failed_checks': failed_checks(env),
            'confidence': env.get('confidence'),
            'idempotency_key': env.get('idempotency_key'),
        }
        self.f.append(row)
        return row

    def rows(self):
        return self.f.rows()


class DeadLetter(object):
    """العنصر المعلّق بيتركن هنا بـnext_retry_ts — وماحدش بينام مستنيه."""

    def __init__(self, state_dir):
        self.f = _Jsonl(os.path.join(state_dir, 'DEAD_LETTER.jsonl'))

    def park(self, env, reasons, next_retry_ts=None, retry_kind='after_fix',
             reason_code='parked'):
        row = {
            'ts': iso(_now()),
            'cycle_id': env.get('cycle_id'),
            'item_id': env.get('item_id'),
            'stage': env.get('to'),
            'status': env.get('status'),
            'reason_code': reason_code,
            'reasons': list(reasons or []),
            'failed_checks': failed_checks(env),
            'next_retry_ts': next_retry_ts,
            'retry_kind': retry_kind,
            'idempotency_key': env.get('idempotency_key'),
            'artifact': env.get('artifact'),
        }
        self.f.append(row)
        return row

    def due(self, now=None):
        now = now or _now()
        out = []
        for r in self.f.rows():
            nxt = parse_ts(r.get('next_retry_ts'))
            if nxt is None or nxt <= now:
                out.append(r)
        return out

    def rows(self):
        return self.f.rows()


class Ledger(object):
    """دفتر التكرار: نفس المفتاح مرتين = نفس النتيجة، وممنوع تنفيذ مرتين.

    الحالة `inflight` مقصودة: لو العملية ماتت في نصها (نشر بدأ وماخلصش) المفتاح
    بيفضل مقفول — إعادة التنفيذ على أثر مجهول أخطر من الوقوف.
    """

    def __init__(self, state_dir):
        self.path = os.path.join(state_dir, 'IDEMPOTENCY.jsonl')
        self.f = _Jsonl(self.path)
        self.lock_path = os.path.join(state_dir, 'IDEMPOTENCY.lock')
        os.makedirs(state_dir, exist_ok=True)

    def _locked(self):
        fh = open(self.lock_path, 'a+')
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        return fh

    def get(self, key):
        hit = None
        for r in self.f.rows():
            if r.get('key') == key:
                hit = r
        return hit

    def put(self, key, state, **fields):
        row = {'key': key, 'state': state, 'ts': iso(_now())}
        row.update(fields)
        fh = self._locked()
        try:
            self.f.append(row)
        finally:
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
            fh.close()
        return row

    def rows(self):
        return self.f.rows()


# ---------------------------------------------------------------- القاطع

class Breaker(object):
    """closed → open (٣ فشل متتالي) → half_open (probe واحد) → closed.

    الـcooldown أسّي: ٦ ساعات، يتضاعف كل فتح، سقفه ٤٨. **مفيش sleep هنا**: الحالة
    بتتحسب من الساعة اللي بتتبعت، فالدورة اللي بعدها هي اللي بتفتح الـprobe.
    """

    def __init__(self, state_dir, name):
        self.name = name
        self.path = os.path.join(state_dir, 'breakers', '%s.json' % name)
        self.s = self._load()

    def _default(self):
        return {'name': self.name, 'state': 'closed', 'consecutive_failures': 0,
                'opens': 0, 'cooldown_hours': COOLDOWN_BASE_H, 'opened_at': None,
                'next_probe_at': None, 'probe': None, 'last_reason': '',
                'updated_at': iso(_now())}

    def _load(self):
        if os.path.isfile(self.path):
            try:
                with open(self.path, encoding='utf-8') as fh:
                    d = json.load(fh)
                base = self._default()
                base.update(d)
                return base
            except ValueError:
                pass
        return self._default()

    def _save(self):
        self.s['updated_at'] = iso(_now())
        _atomic_json(self.path, self.s)

    def tick(self, now=None):
        """open + الوقت عدّى = half_open. الحالة بتتقرا من الوقت، مش من مؤقت."""
        now = now or _now()
        if self.s['state'] == 'open':
            nxt = parse_ts(self.s.get('next_probe_at'))
            if nxt is not None and now >= nxt:
                self.s['state'] = 'half_open'
                self.s['probe'] = None
                self._save()
        return self.s['state']

    def allow(self, now=None):
        """(مسموح؟، السبب). في half_open بيدّي probe واحد بس — التاني بيترفض."""
        now = now or _now()
        self.tick(now)
        st = self.s['state']
        if st == 'closed':
            return True, 'closed'
        if st == 'open':
            return False, 'circuit_open'
        if st == 'half_open':
            if self.s.get('probe') is None:
                self.s['probe'] = {'token': idem_key(self.name, iso(now)),
                                   'started_at': iso(now)}
                self._save()
                return True, 'probe'
            return False, 'probe_in_flight'
        return False, 'state_unknown:%s' % st

    def record(self, ok, now=None, reason=''):
        now = now or _now()
        st = self.s['state']
        if st == 'open':
            return self.s          # مفيش تنفيذ والقاطع فاتح، فمفيش حكم يتسجل
        if st == 'half_open':
            self.s['probe'] = None
            if ok:
                self._close()
            else:
                self.s['consecutive_failures'] += 1
                self._open(now, reason or 'probe_failed')
            self._save()
            return self.s
        # closed
        if ok:
            self.s['consecutive_failures'] = 0
            self.s['last_reason'] = ''
        else:
            self.s['consecutive_failures'] += 1
            self.s['last_reason'] = reason
            if self.s['consecutive_failures'] >= FAIL_THRESHOLD:
                self._open(now, reason or 'failures')
        self._save()
        return self.s

    def _open(self, now, reason):
        self.s['state'] = 'open'
        self.s['opens'] += 1
        if self.s['opens'] == 1:
            self.s['cooldown_hours'] = COOLDOWN_BASE_H
        else:
            self.s['cooldown_hours'] = min(self.s['cooldown_hours'] * 2, COOLDOWN_CAP_H)
        self.s['opened_at'] = iso(now)
        self.s['next_probe_at'] = iso(now + datetime.timedelta(hours=self.s['cooldown_hours']))
        self.s['probe'] = None
        self.s['last_reason'] = reason

    def _close(self):
        self.s['state'] = 'closed'
        self.s['consecutive_failures'] = 0
        self.s['opens'] = 0
        self.s['cooldown_hours'] = COOLDOWN_BASE_H
        self.s['opened_at'] = None
        self.s['next_probe_at'] = None
        self.s['probe'] = None
        self.s['last_reason'] = ''

    def snapshot(self, now=None):
        self.tick(now)
        return dict(self.s)


# ---------------------------------------------------------------- التشغيل

class Stage(object):
    """بوابة واحدة بتشتغل بالترتيب: قاطع → تكرار → تنفيذ → ظرف → حكم → سجل."""

    def __init__(self, name, state_dir, now=None):
        self.name = name
        self.state_dir = state_dir
        os.makedirs(state_dir, exist_ok=True)
        self.breaker = Breaker(state_dir, name)
        self.ledger = Ledger(state_dir)
        self.errors = ErrorLog(state_dir)
        self.dlq = DeadLetter(state_dir)
        self.now = now

    def _clock(self, now=None):
        if now is not None:
            return now
        if self.now is not None:
            return self.now() if callable(self.now) else self.now
        return _now()

    def run(self, cycle_id, item_id, fn, from_stage, to_stage=None, idempotency_key=None,
            artifact='', confidence=1.0, now=None, dry_run=False):
        to_stage = to_stage or self.name
        now = self._clock(now)
        key = idempotency_key or idem_key(cycle_id, item_id, to_stage)

        def env_of(status, checks, reasons, **kw):
            return make_envelope(cycle_id, item_id, from_stage, to_stage, status=status,
                                 artifact=kw.pop('artifact', artifact), checks=checks,
                                 confidence=kw.pop('confidence', confidence),
                                 cost_usd=kw.pop('cost_usd', 0.0),
                                 latency_ms=kw.pop('latency_ms', 0),
                                 idempotency_key=key, reasons=reasons, **kw)

        # ١) القاطع
        allowed, why = self.breaker.allow(now)
        if not allowed:
            env = env_of('blocked', {'breaker_allow': False},
                         ['القاطع %s: %s' % (self.breaker.s['state'], why)])
            nxt = self.breaker.s.get('next_probe_at')
            env['breaker'] = self.breaker.snapshot(now)
            env['blocked_until'] = nxt
            env['executed'] = False
            self.errors.reject(env, env['reasons'], reason_code='circuit_open')
            self.dlq.park(env, env['reasons'], next_retry_ts=nxt,
                          retry_kind='after_cooldown', reason_code='circuit_open')
            return env

        # ٢) التكرار: نفس المفتاح = نفس النتيجة، من غير تنفيذ تاني
        prev = self.ledger.get(key)
        stale_note = None
        if prev:
            state = prev.get('state')
            if state == 'ok':
                env = env_of('ok', prev.get('checks') or {'replayed': True},
                             [], artifact=prev.get('artifact', artifact),
                             confidence=prev.get('confidence', confidence))
                env['replayed'] = True
                env['replayed_from'] = prev.get('ts')
                env['executed'] = False
                env['breaker'] = self.breaker.snapshot(now)
                return env
            if state == 'inflight':
                age = inflight_age_min(prev.get('ts'))
                if age is not None and age > INFLIGHT_MAX_AGE_MIN:
                    # أقدم من أي دورة ممكنة = العملية ماتت. يتعلّم stale (يفضل في
                    # السجل) والتنفيذ بيكمل — النظام بيتعافى لوحده.
                    if not dry_run:
                        self.ledger.put(key, 'failed', cycle_id=cycle_id,
                                        item_id=item_id, stage=to_stage,
                                        reasons=['stale inflight من %s (%.0f دقيقة)'
                                                 % (prev.get('ts'), age)])
                    stale_note = prev.get('ts')
                else:
                    # الدورة اللي سجّلت الصف بتتكتب في الرسالة: من غيرها مفيش طريقة
                    # أعرف إن الصف من نفس الدورة (يعني العملية ماتت في نصها) ولا من
                    # دورة قديمة (يعني الحاجز شغال صح). (٣٠ ديسمبر)
                    env = env_of('blocked', {'no_inflight': False},
                                 ['العنصر اتسجل %s وماخلصش (دورة %s · مرحلة %s) — '
                                  'الأثر مش معروف، إعادة التنفيذ ممنوعة'
                                  % (prev.get('ts'), prev.get('cycle_id') or '-',
                                     prev.get('stage') or '-')])
                    env['executed'] = False
                    env['breaker'] = self.breaker.snapshot(now)
                    self.errors.reject(env, env['reasons'], reason_code='inflight_unknown')
                    self.dlq.park(env, env['reasons'], next_retry_ts=None,
                                  retry_kind='manual', reason_code='inflight_unknown')
                    return env

        # ٣) التنفيذ
        if not dry_run:
            self.ledger.put(key, 'inflight', cycle_id=cycle_id, item_id=item_id,
                            stage=to_stage, from_stage=from_stage)
        t0 = time.monotonic()
        try:
            out = fn() or {}
        except Exception as e:  # noqa: BLE001
            out = {'status': 'failed', 'checks': {'no_exception': False},
                   'reasons': ['استثناء: %s: %s' % (type(e).__name__, str(e)[:300])]}
        latency_ms = int((time.monotonic() - t0) * 1000)

        # ٤) الظرف
        if isinstance(out, dict) and 'idempotency_key' in out and 'checks' in out:
            env = dict(out)
            env.setdefault('cycle_id', cycle_id)
            env.setdefault('item_id', item_id)
            env.setdefault('from', from_stage)
            env.setdefault('to', to_stage)
            env['latency_ms'] = int(env.get('latency_ms') or latency_ms)
            env['reasons'] = list(env.get('reasons') or [])
        else:
            env = env_of(out.get('status', 'ok'), out.get('checks') or {},
                         out.get('reasons') or [],
                         artifact=out.get('artifact', artifact),
                         confidence=out.get('confidence', confidence),
                         cost_usd=out.get('cost_usd', 0.0), latency_ms=latency_ms)
        env['executed'] = True
        had_reasons = bool(env.get('reasons') or [])
        if stale_note:
            env['stale_inflight'] = stale_note

        # ٥) الحكم — البوابة نفسها لو قالت ok، الفحص اللي فيه False بيوقّفها
        struct = well_formed(env)
        if struct:
            env['reasons'] = list(env.get('reasons') or []) + struct
            if env.get('status') not in STATUSES:
                env['status'] = 'failed'
            env['invalid'] = True
        elif env.get('status') == 'ok':
            problems = validate(env)
            if problems:
                env['status'] = 'blocked'
                env['reasons'] = list(env.get('reasons') or []) + problems
                env['invalid'] = True
        # حكم بلا سبب = عطل مسمّى في الأداة، مش رفض. الرفض اللي مابيقولش ليه
        # بيتقري عطل، واللي بيقرا بيخمّن — فبنفشل بصوت عالي ونسمّي المرحلة.
        if env.get('status') in ('blocked', 'failed') and not had_reasons:
            env['status'] = 'failed'
            env.setdefault('checks', {})['verdict_has_reason'] = False
            env['reasons'] = ['حكم بلا سبب: %s رجّع رفض من غير ولا سبب — ده عطل في '
                              'الأداة مش رفض' % to_stage]
            env['invalid'] = True

        ok = may_advance(env)
        self.breaker.record(ok, now, reason=('; '.join(env.get('reasons') or [])[:200]))
        env['breaker'] = self.breaker.snapshot(now)

        if ok:
            if not dry_run:
                self.ledger.put(key, 'ok', cycle_id=cycle_id, item_id=item_id,
                                stage=to_stage, checks=env.get('checks'),
                                artifact=env.get('artifact'),
                                confidence=env.get('confidence'))
            return env

        # ٦) الرفض: سجل + ركن في DEAD_LETTER
        code = 'circuit_open' if self.breaker.s['state'] == 'open' else (
            'invalid_envelope' if env.get('invalid') else 'gate_rejected')
        self.errors.reject(env, env.get('reasons') or [], reason_code=code)
        nxt = self.breaker.s.get('next_probe_at') if self.breaker.s['state'] == 'open' else None
        self.dlq.park(env, env.get('reasons') or [],
                      next_retry_ts=nxt,
                      retry_kind='after_cooldown' if nxt else 'after_fix',
                      reason_code=code)
        if not dry_run:
            self.ledger.put(key, 'failed', cycle_id=cycle_id, item_id=item_id,
                            stage=to_stage, reasons=env.get('reasons'))
        env['blocked_until'] = nxt
        return env

    def snapshot(self, now=None):
        return {'stage': self.name,
                'breaker': self.breaker.snapshot(now),
                'errors': len(self.errors.rows()),
                'dead_letters': len(self.dlq.rows()),
                'ledger': len(self.ledger.rows())}


# ---------------------------------------------------------------- CLI

def _cli(argv):
    ap = argparse.ArgumentParser(description='ظرف التسليم والقاطع — تشخيص بس')
    ap.add_argument('what', choices=['state', 'dlq', 'errors', 'ledger'])
    ap.add_argument('--state-dir', default=os.environ.get('GCE_STATE_DIR', 'state'))
    ap.add_argument('--stage', default='')
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args(argv)
    if not os.path.isdir(a.state_dir):
        print('مفيش حالة في %s' % a.state_dir, file=sys.stderr)
        return 2
    if a.what == 'state':
        d = os.path.join(a.state_dir, 'breakers')
        rows = []
        for name in sorted(os.listdir(d)) if os.path.isdir(d) else []:
            if not name.endswith('.json'):
                continue
            b = Breaker(a.state_dir, name[:-5])
            rows.append(b.snapshot())
        if a.json:
            print(json.dumps(rows, ensure_ascii=False, indent=1))
        else:
            for r in rows:
                print('%-10s %-9s فشل متتالي=%d cooldown=%dh next_probe=%s'
                      % (r['name'], r['state'], r['consecutive_failures'],
                         r['cooldown_hours'], r['next_probe_at'] or '—'))
        return 0
    rows = {'dlq': DeadLetter(a.state_dir).rows(),
            'errors': ErrorLog(a.state_dir).rows(),
            'ledger': Ledger(a.state_dir).rows()}[a.what]
    if a.stage:
        rows = [r for r in rows if (r.get('stage') or r.get('to')) == a.stage]
    if a.json:
        print(json.dumps(rows, ensure_ascii=False, indent=1))
    else:
        for r in rows:
            print('%s %-9s %-8s %s' % (r.get('ts', '')[:19], r.get('stage', ''),
                                       r.get('reason_code', r.get('state', '')),
                                       ' · '.join(r.get('reasons') or [])[:160]))
        print('%d سطر' % len(rows))
    return 0


if __name__ == '__main__':
    sys.exit(_cli(sys.argv[1:]))


# ---------------------------------------------------------------- من جوه البوابة

def emit_gate(stage, checks, confidence, artifact='', status=None, reasons=None,
              cost_usd=0.0, latency_ms=0):
    """البوابة بتكتب ظرفها وهي بتخرج. مابترميش لو الكتابة فشلت — بتشتكي وبتكمل.

    الفحص اللي ماجاش أصلاً مايتحطش في `checks` كـTrue: «مش متفحص» مش «نضيف».
    اللي مش موجود مش هيتحقق، والظرف هيتحط في الـrunner كـ«ناقص فحص» لو لزم.
    """
    checks = dict(checks or {})
    reasons = list(reasons or [])
    if status is None:
        status = 'ok' if checks and all(v is True for v in checks.values()) else 'blocked'
    if not reasons:
        for k, v in sorted(checks.items()):
            if v is not True:
                reasons.append('فحص فاشل: %s' % k)
        if not checks:
            reasons.append('البوابة مارجّعتش ولا فحص')
    env = make_envelope(
        cycle_id=os.environ.get('GCE_CYCLE_ID') or 'local',
        item_id=os.environ.get('GCE_ITEM_ID') or 'local',
        from_stage=os.environ.get('GCE_FROM_STAGE') or 'prev',
        to_stage=stage, status=status, artifact=artifact, checks=checks,
        confidence=confidence, cost_usd=cost_usd, latency_ms=latency_ms,
        reasons=reasons)
    path = os.environ.get('GCE_ENVELOPE_OUT')
    if path:
        try:
            _atomic_json(path, env)
        except Exception as e:  # noqa: BLE001
            print('تحذير: الظرف مااتكتبش في %s: %s' % (path, e), file=sys.stderr)
    return env
