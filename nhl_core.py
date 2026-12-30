"""NHL-only v5. Shared offline and online functions. No I/O, clock, fitting or global state.
All keys for players use string NHL ids or a canonical skater name. Day = official ET gameDate.
Only sealed FINAL/OFF games are accepted for update. Features take pregame identities only.
"""
import math,re,unicodedata
from datetime import date,datetime
from collections import defaultdict,Counter,deque
import numpy as np
from scipy.special import expit
from scipy.stats import skellam

SIDES=('home','away')
SITS=('EV','PP','PK','EN','OTHER')
TYPES=('wrist','slap','snap','backhand','deflected','tip-in','wrap-around','between-legs')
EVENTS=('shot-on-goal','missed-shot','blocked-shot','faceoff','giveaway','takeaway','hit','stoppage')
SHOTS={'goal','shot-on-goal','missed-shot'}
METRICS=('missing_total_toi','missing_pp_toi','missing_fwd_value','missing_def_value','missing_top_skater_flag')
WINDOWS=(0,10,20)
RATES=('xgf60','xga60','gf60','ga60','sf60','sa60')
def seconds(s):
 a,b=s.split(':')
 return int(a)*60+int(b)

def canonical(s,pos):
 n=re.sub('[^A-Z]','',unicodedata.normalize('NFKD',s.upper()))
 if n=='PETTERSSONELIAS' and pos=='D':return n+'_D'
 return n

def identities(pb,starters,referees):
 """Pregame adapter. Confirmed starter ids must come from the caller, never inferred from usage."""
 if pb['gameState'] not in ('FUT','PRE'):raise ValueError('pregame only')
 return roster_input(pb,starters,referees)

def roster_input(pb,starters,referees):
 """Use only lineup identities. Historical caller has no public roster release timestamp."""
 out={'day':pb['gameDate'],'season':pb['season'],'id':pb['id'],'refs':referees}
 for side in SIDES:
    t=pb[side+'Team']; spots=[p for p in pb['rosterSpots'] if p['teamId']==t['id']]
    goalies=[p['playerId'] for p in spots if p['positionCode']=='G']
    if goalies and starters[side] not in goalies:raise ValueError('starter mismatch')
    active=[str(p['playerId']) for p in spots if p['positionCode']!='G']
    out[side]={'team':t['abbrev'],'starter':str(starters[side]),'active':active}
 return out

def situation(code,home):
 # Away goalie, away skaters, home skaters, home goalie.
 if code[0 if home else 3]=='0':return 'EN'
 if code=='1551':return 'EV'
 if code=='1451':return 'PP' if home else 'PK'
 if code=='1541':return 'PK' if home else 'PP'
 return 'OTHER'

def shot_vector(distance,angle,typ,sit,reb,rush,prev,gap,same,move,slot,missing):
 d=min(180,distance)/30
 a=angle/90
 en=float(sit=='EN')
 pp=float(sit=='PP')
 return [d,a,math.log1p(distance),max(d-1,0),max(d-2,0),max(a-1,0),d*a,
     float(reb),float(rush),math.log1p(min(60,gap)),float(same),move,slot,missing,
     d*en,a*en,d*pp,a*pp,a*reb,d*reb,reb*move,rush*d,
     *[float(typ==k) for k in TYPES],*[float(sit==k) for k in SITS],
     *[float(prev==k) for k in EVENTS]]

