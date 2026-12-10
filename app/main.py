import os, sqlite3, json, secrets, hashlib, hmac, time, re
from contextlib import contextmanager, closing
from fastapi import Request, Response
from pathlib import Path
from fastapi import FastAPI, Depends, HTTPException
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.responses import FileResponse
from pydantic import BaseModel, StrictBool
from .scoring import score, norm
from . import reconciliation as rec
PARTIES = ['AGIR', 'AVANTE', 'CIDADANIA', 'DC', 'DEMOCRATA', 'MDB', 'MISSÃO', 'MOBILIZA', 'NOVO', 'PCB', 'PCdoB', 'PCO', 'PDT', 'PL', 'PODE', 'PP', 'PRD', 'PRTB', 'PSB', 'PSD', 'PSDB', 'PSOL', 'PSTU', 'PT', 'PV', 'REDE', 'REPUBLICANOS', 'SOLIDARIEDADE', 'UNIÃO', 'UP', 'Sem filiação partidária']

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
security = HTTPBasic()
DB = Path(os.environ.get('DB_PATH', 'data/bolao.sqlite3'))

def auth(c: HTTPBasicCredentials = Depends(security)):
    password = os.environ.get('ADMIN_PASSWORD', '')
    if not password or not secrets.compare_digest(c.username.encode(), os.environ.get('ADMIN_USER','admin').encode()) or not secrets.compare_digest(c.password.encode(), password.encode()):
        raise HTTPException(401, 'Acesso restrito', headers={'WWW-Authenticate':'Basic'})

@contextmanager
def connect():
    DB.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(DB, timeout=10)
    c.execute('CREATE TABLE IF NOT EXISTS game (id INTEGER PRIMARY KEY CHECK(id=1), revision INTEGER NOT NULL, state TEXT NOT NULL)')
    c.commit()
    c.execute("CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY, nick TEXT UNIQUE COLLATE NOCASE, salt TEXT, password TEXT, revision INTEGER DEFAULT 0, draft TEXT, bet TEXT)")
    c.execute("CREATE TABLE IF NOT EXISTS sessions (token TEXT PRIMARY KEY, uid INTEGER, expires INTEGER)")
    if 'status' not in {r[1] for r in c.execute('PRAGMA table_info(users)')}:
        c.execute("ALTER TABLE users ADD COLUMN status TEXT NOT NULL DEFAULT 'active'")
    if 'age_confirmed_at' not in {r[1] for r in c.execute('PRAGMA table_info(users)')}:
        c.execute('ALTER TABLE users ADD COLUMN age_confirmed_at INTEGER')
    c.execute('CREATE TABLE IF NOT EXISTS audit (id INTEGER PRIMARY KEY, ts INTEGER, action TEXT, detail TEXT)')
    c.execute('CREATE TABLE IF NOT EXISTS attempts (key TEXT PRIMARY KEY, count INTEGER, since INTEGER)')
    rec.schema(c)
    c.commit()
    try:
        if os.getenv('DELETION_LEDGER_REQUIRED')=='1':
            rec.healthy(c)
        with c: yield c
    finally: c.close()

class Update(BaseModel):
    revision: int
    state: dict

def game(c):
    row=c.execute('SELECT revision,state FROM game WHERE id=1').fetchone()
    if not row: return 0,None
    g=json.loads(row[1]); g.setdefault('lockedPastas',[norm(r.get('n')) for r in g.get('published',[]) if norm(r.get('n'))]); g.setdefault('extrasLocked',bool(g.get('published') or g.get('publishedExtras'))); return row[0],g

def digest(password,salt):
    return hashlib.scrypt(password.encode(),salt=bytes.fromhex(salt),n=16384,r=8,p=1).hex()

def session(request: Request):
    token=request.cookies.get('bolao_session','')
    with connect() as c:
        row=c.execute('SELECT uid FROM sessions WHERE token=? AND expires>?',(hashlib.sha256(token.encode()).hexdigest(),int(time.time()))).fetchone()
        if row and row[0] and not c.execute("SELECT 1 FROM users WHERE id=? AND status='active'",(row[0],)).fetchone(): row=None
    if not row: raise HTTPException(401,'Entre na sua conta')
    return row[0]

def admin(uid=Depends(session)):
    if uid!=0: raise HTTPException(403,'Área administrativa')

class Login(BaseModel):
    nick:str
    password:str
    invite:str=''
    ageConfirmed:StrictBool=False

def cookie(response,uid):
    token=secrets.token_urlsafe(32)
    with connect() as c:
        c.execute('DELETE FROM sessions WHERE expires<?',(int(time.time()),))
        c.execute('INSERT INTO sessions VALUES(?,?,?)',(hashlib.sha256(token.encode()).hexdigest(),uid,int(time.time())+43200))
    response.set_cookie('bolao_session',token,httponly=True,samesite='strict',secure=os.getenv('COOKIE_SECURE','0')=='1',max_age=43200)

@app.middleware('http')
async def protect(request,call_next):
    if request.method in ('POST','PUT','DELETE') and request.headers.get('content-type','').split(';')[0]!='application/json':
        from fastapi.responses import JSONResponse
        return JSONResponse({'detail':'JSON obrigatório'},415)
    response=await call_next(request)
    response.headers['Cache-Control']='no-store'
    return response

@app.get('/')
def index():
    return FileResponse(Path(__file__).parent/'static/index.html')

@app.get('/legal')
def legal():
    return FileResponse(Path(__file__).parent/'static/legal.html')

@app.post('/api/register')
def register(body:Login,response:Response,request:Request):
    throttle(request, "register")
    if body.ageConfirmed is not True: raise HTTPException(422,'Confirme que você tem 18 anos completos ou mais')
    nick=body.nick.strip(); invite=os.getenv('INVITE_CODE','')
    if not invite or not secrets.compare_digest(invite.encode(),body.invite.encode()): raise HTTPException(403,'Convite inválido')
    if not 2<=len(nick)<=60 or not 10<=len(body.password)<=128 or nick.casefold()==os.getenv('ADMIN_USER','admin').casefold(): raise HTTPException(422,'Apelido ou senha inválidos (mínimo 10 caracteres de senha)')
    salt=secrets.token_hex(16)
    with connect() as c:
        try: uid=c.execute('INSERT INTO users(nick,salt,password,age_confirmed_at,account_uuid) VALUES(?,?,?,?,?)',(nick,salt,digest(body.password,salt),int(time.time()),secrets.token_hex(16))).lastrowid
        except sqlite3.IntegrityError: raise HTTPException(409,'Apelido em uso')
    cookie(response,uid); return {'role':'participant'}

@app.post('/api/login')
def login(body:Login,response:Response,request:Request):
    throttle(request, "login")
    if len(body.password)>128: raise HTTPException(401,'Credenciais inválidas')
    if body.nick==os.getenv('ADMIN_USER','admin') and os.getenv('ADMIN_PASSWORD') and secrets.compare_digest(body.password.encode(),os.environ['ADMIN_PASSWORD'].encode()): uid=0
    else:
        with connect() as c: row=c.execute("SELECT id,salt,password FROM users WHERE nick=? AND status='active'",(body.nick.strip(),)).fetchone()
        if not row or not row[1] or not row[2] or not secrets.compare_digest(digest(body.password,row[1]),row[2]): raise HTTPException(401,'Credenciais inválidas')
        uid=row[0]
    cookie(response,uid); return {'role':'admin' if uid==0 else 'participant'}

@app.post('/api/logout')
def logout(request:Request,response:Response):
    with connect() as c: c.execute('DELETE FROM sessions WHERE token=?',(hashlib.sha256(request.cookies.get('bolao_session','').encode()).hexdigest(),))
    response.delete_cookie('bolao_session'); return {'ok':True}

@app.get('/api/me')
def me(uid=Depends(session)):
    return {'role':'admin' if uid==0 else 'participant'}

@app.get('/api/state',dependencies=[Depends(admin)])
def read():
    with connect() as c:
        rev,state=game(c)
        if state and state.get('locked'):
            state['players']=[json.loads(r[0]) for r in c.execute('SELECT bet FROM users WHERE bet IS NOT NULL AND status="active"')]+state.get('players',[])
    return {'revision':rev,'state':state}

@app.put('/api/state',dependencies=[Depends(admin)])
def write(update:Update):
    with connect() as c:
        c.execute('BEGIN IMMEDIATE'); rev,old=game(c)
        if rev!=update.revision: raise HTTPException(409,'Recarregue a página')
        state=update.state
        if old and old.get('temporaryStructureLock'):
            def structure(rows):
                return sorted((norm(r.get('n')),r.get('a'),norm(r.get('origin')))
                              for r in rows if isinstance(r,dict))
            if (old.get('reference',[])!=state.get('reference',[]) or
                    structure(old.get('official',[]))!=structure(state.get('official',[]))):
                raise HTTPException(409,'Estrutura ministerial bloqueada: alterações administrativas indisponíveis')
        # HOM-DEF-002: only an explicit valid admin write initializes the competition.
        if old is None:
            reference=state.get('reference')
            if (not isinstance(reference,list) or not 1<=len(reference)<=200
                    or any(not isinstance(name,str) or not name.strip()
                           or len(name)>300 for name in reference)
                    or len({norm(name) for name in reference})!=len(reference)
                    or state.get('official') not in (None,[])
                    or state.get('published') not in (None,[])
                    or state.get('locked') or state.get('final')):
                raise HTTPException(422,'Configure primeiro uma lista válida de ministérios, sem resultados ou bloqueios')
        if old and old.get('final'):
            raise HTTPException(409,'Apuração finalizada')
        if old and old.get('locked') and not state.get('locked'): raise HTTPException(409,'Rodada encerrada não pode ser reaberta')
        for k in ('published','publishedExtras','lockedPastas','extrasLocked','radar','radarHistory','ministryProposals','ministryApprovedDistinct','ministryReviewHistory','ministryReferenceCatalog','temporaryLockedPastas','temporaryFullLock','temporaryStructureLock'):
            state[k]=(old or {}).get(k, [] if k in ('published','lockedPastas','radar','radarHistory','ministryProposals','ministryApprovedDistinct','ministryReviewHistory','ministryReferenceCatalog','temporaryLockedPastas') else False if k in ('extrasLocked','temporaryFullLock','temporaryStructureLock') else {})
        if state.get('final') and not (old or {}).get('final'):
            validate_final(state); state['locked']=True; state['extrasLocked']=True
        for row in state.get('official',[]):
            if any(_ministry_pair_forbidden(row.get('n'),alias) for alias in row.get('ministryAliases',[])):
                raise HTTPException(409,'GER-111-A: vínculo entre pastas distintas proibido')
        # Participant bets are never overwritten by the administrative snapshot.
        state['players']=old.get('players',[]) if old else []
        raw=json.dumps(state,ensure_ascii=False,allow_nan=False)
        if len(raw.encode())>5_000_000: raise HTTPException(413,'Dados muito grandes')
        c.execute('INSERT INTO game VALUES(1,?,?) ON CONFLICT(id) DO UPDATE SET revision=excluded.revision,state=excluded.state',(rev+1,raw))
    return {'revision':rev+1}

