#!/usr/bin/env python3
"""Gate every SCHEDULED post before it publishes (main, 29 Dec 21:52).

Why: a scheduled post cannot be edited in TikTok Studio - the row's only action
is Delete - so a caption defect found after it goes live has no fix. The check
therefore runs on the schedule, not on the publish.

Input: a JSON dump of the Studio schedule, one object per post:
  {"id": "...", "date": "2027-01-06 18:00", "caption": "...", "full": true}
`full` says whether the caption was read in full (the post's own analytics page)
or was truncated by the content list. A truncated caption can never PASS on a
missing source line - it is reported as UNVERIFIED instead, because the list
cuts the text off and a missing tail is not evidence of a missing line.

Usage: sched_gate.py <dump.json>
Exit 0 all pass, 2 at least one UNVERIFIED, 3 at least one FAIL.
"""
import json, re, sys

SRC = 'المصدر'
AI = 'مولّد بالذكاء الاصطناعي'

def check(post):
    cap = post.get('caption') or ''
    full = post.get('full', False)
    problems = []
    if not cap.strip():
        return 'FAIL', ['empty caption']
    if AI not in cap:
        problems.append('no AI disclosure line')
    if SRC not in cap:
        if full:
            problems.append('no source line')
        else:
            return 'UNVERIFIED', ['caption truncated by the list - open the post to read it in full']
    tags = re.findall(r'#\S+', cap)
    if len(tags) < 3:
        problems.append('only %d hashtags' % len(tags))
    if len(cap) > 2200:
        problems.append('caption is %d chars (max 2200)' % len(cap))
    return ('FAIL' if problems else 'PASS'), problems

def main():
    dump = json.load(open(sys.argv[1], encoding='utf-8'))
    posts = dump['posts'] if isinstance(dump, dict) else dump
    bad = unv = 0
    for p in sorted(posts, key=lambda x: x.get('date') or ''):
        verdict, problems = check(p)
        if verdict == 'FAIL':
            bad += 1
        elif verdict == 'UNVERIFIED':
            unv += 1
        line = '%-10s %-24s %s' % (verdict, p.get('date', '?'), p.get('id', '?'))
        if problems:
            line += '  <- ' + '; '.join(problems)
        print(line)
    print('== %d posts, %d fail, %d unverified' % (len(posts), bad, unv))
    return 3 if bad else (2 if unv else 0)

if __name__ == '__main__':
    sys.exit(main())