def events(pb):
 """One row per unblocked attempt. No shot result, subsequent event or rebound outcome in X."""
 if pb['gameState'] not in ('FINAL','OFF') or pb['gameType']!=2:raise ValueError('not final regular')
 ids=[pb[k+'Team']['id'] for k in SIDES]
 periods=defaultdict(list)
 for p in pb['plays']:
    desc=p['periodDescriptor']
    if desc['periodType']!='SO':periods[desc['number']].append(p)
 assert {1,2,3}<=set(periods)
 toi=Counter();shots=[]
 for per,plays in sorted(periods.items()):
    code='1551';elapsed=0;prev='';prev_tid=None;last=None;last_out={}
    for play in plays:
        t=seconds(play['timeInPeriod'])
        gap=max(0,t-elapsed)
        toi[code]+=gap
        elapsed=max(elapsed,t)
        new=play.get('situationCode') or ''
        if len(new)==4 and new.isdigit() and new[1] in '3456' and new[2] in '3456':code=new
        typ=play['typeDescKey'];data=play.get('details') or {};tid=data.get('eventOwnerTeamId')
        if typ in ('stoppage','faceoff','period-end','penalty','period-start'):
            last=None;last_out.clear()
        if tid in ids:
            side=ids.index(tid);home=side==0
            x=data.get('xCoord');y=data.get('yCoord');defend=play.get('homeTeamDefendingSide')
            missing=int(x is None or y is None)
            if missing:x,y=60,17
            elif defend in ('left','right'):x=x if home==(defend=='left') else -x
            elif data.get('zoneCode') in ('O','D'):x=abs(x)*(1 if data['zoneCode']=='O' else -1)
            else:x=abs(x)
            if typ in SHOTS:
                dist=math.hypot(89-x,y);angle=math.degrees(math.atan2(abs(y),89-x))
                reb=int(bool(last and last[0]==tid and 0<=t-last[1]<=3))
                move=min(3,abs(y-last[2])/20) if reb else 0
                rush=int(x>25 and 0<=t-last_out.get(tid,-100)<=5)
                sit=situation(code,home)
                v=shot_vector(dist,angle,data.get('shotType',''),sit,reb,rush,prev,gap,prev_tid==tid,move,
                              int(x>=60 and x<=89 and abs(y)<=13),missing)
                # Metadata below is only used after forecasting the shot.
                shots.append((v,side,sit,int(typ=='goal'),int(typ!='missed-shot'),str(data.get('goalieInNetId') or ''),per))
                last=(tid,t,y)
            if typ not in ('blocked-shot','stoppage') and not missing and x<25:last_out[tid]=t
        prev=typ;prev_tid=tid
    if per<=3:toi[code]+=max(1200-elapsed,0)
 if not shots or not 3600<=sum(toi.values())<=3900:raise ValueError(('duration',pb['id'],sum(toi.values())))
 return dict(id=pb['id'],day=pb['gameDate'],toi=dict(toi),shots=shots)

def shot_probabilities(e,model):
 if not model:
    # Startup month before there is any fitted model. Not used for OOS quality.
    return np.array([dict(EV=.07,PP=.11,PK=.07,EN=.45,OTHER=.08)[x[2]] for x in e['shots']])
 if model['train_max']>=e['day']:raise ValueError('future xG model')
 return expit(np.asarray([x[0] for x in e['shots']])@np.asarray(model['coef'])+model['b'])

def game_stats(e,model):
 pp=shot_probabilities(e,model)
 s=defaultdict(lambda:[0.,0,0]);gk=Counter();period=Counter();reg=Counter();en=Counter()
 for (_,i,sit,goal,sog,pid,p),pr in zip(e['shots'],pp):
    for k in ('all',sit):
        v=s[i,k];v[0]+=float(pr);v[1]+=goal;v[2]+=sog
    if pid and sit!='EN':gk[pid]+=float(pr)
    if p==1:period[i]+=goal
    if p<=3:reg[i]+=goal;en[i]+=int(sit=='EN')*goal
 out=[];toi=Counter(e['toi'])
 for i in (0,1):
    j=1-i;v=[]
    for name,duration in [('all',sum(toi.values())),('EV',toi['1551'])]:
        v.append(duration)
        for k in range(3):v.extend([s[i,name][k],s[j,name][k]])
    v.extend([toi['1451' if i==0 else '1541'],s[i,'PP'][0],toi['1541' if i==0 else '1451'],s[j,'PP'][0],period[i],period[j]])
    out.append(v)
 return dict(teams=out,goalies=dict(gk),reg=[reg[0],reg[1]],en=[en[0],en[1]])
def ratio(n, d):
    return n / d if d else np.nan


def team_features(hist):
    data = np.array(hist, dtype=float).reshape(-1, 20)
    out = {"gp": len(hist)}
    for n in WINDOWS:
        key = f"ewma{n}_" if n else "season_"
        rows = data[-n:]
        weights = (
            ((n - 1) / (n + 1)) ** np.arange(len(rows) - 1, -1, -1)
            if n
            else np.ones(len(rows))
        )
        sums = weights @ rows
        for prefix, start in [("all_", 0), ("5v5_", 7)]:
            sec, *vals = sums[start : start + 7]
            for k, v in zip(RATES, vals):
                out[key + prefix + k] = ratio(3600 * v, sec)
            out[key + prefix + "xgf_pct"] = ratio(vals[0], vals[0] + vals[1])
        out[key + "pp_xgf60"] = ratio(3600 * sums[15], sums[14])
        out[key + "pk_xga60"] = ratio(3600 * sums[17], sums[16])
        for k, v in zip(("p1_gf", "p1_ga"), sums[18:]):
            out[key + k] = ratio(v, weights.sum())
    return out