@app.get('/api/own')
def own(uid=Depends(session)):
    if uid==0: raise HTTPException(403,'Use administração')
    with connect() as c:
        _,g=game(c); g=g or {}; nick,rev,draft,bet=c.execute('SELECT nick,revision,draft,bet FROM users WHERE id=?',(uid,)).fetchone()
        locked_names=_ministry_locked_names(g)
        official_names={norm(x.get('n')):x.get('n') for x in g.get('official',[])+g.get('published',[]) if norm(x.get('n'))}
        # Read-only notices: include every blocked ministry, even when the user
        # never registered a guess for that ministry. Do not write synthetic bets.
        display_names={norm(x):x for x in g.get('reference',[]) if isinstance(x,str) and norm(x)}
        display_names.update(official_names)
        for row in _catalog_rows(g):
            display_names.setdefault(norm(row.get('n')),row.get('n'))
        for row in g.get('published',[])+g.get('official',[])+_catalog_rows(g):
            for name in row.get('ministryAliases',[]):
                if norm(name): display_names.setdefault(norm(name),name)
        for key in locked_names: display_names.setdefault(key,key)
        visible_blocked=[{'name':display_names.get(key,key),'key':key}
                         for key in sorted(locked_names)]
        own_names=set()
        for raw in (draft,bet):
            if raw:
                own_names.update(norm(r.get('n')) for r in json.loads(raw).get('rows',[]) if norm(r.get('n')))
        status_by_name={norm(p.get('name')):p.get('status','pending')
                        for p in g.get('ministryProposals',[])
                        if norm(p.get('name')) in own_names}
        return {'revision':rev,'state':{'nick':nick,'reference':g.get('reference'),
                 'locked':bool(g.get('locked') or g.get('temporaryFullLock')),
                 'lockedPastas':sorted(locked_names),
                 'blockedMinistries':visible_blocked,
                 'ministryProposalStatuses':status_by_name,
                 'knownMinistryKeys':sorted(_ministry_known_names(g)),
                 'gameRevision':game(c)[0],
                 'structureLocked':bool(g.get('temporaryStructureLock')),
                 'extrasLocked':g.get('extrasLocked',False),
                 'draft':json.loads(draft) if draft else None,
                 'bet':json.loads(bet) if bet else None,
                 'initialized':bool(g.get('reference'))}}

def _catalog_rows(g):
    return g.get('ministryReferenceCatalog',[])


def _reference_id(name):
    # Deterministic, stable across process restarts and spelling variants.
    return 'ref-'+hashlib.sha256(norm(name).encode('utf-8')).hexdigest()


def _ratified_ministry_group(name):
    key=norm(name)
    for principal in ('seguranca publica','justica e seguranca publica'):
        if key in (principal,'ministerio da '+principal):
            return principal
    return None


def _ministry_pair_forbidden(a,b):
    left,right=_ratified_ministry_group(a),_ratified_ministry_group(b)
    return bool(left and right and left!=right)


def _ratified_unpublished_variant(g,target,alias):
    """Only the ratified principal may absorb its unpublished variant."""
    group=_ratified_ministry_group(target)
    published={norm(r.get('n')) for r in g.get('published',[])}
    return bool(group and target==group and alias=='ministerio da '+group
                and alias not in published)


def _approved_ministry_aliases(row):
    return {norm(x) for x in row.get('ministryAliases',[]) if norm(x)
            and not _ministry_pair_forbidden(row.get('n'),x)}


def _catalog_targets(g):
    """Administrative targets, not official results."""
    rows={norm(n):{'n':n} for n in g.get('reference',[]) if norm(n)}
    proposal_names={norm(p.get('name')):p.get('name') for p in g.get('ministryProposals',[])}
    for n in g.get('ministryApprovedDistinct',[]):
        if norm(n): rows.setdefault(norm(n),{'n':proposal_names.get(norm(n),n)})
    catalog={norm(row.get('n')):row for row in _catalog_rows(g)}
    rows.update(catalog)
    for row in g.get('official',[])+g.get('published',[]):
        key=norm(row.get('n'))
        previous=catalog.get(key,{})
        rows[key]={**row,
                   'ministryAliases':sorted(set(previous.get('ministryAliases',[])+row.get('ministryAliases',[]))),
                   'ministryRejected':sorted(set(previous.get('ministryRejected',[])+row.get('ministryRejected',[])))}
    return [{**row,'referenceId':_reference_id(row.get('n'))} for row in rows.values()]


def _catalog_guard(g):
    if g.get('temporaryStructureLock'):
        raise HTTPException(409,'Estrutura ministerial bloqueada: operação de referência não permitida')
    if g.get('locked') or g.get('final') or g.get('temporaryFullLock'):
        raise HTTPException(409,'Competição bloqueada: operação de referência não permitida')


def _catalog_no_retroactive_bet(c,g,key):
    # Changing a pending proposal status would change the existing scoring
    # view for a legacy bet using that name. Refuse rather than rewrite it.
    if not any(norm(p.get('name'))==key and p.get('status')=='pending'
               for p in g.get('ministryProposals',[])):
        return
    for (raw,) in c.execute("SELECT bet FROM users WHERE bet IS NOT NULL"):
        if any(norm(r.get('n'))==key for r in json.loads(raw).get('rows',[])):
            raise HTTPException(409,'Denominação presente em palpite anterior; criação ou vínculo administrativo não pode alterar a apuração')


def _ministry_known_names(g):
    """Names that may be used in newly submitted guesses; never infer aliases."""
    names={norm(x) for x in g.get('reference',[]) if norm(x)}
    names|={norm(x) for x in g.get('ministryApprovedDistinct',[]) if norm(x)}
    for official in g.get('official',[])+g.get('published',[])+_catalog_rows(g):
        names.add(norm(official.get('n')))
        names.update(norm(x) for x in official.get('ministryAliases',[]) if norm(x))
    return names


def _ministry_locked_names(g):
    """Compute the active lock closure using ALL published names and aliases."""
    frozen={norm(x) for x in g.get('lockedPastas',[])+g.get('temporaryLockedPastas',[]) if norm(x)}
    for official in g.get('published',[]):
        frozen.add(norm(official.get('n')))
        frozen.update(_approved_ministry_aliases(official))
    # Resolve lock closure across catalog and official aliases, including
    # a later publication of a catalog reference.
    clusters=[{norm(o.get('n'))}|_approved_ministry_aliases(o)
              for o in g.get('official',[])+g.get('published',[])+_catalog_rows(g)]
    while True:
        before=len(frozen)
        for names in clusters:
            if names & frozen: frozen.update(names)
        if len(frozen)==before: return frozen


def _ministry_row_protected(row, locked):
    return norm(row.get('n')) in locked or norm(row.get('origin')) in locked


def _validate_ministry_bet_transition(g, new, old):
    """Fail closed on direct API edits, alias re-creation and structural bypass."""
    known=_ministry_known_names(g)
    locked=_ministry_locked_names(g)
    old_rows=old.get('rows',[]) if isinstance(old,dict) else []
    new_rows=new.get('rows',[]) if isinstance(new,dict) else []
    if g.get('temporaryStructureLock'):
        from collections import Counter
        def structural(rows):
            return Counter((norm(row.get('n')),row.get('a'),norm(row.get('origin')))
                           for row in rows)
        if structural(old_rows)!=structural(new_rows):
            raise HTTPException(409,'Estrutura ministerial temporariamente bloqueada')
    from collections import Counter
    old_protected=Counter(json.dumps(row,sort_keys=True,ensure_ascii=False) for row in old_rows
                          if _ministry_row_protected(row,locked))
    new_protected=Counter(json.dumps(row,sort_keys=True,ensure_ascii=False) for row in new_rows
                          if _ministry_row_protected(row,locked))
    if old_protected!=new_protected:
        raise HTTPException(409,'Pasta bloqueada ou estrutura relacionada: alterações não permitidas')
    # A new structural row must never name a protected origin. This also
    # forbids changing a pre-existing row to point at a locked origin.
    old_unknown=Counter(json.dumps(row,sort_keys=True,ensure_ascii=False) for row in old_rows
                        if norm(row.get('n')) not in known)
    new_unknown=Counter(json.dumps(row,sort_keys=True,ensure_ascii=False) for row in new_rows
                        if norm(row.get('n')) not in known)
    if any(count>old_unknown.get(signature,0) for signature,count in new_unknown.items()):
        names=sorted({json.loads(signature).get('n','') for signature,count in new_unknown.items()
                      if count>old_unknown.get(signature,0)})
        raise HTTPException(409,'Nova denominação ministerial exige conferência administrativa prévia: '+', '.join(names))
    # A structural origin with an unreviewed denomination is also unsafe:
    # otherwise a known new ministry could refer to a locked ministry by
    # spelling it differently. Preserve genuinely legacy rows only unchanged.
    old_unknown_origins=Counter(
        json.dumps(row,sort_keys=True,ensure_ascii=False) for row in old_rows
        if norm(row.get('origin')) and norm(row.get('origin')) not in known)
    new_unknown_origins=Counter(
        json.dumps(row,sort_keys=True,ensure_ascii=False) for row in new_rows
        if norm(row.get('origin')) and norm(row.get('origin')) not in known)
    if any(count>old_unknown_origins.get(signature,0)
           for signature,count in new_unknown_origins.items()):
        names=sorted({json.loads(signature).get('origin','') for signature,count in new_unknown_origins.items()
                      if count>old_unknown_origins.get(signature,0)})
        raise HTTPException(409,'Pasta de origem não reconhecida: solicite conferência administrativa: '+', '.join(names))
    # Legacy unresolved guesses survive only unchanged. Approved aliases
    # of locked ministries are covered by the protected-row multiset above.


