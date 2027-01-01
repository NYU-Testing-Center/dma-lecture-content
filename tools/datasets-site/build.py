"""Build the DMA dataset browser: site/data/*.gz plus site/catalog.js.

Usage is listed for lectures, readings, the review and assignments only. Quizzes, exams and
practice/sample finals are never mentioned, and a file that only they use is left out
(except KEEP_UNUSED, whose uses aren't given).
"""
import base64, csv, gzip, hashlib, json, os, re, shutil, sqlite3, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SITE = os.path.join(HERE, '..', '..', 'datasets')  # published by GitHub Pages
inv = json.load(open(os.path.join(HERE, 'inventory.json')))

# The lecture titles the site uses
LECTURES = {m['number']: m['title'] for m in json.load(open(os.path.join(HERE, '..', '..', 'notebooks', 'manifest.json')))
            if isinstance(m.get('number'), int)}
READINGS = {int(m['file'].split('-')[1]): m['title'] for m in json.load(open(os.path.join(HERE, '..', '..', 'notebooks', 'manifest.json')))
            if m['file'].startswith('reading-')}

def kind(name):
    ext = name.rsplit('.', 1)[-1].lower()
    return {'db': 'sqlite', 'sqlite': 'sqlite', 'csv': 'csv', 'tsv': 'csv', 'json': 'json', 'txt': 'text', 'xml': 'text', 'dta': 'text'}[ext]

def from_lectures(path):
    return '/questions/' not in path   # the other files are in the PrairieLearn repo

def group_key(name, h, paths):
    """Files with identical content are one dataset. CSVs also count as identical
    when they differ only by a byte-order mark, Windows line endings (Excel adds both)
    or a newline at the end of the file."""
    if kind(name) != 'csv':
        return h
    raw = open(paths[0], 'rb').read()
    raw = raw.removeprefix(b'\xef\xbb\xbf').replace(b'\r\n', b'\n').rstrip(b'\n') + b'\n'
    return 'csv:' + hashlib.sha1(raw).hexdigest()

# Merge entries with identical content under one dataset (aliases).
groups = {}
# Lecture 18's empty starter table (the lecture's INSERTs fill it in);
# skyscrapers.db is the filled-in version, so the empty one isn't listed.
SKIP_EMPTY = {'skyscrapers_empty.db'}
# Listed as "Reference dataset", though no lecture or assignment uses them (the instructor wants them here)
KEEP_UNUSED = {'readychef.db', 'category_groups.csv'}
# Copies not published as datasets of their own: their uses are credited to the
# other dataset instead (starts of the files' MD5 hashes).
FOLD_INTO = {
    '466980': 'b3530f',  # the lectures' msft.db has the same MSFT table as Assignment 11's, which also has four views
    '898dc4': '680b65',  # PrairieLearn's royals.db, until it also gets the years of reign
}
# The slides link to a dataset's id, which ends in its file's hash. A corrected file keeps its old id.
KEEP_ID = {'680b65': '898dc4'}
folded = []
for key, e in inv.items():
    name, h = key.split('|')
    if name in SKIP_EMPTY or not (e['uses'] or name in KEEP_UNUSED):
        continue
    if h[:6] in FOLD_INTO:
        folded.append((FOLD_INTO[h[:6]], e))
        continue
    d = groups.setdefault(group_key(name, h, e['paths']),
                          {'names': [], 'paths': [], 'uses': set(), 'hashes': {}})
    if name not in d['names']:
        d['names'].append(name)
    d['paths'] += e['paths']
    for p in e['paths']:
        d['hashes'][p] = h
    d['uses'] |= {tuple(u) for u in e['uses']}
for start, e in folded:
    targets = [d for d in groups.values() if any(h.startswith(start) for h in d['hashes'].values())]
    assert len(targets) == 1, f'{start}: expected one dataset to fold into, found {len(targets)}'
    targets[0]['uses'] |= {tuple(u) for u in e['uses']}