def goalie_features(pid, log, starts, prior, league):
    # sufficient stats: shots, GA, seconds, estimated GSAx, appearances
    hist = np.array(log.get(pid, []), dtype=float).reshape(-1, 5)
    prev = prior.get(pid, np.zeros(5))
    base = (prev + 10 * league) / (prev[-1] + 10)
    share = ratio(starts.count(pid), len(starts))
    out = dict(
        gp=len(hist),
        start_share=share,
        is_backup_goalie=float(share < 0.5) if starts else np.nan,
    )
    for key, stats in [
        ("prior", base),
        ("season", hist.sum(axis=0)),
        ("last15", hist[-15:].sum(axis=0)),
        ("eb", hist.sum(axis=0) + 10 * base),
    ]:
        sa, ga, secs, gsax, gp = stats
        out[key + "_sv"] = 1 - ratio(ga, sa)
        out[key + "_gaa"] = ratio(ga * 3600, secs)
        out[key + "_gsax_gp"] = ratio(gsax, gp)
    return out


def project(starts, log, prior, league):
    # No starting lineup timestamps. Use only observed starts in the previous 10 team games.
    dist = Counter(starts[-10:] or [None])
    preds = [goalie_features(pid, log, starts, prior, league) for pid in dist]
    result = {}
    for name in preds[0]:
        pairs = [
            (v[name], w) for v, w in zip(preds, dist.values()) if np.isfinite(v[name])
        ]
        result["projected_" + name] = (
            sum(v * w for v, w in pairs) / sum(w for _, w in pairs) if pairs else np.nan
        )
    return result


class Team:
    def __init__(self):
        self.ten = deque(maxlen=10)
        self.totals = defaultdict(lambda: np.zeros(4))
        self.ppg = self.ppo = 0

    def add(self, lineup, pg, po):
        self.ten.append(lineup)
        self.ppg += pg
        self.ppo += po
        for name, (pos, toi, pp, g, a, sog) in lineup.items():
            self.totals[name] += (1, g, a, sog)

    def before(self, active):
        # The only current-game input is membership, including dressed 0:00 players.
        rec = defaultdict(list)
        for game in self.ten:
            for name, vals in game.items():
                rec[name].append(vals)
        mean = {
            k: (sum(v[1] for v in a) / len(a), sum(v[2] for v in a) / len(a))
            for k, a in rec.items()
        }
        d = {k for k, x in rec.items() if x[-1][0] == "D"}
        f = set(rec) - d

        def rank(pool):
            return sorted(pool, key=lambda k: (-mean[k][0], k))

        bypoints = sorted(f, key=lambda k: (-sum(self.totals[k][1:3]), -mean[k][0], k))
        starters = {k for k, l in rec.items() if len(l) >= 3} | set(
            rank(f)[:12] + rank(d)[:6]
        )
        top = set(rank(f)[:2] + bypoints[:2] + rank(d)[:1])
        out = starters - active
        val = np.zeros(5)
        for k in sorted(out):
            val[:2] += np.array(mean[k]) / 60
            n, g, a, s = self.totals[k]
            # Half actual goals, half SOG at a fixed .10 conversion. Discount assists.
            val[3 if k in d else 2] += (0.5 * g + 0.5 * a + 0.05 * s) / n
        val[4] = bool(out & top)
        return val, (self.ppg + 4) / (self.ppo + 20)


def refkey(x):
    return re.sub("[^a-z]", "", unicodedata.normalize("NFKD", x.lower())).replace(
        "thomasjohnluxmore", "tjluxmore"
    )



def initial():
 return dict(season=None,through='',prior={},league=[30.,3.,3600.,0.,1.],refs={},teams={},goalies={})

def begin_season(state,year):
 if year==state['season']:return
 if state['season'] is not None:
    if year!=state['season']+10001:raise ValueError('non-consecutive season')
    priors={pid:np.sum(g['apps'],axis=0).tolist() for pid,g in state['goalies'].items() if g['apps']}
    league=np.sum(list(priors.values()),axis=0)
    state.update(prior=priors,league=(league/league[-1]).tolist())
 state.update(season=year,teams={},goalies={})

def empty_team():
 return dict(dates=[],history=[],starts=[],last10=[],totals={},ppg=0,ppo=0)

def roster(t):
 a=Team()
 a.ten.extend(t['last10'])
 a.totals.update({k:np.asarray(v,dtype=float) for k,v in t['totals'].items()})
 a.ppg=t['ppg'];a.ppo=t['ppo']
 return a

