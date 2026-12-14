"""Run python review.py for the demo or python review.py staff.csv grants.csv.
staff headers: id,status,role. grants headers: id,access,expires (ISO date or blank).
Fictional policy. Read-only recommendations require human review.
Part of IAAGP - Identity and Access Audit & Governance Platform.
"""
import csv,sys,json,re
from datetime import date

STAFF_FIELDS=('id','status','role')
GRANT_FIELDS=('id','access','expires')
ISO_DATE=re.compile(r'\d{4}-\d{2}-\d{2}')

# Stable machine-readable code for each finding reason. The descriptions are
# what the JSON report, the CLI and the database have always used, so they stay
# exactly as they are; the codes are looked up from them.
REASONS={
    'unknown_owner':'Unknown owner',
    'owner_not_active':'Owner not confirmed active',
    'admin_outside_it':'Admin outside approved IT role',
    'expired_grant':'Expired grant',
}
REASON_CODES={description:code for code,description in REASONS.items()}

class InputError(ValueError):
    """The input cannot be reviewed. Holds every problem found, one message each."""
    def __init__(self,problems):
        super().__init__('\n'.join(problems))
        self.problems=problems

def clean(row,fields):
    """Trimmed copy of the required fields, used only for comparisons.
    The original row is never modified, so the report shows what the file said."""
    return {f:(row.get(f) or '').strip() for f in fields}

def read_rows(f,fields,name):
    """Read CSV rows from an open text stream after checking that it has every
    required column. `name` labels the source in error messages."""
    reader=csv.DictReader(f)
    missing=[c for c in fields if c not in (reader.fieldnames or [])]
    if missing: raise InputError([f"{name}: missing required column(s): {', '.join(missing)}"])
    return list(reader)

def load(path,fields):
    """Read a CSV file after checking that it has every required column."""
    with open(path,newline='',encoding='utf-8-sig') as f:
        return read_rows(f,fields,path)

def missing_fields(raw,fields,name,line):
    """A field that is absent from a record (csv.DictReader gives None when a
    record has fewer columns than the header) is different from an empty one
    (''), which stays valid wherever a blank value is allowed."""
    return [f"{name} record {line}, field '{f}': missing, the record has fewer columns than the header"
            " (give an empty value, e.g. a trailing comma, if there is none)"
            for f in fields if raw.get(f) is None]

def review(staff,grants,asof,staff_name='staff',grants_name='grants'):
    """Return one result per grant, or raise InputError listing every input problem.
    Nothing is returned when the input is invalid, so callers never see a partial report."""
    problems=[]
    people={}  # trimmed id -> (CSV record number, original row, cleaned row)
    for line,raw in enumerate(staff,2):
        problems+=missing_fields(raw,STAFF_FIELDS,staff_name,line)
        p=clean(raw,STAFF_FIELDS)
        where=f"{staff_name} record {line}, field 'id'"
        if not p['id']: problems.append(f"{where}: staff ID is blank")
        elif p['id'] in people: problems.append(f"{where}: duplicate staff ID {p['id']!r} (first seen on record {people[p['id']][0]})")
        else: people[p['id']]=(line,raw,p)
    checked=[]
    for line,raw in enumerate(grants,2):
        problems+=missing_fields(raw,GRANT_FIELDS,grants_name,line)
        g=clean(raw,GRANT_FIELDS)
        if not g['id']: problems.append(f"{grants_name} record {line}, field 'id': grant owner ID is blank")
        expires=None
        if g['expires']:
            try:
                if not ISO_DATE.fullmatch(g['expires']): raise ValueError
                expires=date.fromisoformat(g['expires'])
            except ValueError:
                problems.append(f"{grants_name} record {line}, field 'expires': got {raw['expires']!r}, expected a date as YYYY-MM-DD or blank")
        checked.append((line,raw,g,expires))
    if problems: raise InputError(problems)
    result=[]
    for line,raw,g,expires in checked:
        _,owner,p=people.get(g['id'],(None,None,None))
        reasons=[]
        if not p: reasons.append(REASONS['unknown_owner'])
        elif p['status'].casefold()!='active': reasons.append(REASONS['owner_not_active'])
        if g['access'].casefold()=='admin' and (not p or p['role'].casefold()!='it'): reasons.append(REASONS['admin_outside_it'])
        if expires and expires<asof: reasons.append(REASONS['expired_grant'])
        result.append(dict(row=line,grant=raw,owner=owner,asof=str(asof),review=reasons))
    return result

if __name__=='__main__':
    staff=[dict(id='A',role='IT',status='active'),dict(id='B',role='Sales',status='left')]
    grants=[dict(id=i,access='admin',expires=d) for i,d in [('A','2026-12-10'),('B','2026-12-09'),('C','')]]
    if len(sys.argv)==1:
        result=list(review(staff,grants,date(2026,12,10)))
        assert [len(x['review']) for x in result]==[0,3,2]
    else:
        try:
            result=review(load(sys.argv[1],STAFF_FIELDS),load(sys.argv[2],GRANT_FIELDS),date.today(),sys.argv[1],sys.argv[2])
        except InputError as e:
            print('Input error - no report produced:',file=sys.stderr)
            for problem in e.problems: print('  '+problem,file=sys.stderr)
            sys.exit(2)
    print(json.dumps(result,indent=2))