# When the copies differ (BOM / line endings), publish the lecture notebook's copy
# and keep its hash in the dataset's id.
by_hash = {}
for d in groups.values():
    d['paths'].sort(key=lambda p: not from_lectures(p))
    by_hash[d['hashes'][d['paths'][0]]] = d

def describe_sqlite(path):
    con = sqlite3.connect(f'file:{path}?mode=ro', uri=True)
    out = []
    for (t, sql) in con.execute("select name, sql from sqlite_master where type in ('table','view') and name not like 'sqlite_%' order by type, name"):
        broken = None
        try:
            cols = [{'name': r[1], 'type': r[2] or ''} for r in con.execute(f'pragma table_info("{t}")')]
            n = con.execute(f'select count(*) from "{t}"').fetchone()[0]
        except sqlite3.Error as ex:
            cols, n, broken = [], None, str(ex)
            print('  broken', path.rsplit('/', 1)[-1], t, ex)
        is_view = con.execute("select type from sqlite_master where name=?", (t,)).fetchone()[0] == 'view'
        out.append({'name': t, 'view': is_view, 'rows': n, 'columns': cols, **({'broken': broken} if broken else {})})
    con.close()
    return {'tables': out}

def describe_csv(path):
    with open(path, newline='', encoding='utf-8-sig', errors='replace') as f:
        rows = list(csv.reader(f))
    header = rows[0] if rows else []
    return {'columns': [{'name': c or '(index)'} for c in header], 'rows': max(len(rows) - 1, 0)}

def describe_json(path):
    data = json.load(open(path, encoding='utf-8'))
    if isinstance(data, list):
        keys = []
        for r in data[:200]:
            if isinstance(r, dict):
                keys += [k for k in r if k not in keys]
        return {'shape': 'list', 'rows': len(data), 'columns': [{'name': k} for k in keys]}
    return {'shape': 'object', 'keys': list(data)[:50]}

def describe_text(path):
    raw = open(path, 'rb').read()
    return {'lines': len(raw.decode('utf-8').splitlines())}

def use_label(u):
    t, n = u
    if t == 'reading':
        return {'kind': t, 'n': n, 'label': READINGS[n], 'title': ''}
    if t == 'review':
        return {'kind': t, 'n': n, 'label': 'Review', 'title': ''}
    if t == 'lecture':
        return {'kind': 'lecture', 'n': n, 'label': f'Lecture {n}', 'title': LECTURES.get(n, '')}
    return {'kind': 'assignment', 'n': n, 'label': f'Assignment {n}', 'title': ''}

# Two different files share the name students_and_courses.csv: label them.
name_count = {}
for d in by_hash.values():
    for n in d['names']:
        name_count[n] = name_count.get(n, 0) + 1

# A file that hasn't changed keeps its stored form, so that a rebuild adds nothing to the repo's history
old = {}
if os.path.isdir(os.path.join(SITE, 'data')):
    for f in os.listdir(os.path.join(SITE, 'data')):
        old['data/' + f] = open(os.path.join(SITE, 'data', f)).read()

def store(name, raw):
    """Save one file as gzip + base64. Returns its compressed size."""
    text = old.get(name)
    if text is None or gzip.decompress(base64.b64decode(text)) != raw:
        text = base64.b64encode(gzip.compress(raw, 9, mtime=0)).decode()
    with open(os.path.join(SITE, name), 'w') as fh:
        fh.write(text)
    return len(base64.b64decode(text))

if os.path.isdir(SITE):
    shutil.rmtree(SITE)
os.makedirs(os.path.join(SITE, 'data'))
# sql.js and the fonts: the page loads nothing from other servers
shutil.copytree(os.path.join(HERE, 'static'), SITE, dirs_exist_ok=True)