def reference(refs,names):
 league=np.asarray(refs.get('_',[1,6.,6.,1.8,0.]),dtype=float)
 prior=league[1:]/league[0]
 def shrink(name):
    z=np.asarray(refs.get(refkey(name),[0]*5))
    return (z[1:]+30*prior)/(z[0]+30)
 return np.mean([shrink(n) for n in names],axis=0)

def features(state,pre):
 """Read-only feature generation. The caller passes the same minimal schema in training/live."""
 day=pre['day'];today=date.fromisoformat(day).toordinal()
 if state['through']>=day or state['season']!=pre['season']:raise ValueError('invalid pregame boundary')
 log={k:v['apps'] for k,v in state['goalies'].items()}
 prior={k:np.asarray(v) for k,v in state['prior'].items()}
 league=np.asarray(state['league'])
 x={};gcols=[];missing=[];pp=0.
 for side in SIDES:
    inp=pre[side];tm=state['teams'].get(inp['team'],empty_team())
    pid=inp['starter']
    if not pid:raise ValueError('unconfirmed starter')
    starts=tm['starts'];ds=tm['dates']
    rest=today-ds[-1]-1 if ds else np.nan
    z=team_features(tm['history'])
    z.update(rest_days=rest,is_b2b=int(rest==0),is_b2b_away=int(rest==0 and side=='away'),is_3in4=int(len(ds)>=2 and today-ds[-2]<=3))
    z.update(project(starts,log,prior,league))
    x.update({side+'_'+k:v for k,v in z.items()})
    goalie=state['goalies'].get(pid,{})
    gs=goalie_features(pid,log,starts,prior,league)
    gs.update(starts=goalie.get('starts',0),goalie_rest_days=today-goalie['last']-1 if goalie else np.nan)
    gcols.extend((side+'_starter_'+k,v) for k,v in gs.items() if not k.startswith('prior_'))
    if inp.get('active') is not None and 16<=len(set(inp['active']))<=18:
        value,rate=roster(tm).before(set(inp['active']))
        missing.append(value);pp+=rate
 x['rest_diff']=x['home_rest_days']-x['away_rest_days']
 x.update(gcols)
 for k,col in [('starter_sv_diff','eb_sv'),('starter_gsax_diff','eb_gsax_gp'),('backup_mismatch','is_backup_goalie')]:
    x[k]=x['home_starter_'+col]-x['away_starter_'+col]
 x['backup_mismatch']=abs(x['backup_mismatch'])
 if len(x)!=180:raise ValueError('V2 schema')
 if len(missing)==2 and pre.get('refs'):
    for side,v in zip(SIDES,missing):x.update({side+'_'+k:val for k,val in zip(METRICS,v)})
    x.update({k+'_diff':v for k,v in zip(METRICS,missing[0]-missing[1])})
    rr=reference(state['refs'],pre['refs'])
    x.update(zip(['ref_penalties_pg','ref_total_goals_pg','ref_p1_goals_pg','ref_home_pen_diff'],rr))
    x['ref_pp_interaction']=rr[0]*pp
 return x

def completed(pre,box,skaters,power,e,xg):
 """Create a postgame record. box is NHL boxscore with playerByGameStats or local NHL subset."""
 if box['gameState'] not in ('OFF','FINAL') or box['id']!=e['id'] or pre['id']!=e['id'] or e['day']!=pre['day']:raise ValueError('mismatched game')
 stats=game_stats(e,xg)
 result=dict(day=pre['day'],season=pre['season'],id=pre['id'],refs=pre['refs'])
 reg=stats['reg'];en=stats['en']
 goals=[box[k+'Team']['score'] for k in SIDES]
 labels=dict(home_score=goals[0],away_score=goals[1],home_reg=reg[0],away_reg=reg[1])
 for i,side in enumerate(SIDES):
    ps=box.get(side+'Goalies') or box['playerByGameStats'][side+'Team']['goalies']
    apps={}
    for p in ps:
        pid=str(p['playerId']);sec=seconds(p['toi'])
        if not sec:continue
        ga=int(p['goalsAgainst'])
        apps[pid]=[int(p['shotsAgainst']),ga,sec,stats['goalies'].get(pid,0.)-ga,1]
    starter=pre[side]['starter']
    assert [str(p['playerId']) for p in ps if p.get('starter')]==[starter]
    pg,po=power[side]
    result[side]=dict(team=pre[side]['team'],starter=starter,apps=apps,vec=stats['teams'][i],skaters=skaters[side],ppg=pg,ppo=po)
    labels[side+'_p1_goals']=stats['teams'][i][-2]
    against=sum(int(p['goalsAgainst']) for p in (box.get(SIDES[1-i]+'Goalies') or box['playerByGameStats'][SIDES[1-i]+'Team']['goalies']))
    labels[side+'_non_en']=against if reg[0]!=reg[1] else reg[i]
    if not 0<=labels[side+'_non_en']<=reg[i]:raise ValueError('invalid regulation score')
 if sum(goals)!=sum(reg)+int(reg[0]==reg[1]):raise ValueError(('score',e['id']))
 result['labels']=labels
 return result

