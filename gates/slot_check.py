#!/usr/bin/env python3
"""Live calendar check for one minute on the channel. No cache, no queue file.

Usage: slot_check.py --date YYYY-MM-DD --slot HH:MM [--json]
Prints JSON {busy:bool, ids:[], times:[], error?:str}
Busy means any video already sits in that exact minute: a scheduled publishAt
(any privacy) or, for an already-public video, its snippet.publishedAt.
"""
import json, sys, subprocess, urllib.request, urllib.parse, datetime, os

# المسار من البيئة، والافتراضي هو مسار البوكس — عشان التحويل ما يغيّرش سلوك
# البوكس لو المتغير مش متظبط.
STATE = os.environ.get('GCE_STATE', '/downloads/gce_state')

def token():
    for attempt in (1, 2):
        acc = json.load(open(os.path.join(STATE, 'access.json')))
        tok = acc.get('access_token')
        if tok and attempt == 2:
            subprocess.run(['python3', os.path.join(STATE, 'refresh.py')], capture_output=True)
            acc = json.load(open(os.path.join(STATE, 'access.json')))
            tok = acc.get('access_token')
        yield tok

def api(url, params, tok):
    req = urllib.request.Request(url + '?' + urllib.parse.urlencode(params),
                                 headers={'Authorization': 'Bearer ' + tok})
    return json.load(urllib.request.urlopen(req, timeout=40))

def main():
    a = sys.argv[1:]
    date = slot = None
    for x in a:
        if x.startswith('--date='): date = x.split('=', 1)[1]
        elif x.startswith('--slot='): slot = x.split('=', 1)[1]
    res = {'busy': None, 'ids': [], 'times': []}
    if not date or not slot:
        res['error'] = 'usage: --date=YYYY-MM-DD --slot=HH:MM'
        print(json.dumps(res)); sys.exit(2)
    try:
        for tok in token():
            try:
                ids, page = [], None
                while True:
                    p = {'part': 'contentDetails', 'playlistId': 'UUHclmkB-sQvpupm0jwsuxtQ', 'maxResults': 50}
                    if page: p['pageToken'] = page
                    d = api('https://www.googleapis.com/youtube/v3/playlistItems', p, tok)
                    ids += [i['contentDetails']['videoId'] for i in d['items']]
                    page = d.get('nextPageToken')
                    if not page: break
                hits = []
                for i in range(0, len(ids), 50):
                    d = api('https://www.googleapis.com/youtube/v3/videos',
                            {'part': 'status,snippet', 'id': ','.join(ids[i:i + 50])}, tok)
                    for it in d['items']:
                        pa = it['status'].get('publishAt') or it['snippet'].get('publishedAt')
                        if not pa: continue
                        t = datetime.datetime.fromisoformat(pa.replace('Z', '+00:00')) + datetime.timedelta(hours=2)
                        if t.strftime('%Y-%m-%d %H:%M') == f'{date} {slot}':
                            hits.append({'id': it['id'], 'privacy': it['status']['privacyStatus'],
                                         'title': it['snippet']['title'][:40]})
                res['busy'] = bool(hits); res['ids'] = [h['id'] for h in hits]; res['times'] = hits
                break
            except urllib.error.HTTPError as e:
                if e.code == 401: continue
                raise
    except Exception as e:
        res['error'] = f'{type(e).__name__}: {e}'
    print(json.dumps(res, ensure_ascii=False))
    sys.exit(0 if res.get('busy') is not None else 3)

if __name__ == '__main__':
    main()