# Notes shown under a dataset's name, by its displayed name.
NOTES = {
    'admissions.dta': "A Stata file, shown here as a table. Download gives you the original file.",
    'nyc311.db': "1 in 10 of the 311 complaints from Manhattan's Community Board 2, the area around NYU, 2010 to 2026. "
                 "Source: NYC Open Data, 311 Service Requests.",
    'planets.db': "All eight planets, but only some of the moons.",
    'skyscrapers.db': "Some famous skyscrapers. New York is listed under two names on purpose, for the data cleaning example.",
}

def lecture_names(d):
    return {os.path.basename(p) for p in d['paths'] if from_lectures(p)}

catalog, total_gz = [], 0
for h, d in sorted(by_hash.items(), key=lambda kv: kv[1]['names'][0].lower()):
    # Title each dataset with a name no other dataset uses if it has one (so two
    # different files never show the same title), then the lecture notebook's
    # filename, then the filename used by the most copies (not scan order, so the
    # title and id don't change between rescans); other names are listed as aliases.
    lec = lecture_names(d)
    copies = lambda n: sum(os.path.basename(p) == n for p in d['paths'])
    names = sorted(d['names'], key=lambda n: (name_count[n] > 1, n not in lec, -copies(n), n))
    primary = names[0]
    src = d['paths'][0]
    k = kind(primary)
    note = NOTES.get(primary, '')
    if not note and name_count[primary] > 1:
        note = ('Lecture notebook version' if from_lectures(src) else 'PrairieLearn exercise version')
    slug = re.sub(r'[^A-Za-z0-9]+', '-', primary.rsplit('.', 1)[0]).strip('-').lower() + '-' + KEEP_ID.get(h[:6], h[:6])
    gzname = f'data/{slug}.{primary.rsplit(".", 1)[1].lower()}.gz.b64.txt'
    raw = open(src, 'rb').read()
    gz = store(gzname, raw)
    total_gz += gz
    extra = {}
    if k == 'text':
        extra['format'] = {'txt': 'Text', 'xml': 'XML', 'dta': 'Stata'}[primary.rsplit('.', 1)[1].lower()]
    if primary.endswith('.dta'):
        # The page can't read Stata files, so it also gets the same table as CSV
        import pandas as pd
        table = os.path.join(tempfile.mkdtemp(), 'table.csv')
        pd.read_stata(src).to_csv(table, index=False, float_format='%g')
        extra['view'] = f'data/{slug}.view.csv.gz.b64.txt'
        store(extra['view'], open(table, 'rb').read())
        info = describe_csv(table)
    else:
        info = {'sqlite': describe_sqlite, 'csv': describe_csv, 'json': describe_json, 'text': describe_text}[k](src)
    uses = sorted(d['uses'], key=lambda u: (['lecture', 'reading', 'review', 'hw'].index(u[0]), u[1]))
    catalog.append({
        'id': slug, 'name': primary, 'aliases': names[1:], 'note': note, 'kind': k,
        'bytes': len(raw), 'gzBytes': gz, 'file': gzname,
        'uses': [use_label(u) for u in uses], 'info': info, **extra,
    })

# Inline the catalog into the page (a separate script file doesn't load in the artifact viewer).
cat_js = 'window.CATALOG = ' + json.dumps(catalog, separators=(',', ':')).replace('</', '<\\/') + ';'
page = open(os.path.join(HERE, 'index.html')).read()
assert '<script src="catalog.js"></script>' in page
page = page.replace('<script src="catalog.js"></script>', '<script>' + cat_js + '</script>')
# GitHub Pages serves the file as-is, so give it a full HTML document.
page = ('<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">\n'
        + page.replace('<meta charset="utf-8">\n', '', 1) + '\n</html>\n')
open(os.path.join(SITE, 'index.html'), 'w').write(page)

print(len(catalog), 'datasets;', round(total_gz / 1e6, 1), 'MB compressed')
for c in catalog:
    print(f"{c['kind']:6} {c['name']:38} {c['note']:30} {c['bytes']//1024:>6} KB -> {c['gzBytes']//1024:>5} KB  {[u['label'] for u in c['uses']]}")