@app.post('/api/own/register')
def register_open_bet(body:dict,uid=Depends(session)):
    """Explicitly register open rows; preserve the stored draft and frozen definitive data."""
    if not uid: raise HTTPException(403,'Use administração')
    if body.get('confirm') is not True:
        raise HTTPException(422,'Confirme o registro das pastas abertas')
    with connect() as c:
        c.execute('BEGIN IMMEDIATE')
        game_rev,g=game(c)
        if not g or not g.get('reference') or g.get('locked') or g.get('final') or g.get('temporaryFullLock'):
            raise HTTPException(409,'Competição indisponível ou bloqueada')
        user=c.execute("SELECT nick,revision,bet,account_uuid FROM users WHERE id=? AND status='active'",(uid,)).fetchone()
        if not user: raise HTTPException(403,'Conta indisponível')
        nick,rev,raw,identity=user
        if body.get('revision')!=rev or body.get('gameRevision')!=game_rev:
            raise HTTPException(409,'Dados ou bloqueios alterados. Recarregue a página antes de confirmar novamente.')
        submitted=body.get('bet')
        if not isinstance(submitted,dict) or not isinstance(submitted.get('rows'),list) or len(submitted['rows'])>200:
            raise HTTPException(422,'Aposta inválida')
        validate_bet(submitted,check_party=False)
        previous=json.loads(raw) if raw else {}
        locked=_ministry_locked_names(g)
        protected=lambda row:_ministry_row_protected(row,locked)
        bet={**submitted,'nick':nick,'rows':[row for row in submitted['rows'] if not protected(row)]
             +[row for row in previous.get('rows',[]) if protected(row)]}
        if g.get('extrasLocked'):
            bet['total']=previous.get('total',40)
            bet['extras']=previous.get('extras',{})
        if len(bet['rows'])>200: raise HTTPException(422,'Limite de 200 registros excedido')
        validate_bet(bet,strict=True,check_party=False)
        # Validate changed/open rows without revalidating historical party labels.
        from collections import Counter
        old_rows=Counter(json.dumps(row,sort_keys=True,ensure_ascii=False) for row in previous.get('rows',[]))
        for row in bet['rows']:
            signature=json.dumps(row,sort_keys=True,ensure_ascii=False)
            if old_rows[signature]: old_rows[signature]-=1
            else: validate_bet({'rows':[row]},check_party=True)
        _validate_ministry_bet_transition(g,bet,previous)
        encoded=json.dumps(bet,ensure_ascii=False,allow_nan=False)
        if len(encoded.encode())>200000: raise HTTPException(413,'Aposta muito grande')
        audit(c,'bet_update',{'uid':uid,'account_uuid':identity,'previous':json.loads(raw) if raw else None,'bet':bet})
        c.execute('UPDATE users SET revision=?,bet=? WHERE id=?',(rev+1,encoded,uid))
        return {'revision':rev+1,'bet':bet,'gameRevision':game_rev}


@app.put('/api/own')
def save_own(update:Update,uid=Depends(session)):
    if uid==0: raise HTTPException(403,'Use administração')
    with connect() as c:
        c.execute('BEGIN IMMEDIATE'); _,g=game(c)
        if not g or not g.get('reference'):
            raise HTTPException(409,'Competição ainda não configurada pelo administrador')
        if g and (g.get('locked') or g.get('final') or g.get('temporaryFullLock')): raise HTTPException(409,'Rodada encerrada ou bloqueio total administrativo ativo')
        nick,rev,old_d,old_b=c.execute('SELECT nick,revision,draft,bet FROM users WHERE id=?',(uid,)).fetchone()
        if rev!=update.revision: raise HTTPException(409,'Recarregue a página')
        d=update.state.get('draft'); bet=update.state.get('bet')
        for value in (d,bet):
            if value is not None:
                if not isinstance(value,dict) or not isinstance(value.get('rows'),list) or len(value['rows'])>200: raise HTTPException(422,'Aposta inválida')
                validate_bet(value, strict=value is bet, check_party=value is bet and value != (json.loads(old_b) if old_b else None))
                value['nick']=nick
        g=g or {}
        for new, previous in ((d,old_d),(bet,old_b)):
            prior=json.loads(previous) if previous else {}
            new=new or {}
            _validate_ministry_bet_transition(g,new,prior)
            if g.get('extrasLocked') and (new.get('extras',{})!=prior.get('extras',{}) or str(new.get('total',40))!=str(prior.get('total',40))): raise HTTPException(409,'Palpites extras e total bloqueados')
        identity=c.execute('SELECT account_uuid FROM users WHERE id=?',(uid,)).fetchone()[0]
        audit(c,'bet_update',{'uid':uid,'account_uuid':identity,'previous':json.loads(old_b) if old_b else None,'bet':bet})
        raw=json.dumps([d,bet],ensure_ascii=False,allow_nan=False)
        if len(raw.encode())>200000: raise HTTPException(413,'Aposta muito grande')
        if not c.execute("SELECT 1 FROM users WHERE id=? AND status='active'",(uid,)).fetchone(): raise HTTPException(403,'Conta indisponível')
        c.execute('UPDATE users SET revision=?,draft=?,bet=? WHERE id=?',(rev+1,json.dumps(d) if d else None,json.dumps(bet) if bet else None,uid))
    return {'revision':rev+1}

def throttle(request, kind):
    key=kind+':'+(request.client.host if request.client else 'unknown'); now=int(time.time())
    with connect() as c:
        c.execute('BEGIN IMMEDIATE')
        r=c.execute('SELECT count,since FROM attempts WHERE key=?',(key,)).fetchone()
        if r and now-r[1]<300 and r[0]>=20: raise HTTPException(429,'Muitas tentativas. Tente em cinco minutos.')
        c.execute('INSERT OR REPLACE INTO attempts VALUES(?,?,?)',(key,r[0]+1 if r and now-r[1]<300 else 1,r[1] if r and now-r[1]<300 else now))

def integer(v,low=0):
    try: return not isinstance(v,bool) and float(v)==int(float(v)) and low<=int(float(v))<=10000
    except (TypeError,ValueError,OverflowError): return False

def validate_bet(b,strict=False,check_party=True):
    if strict and not integer(b.get('total'),1): raise HTTPException(422,'Total inválido')
    names=[]
    for r in b['rows']:
        if not isinstance(r,dict) or any(not isinstance(r.get(k,''),str) or len(r.get(k,''))>500 for k in ('n','a','origin','person','party','status')): raise HTTPException(422,'Registro inválido')
        if r.get('a') not in ('Manter','Criar','Extinguir','Fundir','Dividir','Renomear',''): raise HTTPException(422,'Ação inválida')
        if r.get('status','') not in ('','Permanece','Novo titular'): raise HTTPException(422,'Situação inválida')
        if check_party and r.get('party') and norm(r['party']) not in {norm(x) for x in PARTIES}: raise HTTPException(422,'Selecione um partido da lista')
        names.append(norm(r.get('n')))
    if strict and (not names or '' in names or len(set(names))!=len(names) or any(not r.get('a') for r in b['rows'])): raise HTTPException(422,'Pastas inválidas ou duplicadas')
    e=b.get('extras',{})
    if not isinstance(e,dict) or any(k not in ('0','1','2','3') or (v not in ('',None) and not integer(v)) for k,v in e.items()): raise HTTPException(422,'Extras inválidos')

def audit(c,action,detail): c.execute('INSERT INTO audit(ts,action,detail) VALUES(?,?,?)',(int(time.time()),action,json.dumps(detail,ensure_ascii=False)))

@app.get('/api/users',dependencies=[Depends(admin)])
def users():
    with connect() as c:
        return [dict(id=i,nick=n,status=s,registered=bool(b)) for i,n,s,b in c.execute('SELECT id,nick,status,bet FROM users ORDER BY nick')]

@app.post('/api/users/{uid}',dependencies=[Depends(admin)])
def manage(uid:int,body:dict):
    action=body.get('action')
    allowed={'delete':'deleted','suspend':'suspended','activate':'active'}
    if action not in (*allowed,'purge','password'):
        raise HTTPException(422,'Ação inválida')
    if action=='purge' and body.get('confirm')!='EXCLUIR':
        raise HTTPException(409,'Exclusão definitiva exige confirmação')
    pw=body.get('password')
    if action=='password' and (not isinstance(pw,str) or not 10<=len(pw)<=128):
        raise HTTPException(422,'Senha de 10 a 128 caracteres')
    intent=None
    with connect() as c:
        c.execute('BEGIN IMMEDIATE')
        current=c.execute('SELECT nick,status,account_uuid FROM users WHERE id=?',(uid,)).fetchone()
        if not current: raise HTTPException(404,'Conta inexistente')
        nick,status,identity=current
        if action=='purge' and status!='deleted':
            raise HTTPException(409,'Exclua logicamente primeiro')
        if os.getenv('DELETION_LEDGER_REQUIRED')=='1':
            if not identity: raise RuntimeError('RC05_LEGACY_IDENTITY_ENROLLMENT_REQUIRED')
            txid,seq=rec.begin(c,identity,action)
            intent=(txid,seq,identity)
        if action in allowed:
            c.execute('UPDATE users SET status=? WHERE id=?',(allowed[action],uid))
        elif action=='purge':
            rec.scrub(c,uid,identity,nick)
        elif action=='password':
            salt=secrets.token_hex(16)
            c.execute('UPDATE users SET salt=?,password=? WHERE id=?',(salt,digest(pw,salt),uid))
        c.execute('DELETE FROM sessions WHERE uid=?',(uid,))
        if action=='purge': audit(c,'participant_purge',{'deleted':True})
        else: audit(c,'participant_'+action,{'id':uid,'account_uuid':identity})
    if intent:
        # If interrupted, pending journal intent blocks subsequent requests.
        with sqlite3.connect(DB,timeout=10) as c:
            rec.complete(c,intent[0],intent[2],action,intent[1])
    return {'ok':True}

