"""Inventory DMA datasets: dedupe by content, map usage to lectures/homework only.

python3 inventory.py          full scan (a changed file gets a new id, so links to #id in the slides need updating)
python3 inventory.py --uses   only refresh which lectures and assignments use the files already listed
"""
import os, re, sys, glob, json, hashlib, sqlite3, csv, collections
ROOTS = {'pl': '/Users/matthewzeidenberg/pl-nyu-cs479', 'lec': '/Users/matthewzeidenberg/dma-lecture-content'}
SKIP = {'rubric.json','package.json','package-lock.json','tsconfig.json','devcontainer.json','third-party-licenses.json',
        'manifest.json','image_map.json','edstem_inventory.json','edstem_inventory_003.json','challenges_meta.json',
        'challenges_meta_003.json','equivalent_solutions.json'}
EXT = ('csv','db','sqlite','json','tsv')
files = collections.defaultdict(lambda: {'paths': [], 'uses': set()})
# The numbers in the names of PrairieLearn's lecture question folders are from before the lectures were
# restructured, so take each question's lecture from the course's lecture exercise lists.
PL_COURSE = 'Spring2027'  # change each semester
in_lectures = collections.defaultdict(set)  # question id -> lecture numbers
for f in glob.glob(f"{ROOTS['pl']}/courseInstances/{PL_COURSE}/assessments/Lecture*/infoAssessment.json"):
    a = json.load(open(f))
    for z in a['zones']:
        for q in z['questions']:
            for x in q.get('alternatives', [q]):
                in_lectures[x['id']].add(int(a['number']))
if not in_lectures: sys.exit(f'No lecture exercise lists found for {PL_COURSE}')
def pl_uses(p):
    q = p.split('/questions/')[1]
    if q.startswith('Lecture'):
        return {('lecture', n) for x, ns in in_lectures.items() if q.startswith(x + '/') for n in ns}
    m = re.match(r'HW(\d+)([A-E]?)$', q.split('/')[0])
    return {('hw', int(m.group(1)))} if m else set()  # quizzes, exams, practice/sample finals: not listed
for key, root in ROOTS.items():
    for dp, dn, fn in os.walk(root):
        dn[:] = [d for d in dn if d not in ('.git','tests','_build','node_modules','datasets','tools')]
        for f in fn:
            if f.lower().rsplit('.',1)[-1] not in EXT or f.startswith('info') or f in SKIP: continue
            if 'grading_context' in f or 'deterministic' in f: continue
            p = os.path.join(dp, f)
            if key == 'pl' and '/questions/' not in p: continue
            h = hashlib.md5(open(p,'rb').read()).hexdigest()
            e = files[(f, h)]; e['paths'].append(p)
            if key == 'pl':
                e['uses'] |= pl_uses(p)
# lecture notebooks that mention a file name
nbs = {}
for dp, dn, fn in os.walk(ROOTS['lec'] + '/notebooks'):
    for f in fn:
        m = re.match(r'lecture-(\d+)', f)
        if f.endswith('.ipynb') and m: nbs[int(m.group(1))] = open(os.path.join(dp, f)).read()
for (name, h), e in files.items():
    for n, txt in nbs.items():
        if name in txt: e['uses'].add(('lecture', n))
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'inventory.json')
if '--uses' in sys.argv:
    inv = json.load(open(OUT))
    uses = {p: e['uses'] for e in files.values() for p in e['paths']}
    for e in inv.values():
        e['uses'] = sorted(set().union(*(uses.get(p, set()) for p in e['paths'])))
    known = {p for e in inv.values() for p in e['paths']}
    print('Not listed yet (needs a full scan):', sorted(set(uses) - known) or 'none')
else:
    print(len(files), 'files found')
    inv = {f'{n}|{h}': {'paths': e['paths'], 'uses': sorted(e['uses'])} for (n, h), e in files.items()}
json.dump(inv, open(OUT, 'w'), indent=1)
