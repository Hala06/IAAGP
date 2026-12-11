"""Run python review.py for the demo or python review.py staff.csv grants.csv.
staff headers: id,status,role. grants headers: id,access,expires (ISO date or blank).
Fictional policy. Read-only recommendations require human review.
"""
import csv,sys,json
from datetime import date
def review(staff,grants,asof):
    people={}
    for p in staff:
        if not p['id'] or p['id'] in people: raise ValueError('Missing or duplicate staff ID')
        people[p['id']]=p
    for line,g in enumerate(grants,2):
        p=people.get(g['id'])
        reasons=[]
        if not p: reasons.append('Unknown owner')
        elif p['status']!='active': reasons.append('Owner not confirmed active')
        if g['access']=='admin' and (not p or p['role']!='IT'): reasons.append('Admin outside approved IT role')
        if g['expires'] and date.fromisoformat(g['expires'])<asof: reasons.append('Expired grant')
        yield dict(row=line,grant=g,owner=p,asof=str(asof),review=reasons)
if __name__=='__main__':
    staff=[dict(id='A',role='IT',status='active'),dict(id='B',role='Sales',status='left')]
    grants=[dict(id=i,access='admin',expires=d) for i,d in [('A','2026-12-10'),('B','2026-12-09'),('C','')]]
    if len(sys.argv)==1:
        result=list(review(staff,grants,date(2026,12,10)))
        assert [len(x['review']) for x in result]==[0,3,2]
    else:
        with open(sys.argv[1]) as s,open(sys.argv[2]) as g:
            result=list(review(csv.DictReader(s),csv.DictReader(g),date.today()))
    print(json.dumps(result,indent=2))