@app.post('/api/publish',dependencies=[Depends(admin)])
def publish(body:dict):
    with connect() as c:
        c.execute('BEGIN IMMEDIATE');rev,g=game(c)
        if not g or g.get('final'): raise HTTPException(409,'Apuração indisponível')
        if body.get('revision')!=rev: raise HTTPException(409,'Recarregue a página')
        if body.get('extras'):
            g['extrasLocked']=True
            e=g.get('extras',{});validate_bet({'rows':[],'extras':e});g['publishedExtras']=e.copy()
        else:
            idx=body.get('index');rows=g.get('official',[])
            if not isinstance(idx,int) or not 0<=idx<len(rows): raise HTTPException(422,'Registro inválido')
            r=rows[idx].copy();validate_bet({'rows':[r]})
            key=norm(r.get('n'))
            if any(key in _approved_ministry_aliases(x) and norm(x.get('n'))!=key for x in g.get('published',[])+g.get('official',[])+_catalog_rows(g)):
                raise HTTPException(409,'Denominação vinculada a outra referência; revogue a equivalência antes de publicar separadamente')
            if not norm(r.get('n')) or not r.get('source','').strip() or not (r.get('structureConfirmed') or any(r.get(k) for k in ('person','party','status'))): raise HTTPException(422,'Informe fonte e pelo menos um campo confirmado')
            approved_ministry_aliases=_approved_ministry_aliases(r)|set().union(*(_approved_ministry_aliases(x) for x in _catalog_rows(g) if norm(x.get('n'))==norm(r.get('n'))))
            r['ministryAliases']=sorted(approved_ministry_aliases)
            g['lockedPastas']=sorted(set(g.get('lockedPastas',[]))|{norm(r['n'])}|approved_ministry_aliases|{norm(x) for x in body.get('related',[]) if isinstance(x,str) and x.strip()});g['extrasLocked']=True
            published=g.get('published',[]); r['nameAliases']=next((x.get('nameAliases',[]) for x in published if norm(x.get('n'))==norm(r['n']) and norm(x.get('person'))==norm(r.get('person'))),[]);oldkey=r.get('publishedKey',norm(r['n']));published=[x for x in published if norm(x['n'])!=oldkey and norm(x['n'])!=norm(r['n'])];published.append(r);g['published']=published;rows[idx]['publishedKey']=norm(r['n'])
        audit(c,'publish',{'index':body.get('index'),'extras':bool(body.get('extras'))});c.execute('UPDATE game SET revision=?,state=? WHERE id=1',(rev+1,json.dumps(g,ensure_ascii=False)))
    return {'revision':rev+1,'state':g}

def validate_final(g):
    rows=g.get('published',[])
    if not integer(g.get('total'),1) or not rows or any(not r.get('structureConfirmed') or (r.get('a')!='Extinguir' and not all(r.get(k) for k in ('person','party','status'))) for r in rows): raise HTTPException(422,'Publique e confirme todos os resultados antes de finalizar')
    if len([r for r in rows if r.get('a')!='Extinguir'])!=int(g['total']): raise HTTPException(422,'Total oficial deve coincidir com as pastas publicadas não extintas')

@app.post('/api/ministry-proposals')
def propose_ministry(body:dict,uid=Depends(session)):
    """Request review without creating a guess, lock exception or scoring entry."""
    if uid==0: raise HTTPException(403,'Use a conta participante')
    name=body.get('name','')
    if not isinstance(name,str) or not 1<=len(name.strip())<=300:
        raise HTTPException(422,'Informe uma denominação ministerial válida')
    key=norm(name)
    with connect() as c:
        c.execute('BEGIN IMMEDIATE')
        revision,g=game(c)
        if not g or g.get('final') or g.get('locked') or g.get('temporaryFullLock') or g.get('temporaryStructureLock'):
            raise HTTPException(409,'Solicitações indisponíveis com bloqueio total ou estrutural ativo')
        if key in _ministry_known_names(g):
            raise HTTPException(409,'Denominação já reconhecida; confira se a pasta está bloqueada')
        proposals=list(g.get('ministryProposals',[]))
        previous=next((r for r in proposals if norm(r.get('name'))==key),None)
        if previous:
            return {'status':previous.get('status','pending'),
                    'message':'Denominação já registrada para conferência administrativa'}
        if len(proposals)>=200:
            raise HTTPException(422,'Limite de solicitações de conferência atingido')
        proposals.append({'name':name.strip(),'status':'pending'})
        g['ministryProposals']=proposals
        audit(c,'ministry_proposal',{'name':key})
        c.execute('UPDATE game SET revision=?,state=? WHERE id=1',
                  (revision+1,json.dumps(g,ensure_ascii=False)))
    return {'status':'pending','message':'Solicitação recebida. A pasta só poderá ser usada após conferência.'}


@app.get('/api/ministry-reference-catalog',dependencies=[Depends(admin)])
def ministry_reference_catalog():
    with connect() as c:
        _,g=game(c)
        return [{'id':row['referenceId'],'name':row['n'],
                 'aliases':row.get('ministryAliases',[])} for row in _catalog_targets(g or {})]


@app.get('/api/ministry-proposals',dependencies=[Depends(admin)])
def pending_ministry_proposals():
    with connect() as c:
        revision,g=game(c)
        g=g or {}
        from difflib import SequenceMatcher
        candidates=_catalog_targets(g)
        output=[]
        for item in g.get('ministryProposals',[]):
            name=norm(item.get('name'))
            matches=sorted((dict(official=x.get('n',''),referenceId=x['referenceId'],
                                 similarity=round(100*SequenceMatcher(None,name,norm(x.get('n'))).ratio()))
                            for x in candidates),key=lambda x:-x['similarity'])
            output.append({**item,'revision':revision,'suggestions':matches})
        return output


@app.post('/api/ministry-proposal-review',dependencies=[Depends(admin)])
def decide_ministry_proposal(body:dict):
    """Approve truly distinct names or reject them. Similarity never decides."""
    name=body.get('name','')
    decision=body.get('decision')
    if not isinstance(name,str) or not norm(name) or decision not in ('distinct','reject','create-reference'):
        raise HTTPException(422,'Informe denominação e decisão administrativa')
    key=norm(name)
    with connect() as c:
        c.execute('BEGIN IMMEDIATE')
        revision,g=game(c)
        if not g or g.get('final'):
            raise HTTPException(409,'Conferência indisponível após finalização')
        if g.get('temporaryStructureLock'):
            raise HTTPException(409,'Estrutura ministerial bloqueada: não é possível aprovar novas denominações')
        if body.get('revision')!=revision:
            raise HTTPException(409,'Outras alterações ocorreram. Atualize a conferência.')
        proposals=g.get('ministryProposals',[])
        proposal=next((r for r in proposals if norm(r.get('name'))==key),None)
        if not proposal or proposal.get('status')!='pending':
            raise HTTPException(404,'Solicitação pendente não encontrada')
        approved={norm(x) for x in g.get('ministryApprovedDistinct',[])}
        if decision=='create-reference':
            _catalog_guard(g)
            principal=body.get('referenceName','')
            if not isinstance(principal,str) or not 1<=len(principal.strip())<=300 or not norm(principal):
                raise HTTPException(422,'Informe a denominação principal da referência')
            principal=principal.strip(); primary=norm(principal)
            forbidden=_ministry_known_names(g)|_ministry_locked_names(g)
            if key in forbidden or primary in forbidden:
                raise HTTPException(409,'Denominação ou referência já reconhecida ou bloqueada')
            if any(norm(p.get('name'))==primary and p is not proposal for p in proposals):
                raise HTTPException(409,'Denominação principal já possui outra proposta')
            _catalog_no_retroactive_bet(c,g,key)
            aliases=[] if primary==key else [key]
            g.setdefault('ministryReferenceCatalog',[]).append({'n':principal,'referenceId':_reference_id(principal),'ministryAliases':aliases,'ministryRejected':[]})
            approved.add(primary)
            proposal['referenceName']=principal
            proposal['status']='approved-distinct' if primary==key else 'approved-alias'
            if aliases:
                g.setdefault('ministryReviewHistory',[]).append({'official':primary,'name':key,'action':'approve','at':int(time.time()),'actor':'admin'})
            audit(c,'ministry_reference_create',{'name':key,'reference':principal,'actor':'admin'})
        if decision=='distinct':
            _catalog_guard(g)
            if key in _ministry_known_names(g) or key in _ministry_locked_names(g):
                raise HTTPException(409,'Denominação já vinculada ou bloqueada; não pode ser aprovada como distinta')
            approved.add(key)
        if decision!='create-reference':
            proposal['status']='approved-distinct' if decision=='distinct' else 'rejected'
        g['ministryApprovedDistinct']=sorted(approved)
        audit(c,'ministry_proposal_review',{'name':key,'decision':decision})
        c.execute('UPDATE game SET revision=?,state=? WHERE id=1',
                  (revision+1,json.dumps(g,ensure_ascii=False)))
    return {'ok':True,'revision':revision+1,'status':proposal['status']}


def ministry_candidates(c, g):
    """Suggested names only. Never infer or grant aliases automatically."""
    from difflib import SequenceMatcher
    official_by_name={norm(row.get('n')):row for row in _catalog_targets(g)}
    official=list(official_by_name.values())
    known=set(official_by_name)
    suggestions={}
    for (raw,) in c.execute("SELECT bet FROM users WHERE status='active' AND bet IS NOT NULL"):
        seen=set()
        for row in json.loads(raw).get('rows',[]):
            name=row.get('n','')
            key=norm(name)
            if key:
                suggestions.setdefault(key,dict(name=name,count=0))
                # Count participants, not duplicated rows.
                if key not in seen:
                    suggestions[key]['count']+=1
                    seen.add(key)
    # Proposals are reviewable even before any participant can use them.
    # Keep real bet counts and the original proposal spelling.
    for proposal in g.get('ministryProposals',[]):
        name=proposal.get('name','')
        key=norm(name)
        if key and key not in known and proposal.get('status','pending')=='pending':
            suggestions.setdefault(key,dict(name=name,count=0))
    proposal_names={norm(p.get('name')):p.get('name') for p in g.get('ministryProposals',[]) if norm(p.get('name'))}
    result=[]
    for o in official:
        target=norm(o.get('n'))
        aliases=_approved_ministry_aliases(o)
        rejected={norm(x) for x in o.get('ministryRejected',[])}
        events=[e for e in g.get('ministryReviewHistory',[]) if norm(e.get('official'))==target]
        # Recover decided pairs even without bets; do not invent decisions
        # or expose a decided proposal as pending against unrelated targets.
        candidates=dict(suggestions)
        for name in o.get('ministryAliases',[])+o.get('ministryRejected',[])+[e.get('name') for e in events]:
            key=norm(name)
            if key and key!=target:
                candidates.setdefault(key,dict(name=proposal_names.get(key,name),count=0))
        for key,data in candidates.items():
            if key==target: continue
            if _ministry_pair_forbidden(target,key): continue
            # Distinct official results cannot be collapsed into one.
            if key in {norm(r.get('n')) for r in g.get('official',[])+g.get('published',[])} and key not in aliases and key not in rejected and not _ratified_unpublished_variant(g,target,key):
                continue
            ratio=SequenceMatcher(None,target,key).ratio()
            last=next((e for e in reversed(events) if norm(e.get('name'))==key),None)
            status=('approved' if key in aliases else
                    'revoked' if last and last.get('action')=='revoke' else
                    'rejected' if key in rejected else 'pending')
            result.append(dict(official=o.get('n',''),referenceId=o['referenceId'],name=data['name'],
                               count=data['count'],similarity=round(100*ratio),
                               explicitProposal=key in proposal_names,
                               approved=key in aliases,rejected=key in rejected,
                               status=status,decidedAt=last.get('at') if last else None,
                               published=any(norm(row.get('n'))==target for row in g.get('published',[]))))
    return sorted(result,key=lambda item:(-item['similarity'],item['official'],item['name']))


