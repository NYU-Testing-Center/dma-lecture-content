"""Inventory DMA datasets: dedupe by content, map usage to lectures/homework only.

python3 inventory.py          full scan (a changed file gets a new id, so links to #id in the slides need updating)
python3 inventory.py --uses   only refresh which lectures and assignments use the files already listed
"""
import os, re, sys, glob, json, hashlib, sqlite3, csv, collections
ROOTS = {'pl': os.environ.get('PL_REPO', os.path.expanduser('~/pl-nyu-cs479')),
         'lec': os.environ.get('LECTURE_REPO', os.path.expanduser('~/dma-lecture-content'))}
SKIP = {'rubric.json','package.json','package-lock.json','tsconfig.json','devcontainer.json','third-party-licenses.json',
        'manifest.json','image_map.json','edstem_inventory.json','edstem_inventory_003.json','challenges_meta.json',
        'challenges_meta_003.json','equivalent_solutions.json',
        'check.json','neo4j-saved.json','schedule.json'}
EXT = ('csv','db','sqlite','json','tsv','txt','xml','dta')
files = collections.defaultdict(lambda: {'paths': [], 'uses': set()})
# The numbers in the names of PrairieLearn's lecture question folders are from before the lectures were
# restructured, so take each question's lecture from the course's lecture exercise lists.
PL_COURSE = 'Spring2027'  # change each semester
in_lectures = collections.defaultdict(set)  # question id -> lecture numbers
in_hw = collections.defaultdict(set)        # question id -> assignment numbers
for f in glob.glob(f"{ROOTS['pl']}/courseInstances/{PL_COURSE}/assessments/Lecture*/infoAssessment.json"):
    a = json.load(open(f))
    for z in a['zones']:
        for q in z['questions']:
            for x in q.get('alternatives', [q]):
                in_lectures[x['id']].add(int(a['number']))
for f in glob.glob(f"{ROOTS['pl']}/courseInstances/{PL_COURSE}/assessments/HW*/infoAssessment.json"):
    a = json.load(open(f))
    for z in a['zones']:
        for q in z['questions']:
            for x in q.get('alternatives', [q]):
                in_hw[x['id']].add(int(re.match(r'\d+', a['number']).group()))
if not in_lectures or not in_hw: sys.exit(f'No lecture exercise lists found for {PL_COURSE}')
def pl_uses(p):
    q = p.split('/questions/')[1]
    # quizzes, exams, practice/sample finals: not listed
    return ({('lecture', n) for x, ns in in_lectures.items() if q.startswith(x + '/') for n in ns}
            | {('hw', n) for x, ns in in_hw.items() if q.startswith(x + '/') for n in ns})
for key, root in ROOTS.items():
    for dp, dn, fn in os.walk(root):
        dn[:] = [d for d in dn if d not in ('.git','tests','_build','node_modules','datasets','tools')]
        for f in fn:
            if f.lower().rsplit('.',1)[-1] not in EXT or f.startswith('info') or f in SKIP: continue
            if 'grading_context' in f or 'deterministic' in f: continue
            p = os.path.join(dp, f)
            if key == 'pl' and '/questions/' not in p: continue
            # a .txt file in PrairieLearn is data only if students get it (the rest are notes and expected outputs)
            if key == 'pl' and f.endswith('.txt') and (os.path.basename(dp) != 'clientFilesQuestion' or f == 'expected_output.txt'): continue
            h = hashlib.md5(open(p,'rb').read()).hexdigest()
            e = files[(f, h)]; e['paths'].append(p)
            if key == 'pl':
                e['uses'] |= pl_uses(p)
# notebooks that mention a file name: lectures, readings and the review
nbs = {}
for dp, dn, fn in os.walk(ROOTS['lec'] + '/notebooks'):
    for f in fn:
        m = re.match(r'(lecture|reading)-(\d+)|(review)\.', f)
        if f.endswith('.ipynb') and m:
            nbs[(m.group(1) or 'review', int(m.group(2) or 0))] = '\n'.join(''.join(c['source']) for c in json.load(open(os.path.join(dp, f)))['cells'])
for (name, h), e in files.items():
    for n, txt in nbs.items():
        if re.search(r'(?<![\w-])' + re.escape(name), txt): e['uses'].add(n)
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
