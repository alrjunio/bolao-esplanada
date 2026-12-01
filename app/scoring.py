import unicodedata

def norm(v):
    return ' '.join(''.join(c for c in unicodedata.normalize('NFD',str(v or '')) if not unicodedata.combining(c)).lower().split())
REWARDS={'Criar':15,'Extinguir':15,'Fundir':20,'Dividir':20,'Renomear':10}
def key(r):
    return (norm(r.get('n')),r.get('a'),norm(r.get('origin')) if r.get('a') in ('Fundir','Dividir','Renomear') else '')
def score(p,g,trace=None):
    official=[r for r in g.get('published',[]) if r.get('source','').strip()]; final=g.get('final',False)
    pts=hits=parties=struct=0
    def award(points, criterion, reason, row_index=None):
        nonlocal pts
        pts+=points
        if trace is not None:
            trace.append(dict(points=points,criterion=criterion,reason=reason,rowIndex=row_index))
    for index,r in enumerate(p.get('rows',[])):
        o=next((x for x in official if norm(x.get('n'))==norm(r.get('n'))),None)
        a=r.get('a'); n=norm(r.get('person')); party=norm(r.get('party')); status=r.get('status')
        if a in REWARDS:
            if any(key(x)==key(r) and x.get('structureConfirmed') for x in official): award(REWARDS[a],'structure','Ação estrutural confirmada',index);struct+=1
            elif final or (o and o.get('structureConfirmed')): award(-3 if a=='Renomear' else -5,'structure','Ação estrutural não confirmada',index)
        if a=='Extinguir': continue
        if not o or (o.get('a')=='Extinguir' and o.get('structureConfirmed')):
            if final or o:
                if n: award(-2,'person','Pasta ausente ou extinta',index)
                if party: award(-1,'party','Pasta ausente ou extinta',index)
                if status: award(-1,'status','Pasta ausente ou extinta',index)
            continue
        on=norm(o.get('person')); op=norm(o.get('party')); os=o.get('status')
        nh=bool(n and on and (n==on or n in o.get('nameAliases',[]))); ph=bool(party and op and party==op); sh=bool(status and os and status==os)
        if nh: award(10,'person','Titular reconhecido',index);hits+=1
        elif n and on:
            elsewhere=any(norm(x.get('person'))==n for x in official)
            award(2 if elsewhere else -2,'person','Titular em outra pasta' if elsewhere else 'Titular divergente',index)
        if ph: award(5,'party','Partido correto',index);parties+=1
        elif party and op: award(-1,'party','Partido divergente',index)
        if sh: award(3,'status','Situação correta',index)
        elif status and os: award(-1,'status','Situação divergente',index)
        if nh and ph and sh: award(2,'bonus','Acerto integral',index)
    if final:
        d=abs(int(p.get('total',0))-int(g.get('total',0)));award([50,30,20,10,5][d] if d<5 else 0,'total','Previsão do total: diferença '+str(d))
    for k,v in p.get('extras',{}).items():
        actual=g.get('publishedExtras',{}).get(k)
        if v not in ('',None) and actual not in ('',None) and int(v)==int(actual): award(10,'extra','Acerto de previsão complementar: '+str(k))
    return dict(pts=pts,hits=hits,parties=parties,struct=struct)