@app.get('/api/ministry-review-history',dependencies=[Depends(admin)])
def ministry_review_history():
    with connect() as c:
        _,g=game(c)
        return (g or {}).get('ministryReviewHistory',[])


@app.get('/api/ministry-review',dependencies=[Depends(admin)])
def ministry_review():
    with connect() as c:
        revision,g=game(c)
        return [{**item,'revision':revision} for item in ministry_candidates(c,g or {})]


@app.post('/api/ministry-review',dependencies=[Depends(admin)])
def review_ministry(body:dict):
    """Explicit administrator approval/rejection; original bets remain untouched."""
    with connect() as c:
        c.execute('BEGIN IMMEDIATE')
        revision,g=game(c)
        if not g or g.get('final'):
            raise HTTPException(409,'Apuração finalizada ou ainda não configurada')
        if g.get('temporaryStructureLock'):
            raise HTTPException(409,'Estrutura ministerial bloqueada: não é possível alterar equivalências')
        if g.get('temporaryFullLock') or g.get('locked'):
            raise HTTPException(409,'Competição bloqueada: não é possível alterar equivalências')
        if body.get('revision')!=revision:
            raise HTTPException(409,'A lista de ministérios mudou. Atualize a revisão.')
        reference_id=body.get('referenceId')
        registered=_catalog_targets(g)
        if reference_id is not None:
            target=next((r for r in registered if r['referenceId']==reference_id),None)
            if not target or (body.get('official') is not None and norm(body['official'])!=norm(target['n'])):
                raise HTTPException(422,'Referência ministerial inválida ou inexistente')
            official=norm(target['n'])
        else:
            # Compatibility for existing API tests and older official-result clients.
            # New administrative catalog operations require the stable ID.
            official=norm(body.get('official'))
            if not any(norm(r.get('n'))==official for r in g.get('official',[])+g.get('published',[])):
                raise HTTPException(422,'Selecione uma referência ministerial válida pelo identificador')
        alias=norm(body.get('name'))
        approve=body.get('approve')
        if not official or not alias or type(approve) is not bool:
            raise HTTPException(422,'Informe pasta oficial, denominação e decisão')
        official_targets=[r for r in g.get('official',[])+g.get('published',[]) if norm(r.get('n'))==official]
        catalog_targets=[r for r in _catalog_rows(g) if norm(r.get('n'))==official]
        targets=official_targets+catalog_targets
        catalog_only=not official_targets
        if catalog_only:
            _catalog_guard(g)
            if not catalog_targets:
                principal=next((row.get('n') for row in _catalog_targets(g) if norm(row.get('n'))==official),None)
                if not principal: raise HTTPException(404,'Referência ministerial não encontrada')
                row={'n':principal,'referenceId':_reference_id(principal),'ministryAliases':[],'ministryRejected':[]}
                g.setdefault('ministryReferenceCatalog',[]).append(row)
                targets=[row]
            if approve and ({official,alias}&_ministry_locked_names(g)):
                raise HTTPException(409,'Referência ou denominação bloqueada: vínculo administrativo indisponível')
            _catalog_no_retroactive_bet(c,g,alias)
        if alias==official:
            raise HTTPException(422,'A denominação principal não pode ser vinculada a si mesma')
        if approve and _ministry_pair_forbidden(official,alias):
            raise HTTPException(409,'GER-111-A: Segurança Pública e Justiça e Segurança Pública são pastas distintas')
        same_ratified_group=_ratified_unpublished_variant(g,official,alias)
        if approve and _ratified_ministry_group(official) and _ratified_ministry_group(official)==_ratified_ministry_group(alias) and not same_ratified_group:
            raise HTTPException(409,'Vincule somente a variante não publicada à referência principal ratificada')
        # Accept aliases only if an active registered participant used the denomination.
        existing={norm(r.get('n')) for (raw,) in c.execute(
            "SELECT bet FROM users WHERE status='active' AND bet IS NOT NULL"
        ) for r in json.loads(raw).get('rows',[])}
        proposals=g.get('ministryProposals',[])
        proposal=next((p for p in proposals if norm(p.get('name'))==alias),None)
        prior_decision=any(alias in {norm(x) for x in r.get('ministryAliases',[])+r.get('ministryRejected',[])}
                           for r in targets)
        if alias not in existing and not proposal and not prior_decision and alias not in _ministry_known_names(g):
            raise HTTPException(422,'Denominação não encontrada em palpites ou solicitações')
        if alias!=official:
            if approve and not same_ratified_group and alias in {norm(x) for x in g.get('ministryApprovedDistinct',[])}:
                raise HTTPException(409,'Pasta já aprovada como distinta; decisões conflitantes não permitidas')
            if approve and not same_ratified_group and alias in {norm(x) for x in g.get('reference',[])}:
                raise HTTPException(409,'Denominação pertence à estrutura ministerial de referência')
            # One participant denomination cannot count toward two distinct ministries.
            collision=[r.get('n') for r in g.get('official',[])+g.get('published',[])+_catalog_rows(g)
                       if norm(r.get('n'))!=official and ((norm(r.get('n'))==alias and not same_ratified_group)
                           or alias in {norm(x) for x in r.get('ministryAliases',[])})]
            if collision and (approve or (proposal and proposal.get('status')=='approved-alias')):
                raise HTTPException(409,'Denominação já vinculada à pasta '+str(collision[0]))
        published=any(norm(r.get('n'))==official for r in g.get('published',[]))
        # Capture definitive closure before removing any alias.
        definitive_before=_ministry_locked_names({**g,'temporaryLockedPastas':[]})
        was_approved=any(alias in {norm(x) for x in r.get('ministryAliases',[])} for r in targets)
        was_rejected=any(alias in {norm(x) for x in r.get('ministryRejected',[])} for r in targets)
        if (approve and was_approved) or (not approve and was_rejected and not was_approved):
            raise HTTPException(409,'Esta equivalência já possui a decisão solicitada')
        action='approve' if approve else 'revoke' if was_approved else 'reject'
        for r in targets:
            existing_aliases={norm(x) for x in r.get('ministryAliases',[]) if norm(x)}
            rejected={norm(x) for x in r.get('ministryRejected',[]) if norm(x)}
            if approve and alias!=official:
                existing_aliases.add(alias)
                rejected.discard(alias)
            else:
                existing_aliases.discard(alias)
                if alias!=official: rejected.add(alias)
            r['ministryAliases']=sorted(existing_aliases)
            r['ministryRejected']=sorted(rejected)
        # A newly approved variant of a published ministry becomes immediately
        # immutable for participants. Revocation never reopens published locks.
        if approve and (published or official in definitive_before or alias in definitive_before):
            g['lockedPastas']=sorted(set(g.get('lockedPastas',[]))|{alias,official})
        # A catalog alias may have become definitively protected after the
        # reference was published or permanently locked. Never reopen it.
        if action=='revoke' and alias in definitive_before:
            g['lockedPastas']=sorted(set(g.get('lockedPastas',[]))|{alias})
        if proposal:
            proposal['status']='approved-alias' if approve else 'rejected'
            if approve: proposal['referenceName']=next(r.get('n') for r in targets)
            else: proposal.pop('referenceName',None)
        # Append-only decision audit. Legacy decisions without historical
        # timestamps remain current decisions; never invent past events.
        g.setdefault('ministryReviewHistory',[]).append({
            'official':official,'name':alias,'action':action,
            'at':int(time.time()),'actor':'admin'})
        audit(c,'ministry_review',{'official':official,'alias':alias,'approve':approve,'action':action})
        c.execute('UPDATE game SET revision=?,state=? WHERE id=1',
                  (revision+1,json.dumps(g,ensure_ascii=False)))
    return {'revision':revision+1,'ok':True}


def canonical_bet_for_scoring(bet, g, provenance=None):
    """Read-only scoring view: resolve approved ministry aliases, never duplicate rewards."""
    official=g.get('published',[])
    by_alias={}
    for o in official:
        name=norm(o.get('n'))
        catalog_aliases=set().union(*(_approved_ministry_aliases(r) for r in _catalog_rows(g) if norm(r.get('n'))==name))
        for alias in {name}|_approved_ministry_aliases(o)|catalog_aliases:
            if alias:
                by_alias.setdefault(alias,set()).add(name)
    rows=bet.get('rows',[])
    # A denomination awaiting an explicit decision has no competitive effect
    # (including provisional penalties) until the administrator resolves it.
    pending={norm(p.get('name')) for p in g.get('ministryProposals',[])
             if p.get('status')=='pending'}
    # Choose exact-name bet rows first, then approved aliases, once per ministry.
    candidates=[]
    for index,row in enumerate(rows):
        name=norm(row.get('n'))
        if name in pending and name not in by_alias:
            continue
        target_set=by_alias.get(name,set())
        if len(target_set)==1:
            target=next(iter(target_set))
            candidates.append((0 if name==target else 1,index,target,row))
        else: candidates.append((2,index,None,row))
    chosen=set()
    output=[]
    for _,index,target,row in sorted(candidates,key=lambda item:(item[0],item[1])):
        if target:
            if target in chosen: continue
            chosen.add(target)
            original=next(x for x in official if norm(x.get('n'))==target)
            alias_map={norm(x):norm(original.get('n')) for x in original.get('ministryAliases',[])}
            # Preserve structural origin unless it has an approved official alias.
            origin_key=norm(row.get('origin'))
            resolved_origin=by_alias.get(origin_key,set())
            origin=next(iter(resolved_origin)) if len(resolved_origin)==1 else row.get('origin','')
            output.append({**row,'n':original.get('n'),'origin':origin})
        else:
            output.append(row.copy())
        if provenance is not None: provenance.append(index)
    return {**bet,'rows':output}


