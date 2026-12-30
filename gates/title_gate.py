#!/usr/bin/env python3
"""Title/description gate for every YouTube upload. Refuses the defects we shipped.

Main's order (28 Dec 22:16), after a published video was found titled "19:00":
  - empty title                      -> stop
  - title that is just a clock time  -> stop
  - title that duplicates another video's title -> stop (unless --allow-dup, for a
    deliberate archive re-publish, which is logged)
  - empty description                -> stop
and the stop must name the video and the field, never fail silently.

Usage:
  title_gate.py --title-file T.txt [--desc-file D.txt] [--id VIDEO_ID] [--allow-dup]
  title_gate.py --title "some title"  ...

Exit codes: 0 pass, 2 refused (message on stderr and stdout).
"""
import argparse
import os
import re
import sys

# مجلد الحالة: البيئة الأول، والافتراضي هو المسار القديم بالحرف (main، 30 ديسمبر).
STATE = os.environ.get('GCE_STATE', '/downloads/gce_state')
INDEX = os.path.join(STATE, 'yt_titles.tsv')

TIME_RE = re.compile(r'^\s*\d{1,2}\s*[:.]\s*\d{2}\s*(?:[APap]\.?[Mm]\.?)?\s*$')
HOUR_RE = re.compile(r'^\s*\d{1,2}\s*(?:[APap]\.?[Mm]\.?)?\s*$')


def norm(s):
    return re.sub(r'\s+', ' ', (s or '').strip())


def refuse(msg):
    print('REFUSED: ' + msg)
    print('REFUSED: ' + msg, file=sys.stderr)
    return 2


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--title')
    ap.add_argument('--title-file')
    ap.add_argument('--desc-file')
    ap.add_argument('--id', default='')
    ap.add_argument('--index', default=INDEX)
    ap.add_argument('--allow-dup', action='store_true')
    a = ap.parse_args()

    if a.title_file:
        title = open(a.title_file, encoding='utf-8').read()
    else:
        title = a.title or ''
    title = norm(title)

    if not title:
        return refuse('title is empty (field: snippet.title) for %s' % (a.id or 'this upload'))

    if TIME_RE.match(title) or HOUR_RE.match(title):
        return refuse('title is a clock time, not a title: %r (field: snippet.title) for %s'
                      % (title, a.id or 'this upload'))

    if a.desc_file:
        desc = open(a.desc_file, encoding='utf-8').read()
        if not norm(desc):
            return refuse('description is empty (field: snippet.description) for %s'
                          % (a.id or 'this upload'))
        # AI DISCLOSURE (main, 29 Dec 15:07): the line is on 93% of the channel and
        # is now a condition on every path, including upload.py / upload2.py which
        # only ever ran this gate. Exact house line, not a paraphrase.
        if 'الإفصاح' not in desc:
            return refuse('description is missing the AI disclosure line '
                          '(الإفصاح: محتوى مولّد بالذكاء الاصطناعي، الصور والصوت.) '
                          'for %s' % (a.id or 'this upload'))

    if os.path.isfile(a.index):
        # SUPERSEDED (main, 29 Dec 15:08): an older copy of the same file is marked in
        # superseded.tsv. It stays on the channel (the archive is never deleted) but it
        # must not block the live one's title.
        sup = set()
        # superseded.tsv: مجلد الحالة الأول (اللي الأداة بتقرا منه الفهرس)، وبعده
        # جانب الأداة نفسها — ده اللي كان بيشتغل قبل ما المسار يتحوّل.
        sup_path = os.path.join(STATE, 'superseded.tsv')
        if not os.path.isfile(sup_path):
            sup_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'superseded.tsv')
        if os.path.isfile(sup_path):
            with open(sup_path, encoding='utf-8') as sf:
                next(sf, None)
                for line in sf:
                    if line.strip():
                        sup.add(line.split('\t')[0])
        dupes = []
        with open(a.index, encoding='utf-8') as f:
            next(f, None)
            for line in f:
                parts = line.rstrip('\n').split('\t')
                if len(parts) < 2:
                    continue
                vid, other = parts[0], norm(parts[1])
                if a.id and vid == a.id:
                    continue
                if vid in sup:
                    continue
                if other and other == title:
                    dupes.append(vid)
        if dupes and not a.allow_dup:
            return refuse('title already exists on %d other video(s) %s: %r (field: snippet.title) for %s'
                          % (len(dupes), ','.join(dupes[:5]), title, a.id or 'this upload'))
        if dupes and a.allow_dup:
            print('ALLOWED DUPLICATE (archive re-publish, deliberate): %r also on %s'
                  % (title, ','.join(dupes[:5])))

    print('TITLE OK: %r' % title)
    return 0


if __name__ == '__main__':
    sys.exit(main())