def advance(state,day_games):
 """Commit a complete, already ended ET slate at once. Input order is immaterial."""
 if not day_games:raise ValueError('empty date')
 day=day_games[0]['day'];n=date.fromisoformat(day).toordinal()
 if day<=state['through'] or any(g['day']!=day or g['season']!=state['season'] for g in day_games):raise ValueError('date order')
 if len({g['id'] for g in day_games})!=len(day_games):raise ValueError('duplicate')
 for g in sorted(day_games,key=lambda r:r['id']):
    for side in SIDES:
        z=g[side];tm=state['teams'].setdefault(z['team'],empty_team())
        tm['dates'].append(n);tm['history'].append(z['vec']);tm['starts'].append(z['starter'])
        a=roster(tm);a.add(z['skaters'],z['ppg'],z['ppo'])
        tm.update(last10=list(a.ten),totals={k:v.tolist() for k,v in a.totals.items()},ppg=a.ppg,ppo=a.ppo)
        for pid,app in z['apps'].items():
            obj=state['goalies'].setdefault(pid,dict(starts=0,apps=[]))
            obj['apps'].append(app);obj['last']=n
            obj['starts']+=int(pid==z['starter'])
    h,a=g['home']['ppo'],g['away']['ppo'];l=g['labels']
    ev=[1,h+a,l['home_score']+l['away_score'],l['home_p1_goals']+l['away_p1_goals'],a-h]
    for k in ['_']+[refkey(r) for r in g['refs']]:
        state['refs'][k]=[a+b for a,b in zip(state['refs'].get(k,[0]*5),ev)]
 state['through']=day

def forecasts(x,weights):
 out={}
 for m,w in weights['markets'].items():
    if not all(k in x for k in w['cols']):continue
    z=np.array([x[k] for k in w['cols']],dtype=float)
    z=(np.where(np.isfinite(z),z,w['median'])-w['mean'])/w['scale']
    h,a=[float(np.exp(b+z@coef)) for b,coef in w['weights']]
    out[m]=(h,a)
 return out

def probability(m,line,h,a,en):
 if m=='P1_ML':return skellam.sf(np.floor(-np.asarray(line)),h,a)
 if m!='FG_PL':raise ValueError(m)
 return np.where(np.asarray(line)<0,skellam.sf(1,h,a)+en*skellam.pmf(1,h,a),1-skellam.cdf(-2,h,a)-en*skellam.pmf(-1,h,a))

def infer(state,pre,weights):
 if weights['train_max']>=pre['day']:raise ValueError('future weights')
 fc=forecasts(features(state,pre),weights)
 return {m:{v:float(probability(m,v,h,a,weights['en'])) for v in ((-.5,.5) if m=='P1_ML' else (-1.5,1.5))} for m,(h,a) in fc.items()}


def skaters_by_id(pb,summary,jerseys=None):
 """Convert official ES (name -> [position, TOI, PP TOI, goals, assists, SOG]) to NHL ids.
 An alternate spelling requires the ES jersey crosswalk for that final game."""
 result={}
 for side in SIDES:
    t=pb[side+'Team']['id']
    ps=[p for p in pb['rosterSpots'] if p['teamId']==t and p['positionCode']!='G']
    names={canonical(p['lastName']['default']+p['firstName']['default'],p['positionCode']):str(p['playerId']) for p in ps}
    sweaters={int(p['sweaterNumber']):str(p['playerId']) for p in ps}
    if jerseys is not None:
        names={nm:sweaters[int(no)] for nm,no in jerseys[side].items()}
    row={names[k]:v for k,v in summary[side].items()}
    if len(row)!=len(ps) or set(row)!=set(sweaters.values()):raise ValueError(('invalid skater map',pb['id'],side))
    result[side]=row
 return result