def collective_ministry_counts(c,g):
    """Anonymous counts of definitive bets, only for definitively closed folders.

    The same read-only scoring projection selects exact names before aliases.
    For a folder closed before publication, use its approved catalog/official
    decision as the projection target without inventing a published result.
    """
    definitive=_ministry_locked_names({**g,'temporaryLockedPastas':[]})
    published={norm(r.get('n')):r for r in g.get('published',[])}
    targets={norm(r.get('n')):r for r in _catalog_targets(g)}
    targets.update(published)
    # Published records are authoritative. For an unpublished locked principal,
    # include approved aliases, but never collapse separately published rows.
    projection=[]
    for key,row in targets.items():
        if key not in definitive: continue
        aliases=_approved_ministry_aliases(row)
        aliases.update(*( _approved_ministry_aliases(x) for x in _catalog_rows(g) if norm(x.get('n'))==key))
        aliases-=set(published)-{key}
        projection.append({**row,'ministryAliases':sorted(aliases)})
    absorbed={alias for row in projection for alias in _approved_ministry_aliases(row)
              if alias!=norm(row.get('n')) and alias not in published}
    projection=[row for row in projection if norm(row.get('n')) not in absorbed]
    eligible={norm(row.get('n')):row.get('n') for row in projection}
    view={**g,'published':projection}
    buckets={}
    for (raw,) in c.execute("SELECT bet FROM users WHERE status='active' AND bet IS NOT NULL"):
        seen=set()
        for row in canonical_bet_for_scoring(json.loads(raw),view).get('rows',[]):
            key=norm(row.get('n'))
            if key not in eligible or key in seen: continue
            seen.add(key)
            bucket=buckets.setdefault(key,{'ministry':eligible[key],'participantCount':0,'titulars':{}})
            bucket['participantCount']+=1
            person=norm(row.get('person'))
            if person and row.get('a')!='Extinguir':
                item=bucket['titulars'].setdefault(person,{'name':row.get('person'),'count':0})
                item['count']+=1
    result=[]
    for bucket in buckets.values():
        # Do not expose individual guesses in a single-participant aggregate.
        if bucket['participantCount']<2: continue
        # Suppress the whole breakdown if any cell or its complement is
        # a singleton; totals must not reconstruct a suppressed cell.
        cells=list(bucket['titulars'].values())
        total=bucket['participantCount']
        residual=total-sum(x['count'] for x in cells)
        if residual==1 or any(x['count']==1 or total-x['count']==1 for x in cells):
            continue
        result.append({**bucket,'titulars':sorted(cells,key=lambda x:(-x['count'],norm(x['name'])))})
    return sorted(result,key=lambda x:norm(x['ministry']))


@app.get('/api/collective-quotations')
def collective_quotations(uid=Depends(session)):
    with connect() as c:
        _,g=game(c)
        # During ongoing reconciliation, successive snapshots may reveal
        # an individual's legacy guess by differencing. Release only after
        # finalization, when administrative equivalences are immutable.
        if not g or not g.get('final'):
            return {'ministries':[]}
        return {'ministries':collective_ministry_counts(c,g)}


@app.get('/api/official-preview',dependencies=[Depends(admin)])
def official_preview(index:int):
    """Read-only preview. Does not publish, lock a ministry or mutate the game."""
    with connect() as c:
        revision,g=game(c)
        if not g or g.get('final'):
            raise HTTPException(409,'Prévia indisponível após a finalização')
        rows=g.get('official',[])
        if not 0<=index<len(rows):
            raise HTTPException(404,'Resultado oficial não encontrado')
        record=rows[index]
        if not norm(record.get('n')) or not str(record.get('source','')).strip() or not record.get('structureConfirmed'):
            raise HTTPException(422,'Preencha a fonte e confirme a estrutura antes da prévia')
        projected={**g}
        normalized=norm(record['n'])
        projected['published']=[r for r in g.get('published',[]) if norm(r.get('n'))!=normalized]+[record.copy()]
        current_points=projected_points=impacted=0
        participants=0
        for (raw,) in c.execute("SELECT bet FROM users WHERE status='active' AND bet IS NOT NULL"):
            bet=json.loads(raw)
            before=score(canonical_bet_for_scoring(bet,g),g)['pts']
            after=score(canonical_bet_for_scoring(bet,projected),projected)['pts']
            current_points+=max(0,before)
            projected_points+=max(0,after)
            impacted+=(before!=after)
            participants+=1
        return {'revision':revision,'ministry':record['n'],
                'participants':participants,'affected':impacted,
                'currentPoints':current_points,'projectedPoints':projected_points,
                'previewOnly':True}


def _apuration_digest(value):
    return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,
                                    separators=(',',':')).encode('utf-8')).hexdigest()


def individual_apuration(bet,g,identity=None):
    provenance=[]
    projected=canonical_bet_for_scoring(bet,g,provenance)
    trace=[]
    result=score(projected,g,trace)
    published={norm(r.get('n')):r for r in g.get('published',[]) if r.get('source','').strip()}
    rows=[]
    original_rows=bet.get('rows',[])
    # Identity is scoped to the original row and its occurrence, never to the
    # mutable canonical projection. Exact duplicate legacy rows remain distinct.
    occurrences={}
    identifiers=[]
    for original in original_rows:
        digest=_apuration_digest(original)
        occurrence=occurrences.get(digest,0)
        occurrences[digest]=occurrence+1
        identifiers.append('row-'+_apuration_digest([identity,digest,occurrence]))
    for i,row in enumerate(projected.get('rows',[])):
        original=original_rows[provenance[i]]
        official=published.get(norm(row.get('n')))
        entries=[e for e in trace if e['rowIndex']==i]
        rows.append({'id':identifiers[provenance[i]],'rowId':identifiers[provenance[i]],
                     'ministryId':_reference_id(original.get('n')),
                     'canonicalMinistryId':_reference_id(row.get('n')),'original':original,
                     'canonicalName':row.get('n'),'canonicalOrigin':row.get('origin'),
                     'official':official,'criteria':entries,'points':sum(e['points'] for e in entries),
                     'status':'apured' if official or g.get('final') else 'pending'})
    selected=set(provenance)
    for i,original in enumerate(original_rows):
        if i not in selected:
            rows.append({'id':identifiers[i],'rowId':identifiers[i],
                         'ministryId':_reference_id(original.get('n')),
                         'canonicalMinistryId':None,'original':original,
                         'canonicalName':None,'official':None,'criteria':[],'points':0,
                         'status':'not-counted'})
    general=[e for e in trace if e['rowIndex'] is None]
    # A content revision identifies the actual individual apuration, independent
    # of global revisions caused by unrelated editorial or administrative writes.
    for row in rows:
        row['apurationRevisionId']='apur-'+_apuration_digest({
            'rowId':row['rowId'],'canonicalMinistryId':row['canonicalMinistryId'],
            'canonicalOrigin':row.get('canonicalOrigin'),'official':row['official'],
            'criteria':[{k:v for k,v in e.items() if k!='rowIndex'} for e in row['criteria']],
            'status':row['status'],'points':row['points']})
    return {'rawPoints':result['pts'],'points':max(0,result['pts']),
            'floorAdjustment':max(0,-result['pts']),'rows':rows,'generalCriteria':general,
            'predictedTotal':bet.get('total'),'officialTotal':g.get('total') if g.get('final') else None,
            'final':bool(g.get('final'))}


@app.get('/api/my-apuration')
def my_apuration(uid=Depends(session)):
    if not uid: raise HTTPException(403,'Disponível apenas para participantes')
    with connect() as c:
        c.execute('BEGIN')
        revision,g=game(c);g=g or {}
        user=c.execute("SELECT nick,bet,account_uuid FROM users WHERE id=? AND status='active'",(uid,)).fetchone()
        if not user: raise HTTPException(403,'Conta indisponível')
        nick,raw,identity=user
        if not raw:
            return {'hasBet':False,'revision':revision,'points':0,'position':None,'rows':[]}
        bet=json.loads(raw)
        result=individual_apuration(bet,g,identity or str(uid))
        higher=0
        for (other,) in c.execute("SELECT bet FROM users WHERE status='active' AND bet IS NOT NULL"):
            try: higher+=max(0,score(canonical_bet_for_scoring(json.loads(other),g),g)['pts'])>result['points']
            except (ValueError,TypeError,KeyError): continue
        saved=None
        for ts,detail in c.execute("SELECT ts,detail FROM audit WHERE action='bet_update' ORDER BY id DESC"):
            event=json.loads(detail)
            if identity and event.get('account_uuid')==identity and event.get('bet')==bet and event.get('previous')!=bet:
                saved=ts;break
        # Expose only existing, attributable equivalence history. Legacy audit
        # entries containing only a mutable row index cannot establish a past
        # individual calculation and must not be presented as such.
        relevant={norm(r['original'].get('n')) for r in result['rows']}
        relevant.update(norm(r.get('canonicalName')) for r in result['rows'] if r.get('canonicalName'))
        published_names={norm(r.get('n')) for r in g.get('published',[]) if r.get('source','').strip()}
        history=[{'at':e.get('at'),'action':e.get('action'),'name':e.get('name'),
                  'official':e.get('official')}
                 for e in g.get('ministryReviewHistory',[])
                 if e.get('at') and norm(e.get('name')) in relevant
                 and norm(e.get('official')) in published_names]
        fingerprint={'rows':sorted(r['apurationRevisionId'] for r in result['rows']),
                     'generalCriteria':result['generalCriteria'],'predictedTotal':result['predictedTotal'],
                     'officialTotal':result['officialTotal'],'final':result['final'],
                     'rawPoints':result['rawPoints'],'points':result['points']}
        return {**result,'hasBet':True,'revision':revision,'position':higher+1,
                'apurationRevisionId':'apur-'+_apuration_digest(fingerprint),
                'equivalenceHistory':history,
                'savedAt':saved,'apuredCount':sum(r['status']=='apured' for r in result['rows']),
                'pendingCount':sum(r['status']=='pending' for r in result['rows'])}


@app.get('/api/ranking')
def ranking(uid=Depends(session)):
    with connect() as c:
        _,g=game(c);g=g or {};a=[]
        for nick,bet in c.execute("SELECT nick,bet FROM users WHERE status='active' AND bet IS NOT NULL"):
            try: a.append(dict(nick=nick,**score(canonical_bet_for_scoring(json.loads(bet),g),g)))
            except (ValueError,TypeError,KeyError): continue
        # Competitively tied displayed scores remain tied: no unapproved tiebreakers.
        for entry in a:
            entry['pts'] = max(0, entry['pts'])
        # Alphabetical ordering is presentation-only and does not resolve ties.
        a.sort(key=lambda p:(-p['pts'],p['nick'].casefold()))
        # Public ranking contains only nickname and displayed points.
        public_ranking=[{'nick':entry['nick'],'pts':entry['pts']} for entry in a]
        return {'ranking':public_ranking,'participantCount':len(a),'published':g.get('published',[]),'locked':bool(g.get('locked') or g.get('published') or g.get('publishedExtras')),'final':g.get('final',False)}

@app.get('/api/audit',dependencies=[Depends(admin)])
def history():
    with connect() as c: return [dict(ts=t,action=a,detail=json.loads(d)) for t,a,d in c.execute("SELECT ts,action,detail FROM audit WHERE action!='bet_update' ORDER BY id DESC LIMIT 100")]

def _lock_center_rows(c,g):
    """Build a read-only view; original guesses remain untouched."""
    from collections import defaultdict
    entries={}
    def insert(name,origin):
        if not isinstance(name,str) or not norm(name):
            return
        key=norm(name)
        if key not in entries:
            entries[key]={'name':name.strip(),'origins':set(),'aliases':set(),
                          'participantCount':0}
        entries[key]['origins'].add(origin)
    for name in g.get('reference',[]): insert(name,'reference')
    for row in _catalog_rows(g): insert(row.get('n'),'reference-catalog')
    for item in g.get('official',[]): insert(item.get('n'),'official')
    for item in g.get('published',[]): insert(item.get('n'),'published')
    for n in g.get('lockedPastas',[])+g.get('temporaryLockedPastas',[]):
        insert(n,'locked')
    for p in g.get('ministryProposals',[]): insert(p.get('name'),'proposal')
    for draft,bet in c.execute("SELECT draft,bet FROM users WHERE status='active'"):
        keys=set()
        for raw in (draft,bet):
            if not raw: continue
            for row in json.loads(raw).get('rows',[]):
                name=row.get('n')
                insert(name,'participant')
                if norm(name): keys.add(norm(name))
        for key in keys: entries[key]['participantCount']+=1
    for o in g.get('official',[])+g.get('published',[])+_catalog_rows(g):
        key=norm(o.get('n'))
        for alias in sorted(_approved_ministry_aliases(o)):
            alias_key=norm(alias)
            if not alias_key: continue
            insert(alias,'alias')
            if key in entries: entries[key]['aliases'].add(alias_key)
            entries[alias_key]['aliases'].add(key)
    frozen=_ministry_locked_names(g)
    definitive={norm(x) for x in g.get('lockedPastas',[]) if norm(x)}
    for o in g.get('published',[]):
        definitive.add(norm(o.get('n')))
        definitive.update(_approved_ministry_aliases(o))
    # A legacy lock has no reversible provenance. Do not silently release it.
    clusters=[{norm(o.get('n'))}|{norm(x) for x in o.get('ministryAliases',[])}
              for o in g.get('official',[])+g.get('published',[])+_catalog_rows(g)]
    while True:
        before=len(definitive)
        for cluster in clusters:
            if cluster & definitive: definitive.update(cluster)
        if len(definitive)==before: break
    output=[]
    for key,entry in sorted(entries.items()):
        output.append({'name':entry['name'],'key':key,'origins':sorted(entry['origins']),
                       'aliases':sorted(entry['aliases']),
                       'participantCount':entry['participantCount'],
                       'blocked':key in frozen,'definitive':key in definitive,
                       'temporary':key in {norm(x) for x in g.get('temporaryLockedPastas',[])},
                       'requiresReview':any(norm(p.get('name'))==key and p.get('status')=='pending'
                                            for p in g.get('ministryProposals',[]))})
    return output


@app.get('/api/lock-center',dependencies=[Depends(admin)])
def get_lock_center():
    with connect() as c:
        revision,g=game(c)
        if not g:
            raise HTTPException(409,'Competição ainda não configurada')
        rows=_lock_center_rows(c,g)
        logs=[]
        for ts,action,detail in c.execute(
            "SELECT ts,action,detail FROM audit WHERE action LIKE 'lock_center_%' ORDER BY id DESC LIMIT 30"):
            value=json.loads(detail or '{}')
            logs.append({'at':ts,'action':action,'actor':value.get('actor','admin'),
                         'ministry':value.get('ministry','')})
        full_lock=bool(g.get('locked') or g.get('final') or g.get('temporaryFullLock'))
        individually_blocked=sum(row['blocked'] for row in rows)
        definitive_count=sum(row['definitive'] for row in rows)
        temporary_count=sum(row['temporary'] and not row['definitive'] for row in rows)
        return {'revision':revision,'ministries':rows,'operations':logs,
                'fullLock':full_lock,
                'temporaryFullLock':bool(g.get('temporaryFullLock')),
                'permanentFullLock':bool(g.get('locked') or g.get('final')),
                'structureLock':bool(g.get('temporaryStructureLock')),
                # Effective access includes full-lock mode, not just per-folder locks.
                'blocked':len(rows) if full_lock else individually_blocked,
                'open':0 if full_lock else len(rows)-individually_blocked,
                'individualBlocked':individually_blocked,
                'definitiveBlocked':definitive_count,
                'temporaryBlocked':temporary_count}


@app.post('/api/lock-center',dependencies=[Depends(admin)])
def update_lock_center(body:dict):
    """Reversible administrative controls never undo published/legacy locks."""
    action=body.get('action')
    permitted={'lock','unlock','lock_all','unlock_all','lock_structure','unlock_structure'}
    if action not in permitted:
        raise HTTPException(422,'Operação de bloqueio inválida')
    if body.get('confirm') is not True:
        raise HTTPException(422,'Confirmação explícita da operação obrigatória')
    with connect() as c:
        c.execute('BEGIN IMMEDIATE')
        revision,g=game(c)
        if not g or g.get('final'):
            raise HTTPException(409,'Competição finalizada; bloqueios definitivos não podem ser revertidos')
        if type(body.get('revision')) is not int or body.get('revision')!=revision:
            raise HTTPException(409,'Estado alterado. Recarregue a central antes de confirmar')
        name=body.get('name','')
        temporary={norm(x) for x in g.get('temporaryLockedPastas',[]) if norm(x)}
        if action in ('lock','unlock'):
            if not isinstance(name,str) or not norm(name):
                raise HTTPException(422,'Selecione uma pasta válida')
            target=norm(name)
            available={item['key']:item for item in _lock_center_rows(c,g)}
            if target not in available:
                raise HTTPException(404,'Pasta não cadastrada na central')
            if action=='lock':
                temporary.add(target)
            else:
                if available[target]['definitive']:
                    raise HTTPException(409,'Bloqueio definitivo ou legado: não é permitido desbloquear')
                if target not in temporary:
                    raise HTTPException(409,'Pasta sem bloqueio administrativo reversível')
                temporary.remove(target)
            g['temporaryLockedPastas']=sorted(temporary)
        elif action=='lock_all':
            g['temporaryFullLock']=True
        elif action=='unlock_all':
            if g.get('locked'):
                raise HTTPException(409,'Bloqueio permanente da rodada não pode ser removido')
            g['temporaryFullLock']=False
        elif action=='lock_structure':
            g['temporaryStructureLock']=True
        elif action=='unlock_structure':
            g['temporaryStructureLock']=False
        audit(c,'lock_center_'+action,{'actor':'admin','uid':0,
                                       'ministry':norm(name) if action in ('lock','unlock') else '',
                                       'at':int(time.time())})
        c.execute('UPDATE game SET revision=?,state=? WHERE id=1',
                  (revision+1,json.dumps(g,ensure_ascii=False)))
    return {'revision':revision+1,'ok':True,'action':action}


@app.post('/api/lock-pasta',dependencies=[Depends(admin)])
def lock_pasta(body:dict):
    with connect() as c:
        c.execute('BEGIN IMMEDIATE'); rev,g=game(c)
        if not g or g.get('final') or body.get('revision')!=rev: raise HTTPException(409,'Recarregue a página')
        names=body.get('names',[])
        if not isinstance(names,list) or any(not isinstance(n,str) for n in names): raise HTTPException(422,'Pastas inválidas')
        g['lockedPastas']=sorted(set(g.get('lockedPastas',[]))|{norm(n) for n in names if norm(n)})
        g['extrasLocked']=True
        audit(c,'lock_pasta',{'names':names});c.execute('UPDATE game SET revision=?,state=? WHERE id=1',(rev+1,json.dumps(g,ensure_ascii=False)))
    return {'revision':rev+1,'state':g}

def backup_game():
    folder=DB.parent/'backups'; folder.mkdir(mode=0o700,exist_ok=True)
    dest=folder/f'pre-controle-{int(time.time())}-{secrets.token_hex(4)}.sqlite3'
    with sqlite3.connect(DB) as src, sqlite3.connect(dest) as dst:
        src.backup(dst)
        if dst.execute('PRAGMA integrity_check').fetchone()[0]!='ok': raise HTTPException(500,'Backup inválido')
    dest.chmod(0o600)
    return dest.name

@app.post('/api/competition-control',dependencies=[Depends(admin)])
def competition_control(body:dict):
    action=body.get('action')
    if body.get('confirm')!='REINICIAR' and action in ('reset','annul'): raise HTTPException(422,'Confirmação necessária')
    with connect() as c:
        c.execute('BEGIN IMMEDIATE'); rev,g=game(c)
        if not g or body.get('revision')!=rev: raise HTTPException(409,'Recarregue a página')
        if action=='backup': return {'backup':backup_game()}
        published=g.get('published',[])
        if action in ('unlock','unlock_all','unlock_extras'):
            if g.get('locked') or g.get('final'): raise HTTPException(409,'Rodada encerrada; use reinicialização se for teste')
            if action=='unlock_extras':
                if published or g.get('publishedExtras'): raise HTTPException(409,'Há resultados publicados; extras permanecem bloqueados')
                g['extrasLocked']=False
            else:
                frozen=set(g.get('lockedPastas',[])); protected={norm(r.get('n')) for r in published}
                if any(r.get('a') in ('Fundir','Dividir','Renomear') for r in published): protected=frozen.copy()
                names={norm(body.get('name'))} if action=='unlock' else frozen-protected
                if names & protected: raise HTTPException(409,'Resultado publicado ou mudança estrutural relacionada')
                g['lockedPastas']=sorted(frozen-names)
        elif action=='annul':
            if g.get('final'): raise HTTPException(409,'Apuração finalizada; use reinicialização apenas para testes')
            name=norm(body.get('name'))
            if not any(norm(r.get('n'))==name for r in published): raise HTTPException(404,'Resultado não encontrado')
            backup_game()
            g['published']=[r for r in published if norm(r.get('n'))!=name]
            for r in g.get('official',[]):
                if norm(r.get('publishedKey'))==name or norm(r.get('n'))==name: r.pop('publishedKey',None)
            # Anulação não reabre palpites automaticamente.
        elif action=='reset':
            backup_game()
            for k,v in dict(official=[],published=[],publishedExtras={},lockedPastas=[],extrasLocked=False,locked=False,final=False,extras={},players=[]).items(): g[k]=v
            g['total']=40
            if body.get('clearBets') is True: c.execute('UPDATE users SET draft=NULL,bet=NULL,revision=revision+1')
            else: c.execute('UPDATE users SET revision=revision+1')
        else: raise HTTPException(422,'Ação inválida')
        if action!='reset': c.execute('UPDATE users SET revision=revision+1')
        audit(c,'competition_'+action,{'name':body.get('name'),'clearBets':body.get('clearBets') is True})
        c.execute('UPDATE game SET revision=?,state=? WHERE id=1',(rev+1,json.dumps(g,ensure_ascii=False)))
    return {'revision':rev+1,'state':g}

@app.post('/api/reset-test',dependencies=[Depends(admin)])
def reset_test(body:dict):
    if body.get('confirm')!='LIMPAR TESTES': raise HTTPException(422,'Confirmação necessária')
    with connect() as c:
        c.execute('BEGIN IMMEDIATE'); rev,g=game(c)
        if c.execute("SELECT 1 FROM users WHERE status!='deleted'").fetchone(): raise HTTPException(409,'Exclua as contas de teste primeiro. Não use com participantes reais.')
        if not g: return {'ok':True}
        for k,v in dict(official=[],published=[],publishedExtras={},lockedPastas=[],extrasLocked=False,locked=False,final=False,extras={},players=[]).items(): g[k]=v
        g['total']=40
        c.execute('UPDATE users SET draft=NULL,bet=NULL,revision=revision+1')
        c.execute('UPDATE game SET revision=?,state=? WHERE id=1',(rev+1,json.dumps(g,ensure_ascii=False)))
        audit(c,'reset_test',{})
    return {'ok':True}


@app.get('/api/name-review',dependencies=[Depends(admin)])
def name_review():
    from difflib import SequenceMatcher
    with connect() as c:
        _,g=game(c);g=g or {}; out=[]
        for o in g.get('published',[]):
            target=norm(o.get('person')); pasta=norm(o.get('n'))
            accepted_pastas={pasta}|{norm(x) for x in o.get('ministryAliases',[])}
            if not target: continue
            counts={}
            for (raw,) in c.execute("SELECT bet FROM users WHERE status='active' AND bet IS NOT NULL"):
                for r in json.loads(raw).get('rows',[]):
                    name=r.get('person',''); n=norm(name)
                    if norm(r.get('n')) not in accepted_pastas or not n or n==target: continue
                    counts[name]=counts.get(name,0)+1
            for name,count in counts.items():
                ratio=SequenceMatcher(None,norm(name),target).ratio()
                out.append(dict(pasta=o['n'],official=o['person'],name=name,count=count,similarity=round(ratio*100),approved=norm(name) in o.get('nameAliases',[])))
        return sorted(out,key=lambda x:-x['similarity'])

@app.post('/api/name-review',dependencies=[Depends(admin)])
def review_name(body:dict):
    with connect() as c:
        c.execute('BEGIN IMMEDIATE');rev,g=game(c)
        if not g or g.get('final'): raise HTTPException(409,'Apuração finalizada ou indisponível')
        o=next((r for r in g.get('published',[]) if norm(r.get('n'))==norm(body.get('pasta'))),None)
        name=norm(body.get('name'))
        if not o or not name or norm(o.get('person'))!=norm(body.get('official')): raise HTTPException(409,'Resultado mudou. Recarregue')
        valid_ministries={norm(o.get('n'))}|{norm(x) for x in o.get('ministryAliases',[])}
        if not any(norm(r.get('n')) in valid_ministries and norm(r.get('person'))==name for (raw,) in c.execute("SELECT bet FROM users WHERE status='active' AND bet IS NOT NULL") for r in json.loads(raw).get('rows',[])): raise HTTPException(422,'Nome não encontrado nas apostas')
        aliases=set(o.get('nameAliases',[]))
        if body.get('approve') is True: aliases.add(name)
        else: aliases.discard(name)
        o['nameAliases']=sorted(aliases)
        audit(c,'name_review',{'pasta':o['n'],'name':name,'approve':body.get('approve') is True})
        c.execute('UPDATE game SET revision=?,state=? WHERE id=1',(rev+1,json.dumps(g,ensure_ascii=False)))
    return {'ok':True}


@app.get('/api/custom-ministries',dependencies=[Depends(admin)])
def custom_ministries():
    with connect() as c:
        _,g=game(c); g=g or {}
        known={norm(n) for n in g.get('reference',[])}
        official={norm(r.get('n')) for r in g.get('official',[])+g.get('published',[])}
        locked=set(g.get('lockedPastas',[]))
        names={}
        for (raw,) in c.execute("SELECT bet FROM users WHERE status='active' AND bet IS NOT NULL"):
            for r in json.loads(raw).get('rows',[]):
                n=r.get('n','').strip(); k=norm(n)
                if k and k not in known:
                    names.setdefault(k,n)
        return [dict(name=names[k],inOfficial=k in official,locked=k in locked) for k in sorted(names)]

@app.get('/api/radar')
def get_radar():
    """Editorial-only Radar. A dated history starts at the first V3.1 write."""
    with connect() as c:
        revision,g=game(c)
        state=g or {}
        entries=state.get('radar',[])
        history=state.get('radarHistory',[])
        return {'revision':revision,'entries':entries,'history':history}


def _radar_url(value):
    """Only ordinary HTTPS article URLs; no embedded markup or script URLs."""
    from urllib.parse import urlsplit
    if not isinstance(value,str) or len(value)>1000:
        raise HTTPException(422,'Link jornalístico inválido')
    if not value.strip():
        return ''
    url=value.strip()
    try:
        parsed=urlsplit(url)
        if parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password:
            raise ValueError()
    except ValueError:
        raise HTTPException(422,'A fonte deve usar endereço HTTPS válido')
    return url


@app.post('/api/radar',dependencies=[Depends(admin)])
def edit_radar(body:dict):
    """Versioned editorial edits, preserving legacy quotes and append-only history."""
    with connect() as c:
        c.execute('BEGIN IMMEDIATE')
        revision,g=game(c)
        if g is None or body.get('revision')!=revision:
            raise HTTPException(409,'Recarregue o Radar antes de alterar')
        entries=list(g.get('radar',[]))
        history=list(g.get('radarHistory',[]))
        action=body.get('action')
        now=int(time.time())
        if action in ('add','update'):
            name=body.get('ministry'); person=body.get('person'); source=body.get('source')
            confidence=body.get('confidence')
            headline=body.get('headline','')
            published_at=body.get('publishedAt','')
            article_url=body.get('url','')
            category=body.get('category','speculation')
            if (not all(isinstance(v,str) and 1<=len(v.strip())<=300 for v in (name,person,source))
                    or type(confidence) is not int or not 0<=confidence<=100
                    or not isinstance(headline,str) or len(headline)>300
                    or not isinstance(published_at,str) or len(published_at)>10
                    or category not in ('speculation','official')):
                raise HTTPException(422,'Informe pasta, nome, fonte, categoria e índice entre 0 e 100')
            article_url=_radar_url(article_url)
            if published_at:
                from datetime import date
                try:
                    if date.fromisoformat(published_at).isoformat()!=published_at: raise ValueError()
                except ValueError: raise HTTPException(422,'Data de publicação inválida')
            if action=='add':
                if len(entries)>=100: raise HTTPException(422,'Limite editorial de 100 registros')
                item_id=secrets.token_hex(12)
                previous=None
            else:
                index=body.get('index')
                if type(index) is not int or not 0<=index<len(entries):
                    raise HTTPException(422,'Registro inválido')
                previous=entries[index]
                item_id=previous.get('id') or secrets.token_hex(12)
            record=dict(id=item_id,ministry=name.strip(),person=person.strip(),
                        source=source.strip(),headline=headline.strip(),
                        publishedAt=published_at,url=article_url,category=category,confidence=confidence,
                        updatedAt=now)
            if previous is None: entries.append(record)
            else: entries[index]={**previous,**record}
            # Do not manufacture history for pre-V3.1 entries.
            history.append(dict(id=item_id,ts=now,action=action,
                                ministry=record['ministry'],person=record['person'],
                                confidence=confidence,category=category,
                                source=record['source'],headline=record['headline'],
                                publishedAt=record['publishedAt'],url=record['url']))
        elif action=='remove':
            index=body.get('index')
            if type(index) is not int or not 0<=index<len(entries):
                raise HTTPException(422,'Registro inválido')
            removed=entries.pop(index)
            history.append(dict(id=removed.get('id') or secrets.token_hex(12),
                                ts=now,action='remove',
                                ministry=removed.get('ministry',''),
                                person=removed.get('person',''),
                                confidence=removed.get('confidence'),
                                category=removed.get('category','speculation')))
        else:
            raise HTTPException(422,'Ação inválida')
        g['radar']=entries
        g['radarHistory']=history
        audit(c,'radar_'+action,{'count':len(entries)})
        c.execute('UPDATE game SET revision=?,state=? WHERE id=1',
                  (revision+1,json.dumps(g,ensure_ascii=False)))
    return {'revision':revision+1,'entries':entries,'history':history}

# GER-052-A — modular official layout kept independent from RC-04 homepage.
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
_V3_UI_ROOT = Path(__file__).parent / "v3frontend"
app.mount("/v3-assets", StaticFiles(directory=str(_V3_UI_ROOT / "static")), name="v3-assets")
_v3_ui = Jinja2Templates(directory=str(_V3_UI_ROOT / "templates"))

@app.get("/v3")
def v3_frontend(request: Request):
    return _v3_ui.TemplateResponse(request, "base.html", {"asset_prefix": "/v3-assets"})
