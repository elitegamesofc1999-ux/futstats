"""
Fonte de dados: API pública da ESPN (sem chave, sem limite de datas).
Salva tudo em SQLite para o site ficar rápido.
"""
import json
import os
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import requests

BASE = "https://site.api.espn.com/apis/site/v2/sports/soccer"
DB_PATH = os.path.join(os.path.dirname(__file__), "data", "espn.db")
TZ_OFFSET = int(os.environ.get("TZ_OFFSET_HOURS", "-3"))  # Fortaleza = UTC-3
LOCAL_TZ = timezone(timedelta(hours=TZ_OFFSET))

# (nome, bandeira, grupo, ativa por padrão no filtro de mercado)
LEAGUES = {
    # Principais
    "eng.1": ("Premier League", "🏴󠁧󠁢󠁥󠁮󠁧󠁿", "Principais", True),
    "esp.1": ("La Liga", "🇪🇸", "Principais", True),
    "ita.1": ("Serie A", "🇮🇹", "Principais", True),
    "ger.1": ("Bundesliga", "🇩🇪", "Principais", True),
    "fra.1": ("Ligue 1", "🇫🇷", "Principais", True),
    "bra.1": ("Brasileirão", "🇧🇷", "Principais", True),
    # Continentais
    "uefa.champions": ("Champions League", "🏆", "Continentais", True),
    "uefa.europa": ("Europa League", "🏆", "Continentais", True),
    "uefa.europa.conf": ("Conference League", "🏆", "Continentais", False),
    "conmebol.libertadores": ("Libertadores", "🏆", "Continentais", True),
    "conmebol.sudamericana": ("Sul-Americana", "🏆", "Continentais", False),
    # Europa 2º escalão
    "ned.1": ("Eredivisie", "🇳🇱", "Europa", True),
    "por.1": ("Liga Portugal", "🇵🇹", "Europa", True),
    "eng.2": ("Championship", "🏴󠁧󠁢󠁥󠁮󠁧󠁿", "Europa", True),
    "bel.1": ("Pro League Bélgica", "🇧🇪", "Europa", False),
    "tur.1": ("Süper Lig Turquia", "🇹🇷", "Europa", False),
    "sco.1": ("Premiership Escócia", "🏴󠁧󠁢󠁳󠁣󠁴󠁿", "Europa", False),
    "aut.1": ("Bundesliga Áustria", "🇦🇹", "Europa", False),
    "gre.1": ("Super League Grécia", "🇬🇷", "Europa", False),
    "rus.1": ("Premier League Rússia", "🇷🇺", "Europa", False),
    # Nórdicos
    "swe.1": ("Allsvenskan Suécia", "🇸🇪", "Nórdicos", False),
    "nor.1": ("Eliteserien Noruega", "🇳🇴", "Nórdicos", False),
    "den.1": ("Superliga Dinamarca", "🇩🇰", "Nórdicos", False),
    "fin.1": ("Veikkausliiga Finlândia", "🇫🇮", "Nórdicos", False),
    "sui.1": ("Super League Suíça", "🇨🇭", "Europa", False),
    # Segundas divisões
    "bra.2": ("Série B", "🇧🇷", "2ª divisão", False),
    "ger.2": ("2. Bundesliga", "🇩🇪", "2ª divisão", False),
    "esp.2": ("La Liga 2", "🇪🇸", "2ª divisão", False),
    "ita.2": ("Serie B Itália", "🇮🇹", "2ª divisão", False),
    "fra.2": ("Ligue 2", "🇫🇷", "2ª divisão", False),
    "eng.3": ("League One", "🏴󠁧󠁢󠁥󠁮󠁧󠁿", "2ª divisão", False),
    # Américas / outros
    "arg.1": ("Liga Argentina", "🇦🇷", "Américas", False),
    "mex.1": ("Liga MX", "🇲🇽", "Américas", False),
    "usa.1": ("MLS", "🇺🇸", "Américas", False),
    "jpn.1": ("J-League", "🇯🇵", "Outros", False),
    "ksa.1": ("Saudi Pro League", "🇸🇦", "Outros", False),
    # Seleções
    "fifa.friendly": ("Amistosos de seleções", "🌍", "Seleções", True),
    "uefa.nations": ("Nations League", "🇪🇺", "Seleções", True),
    "fifa.worldq.uefa": ("Eliminatórias Europa", "🌍", "Seleções", True),
    "fifa.worldq.conmebol": ("Eliminatórias Sul-Americanas", "🌎", "Seleções", True),
    "fifa.worldq.concacaf": ("Eliminatórias Concacaf", "🌎", "Seleções", False),
    "fifa.worldq.afc": ("Eliminatórias Ásia", "🌏", "Seleções", False),
    "fifa.worldq.caf": ("Eliminatórias África", "🌍", "Seleções", False),
    "fifa.world": ("Copa do Mundo", "🏆", "Seleções", True),
    "uefa.euro": ("Eurocopa", "🏆", "Seleções", False),
    "conmebol.america": ("Copa América", "🏆", "Seleções", False),
}
NATIONAL = ["fifa.friendly", "uefa.nations", "fifa.worldq.uefa", "fifa.worldq.conmebol", "fifa.worldq.concacaf",
            "fifa.worldq.afc", "fifa.worldq.caf", "fifa.world", "uefa.euro", "conmebol.america"]
DEFAULT_LEAGUES = [k for k, v in LEAGUES.items() if v[3]]
EURO_CUPS = ["uefa.champions", "uefa.europa", "uefa.europa.conf"]
CONMEBOL = ["conmebol.libertadores", "conmebol.sudamericana"]
DOMESTIC_CUPS = {
    "eng.1": ["eng.fa", "eng.league_cup"], "eng.2": ["eng.fa", "eng.league_cup"], "eng.3": ["eng.fa", "eng.league_cup"],
    "esp.1": ["esp.copa_del_rey"], "esp.2": ["esp.copa_del_rey"], "ita.1": ["ita.coppa_italia"], "ita.2": ["ita.coppa_italia"],
    "ger.1": ["ger.dfb_pokal"], "ger.2": ["ger.dfb_pokal"], "fra.1": ["fra.coupe_de_france"], "fra.2": ["fra.coupe_de_france"],
    "bra.1": ["bra.copa_do_brasil"], "bra.2": ["bra.copa_do_brasil"], "ned.1": ["ned.cup"], "por.1": ["por.taca"],
}
_BIG5 = ["eng.1", "esp.1", "ita.1", "ger.1", "fra.1", "por.1", "ned.1", "bel.1", "tur.1", "sco.1", "aut.1"]


def extras_for(league_id):
    """Competições extras para buscar o histórico de um time dessa liga."""
    if league_id in NATIONAL:
        return NATIONAL
    if league_id in EURO_CUPS:
        return _BIG5
    if league_id in CONMEBOL:
        return ["bra.1", "arg.1", "mex.1"]
    if league_id.startswith(("bra", "arg")):
        return DOMESTIC_CUPS.get(league_id, []) + CONMEBOL
    if league_id in ("mex.1", "usa.1"):
        return ["concacaf.champions", "usa.open"] if league_id == "usa.1" else ["concacaf.champions"]
    if league_id in ("jpn.1", "ksa.1"):
        return ["afc.champions"]
    return DOMESTIC_CUPS.get(league_id, []) + EURO_CUPS


CUP_NAMES = {
    "eng.fa": "FA Cup", "eng.league_cup": "Copa da Liga", "esp.copa_del_rey": "Copa del Rey",
    "ita.coppa_italia": "Coppa Italia", "ger.dfb_pokal": "DFB Pokal", "fra.coupe_de_france": "Coupe de France",
    "bra.copa_do_brasil": "Copa do Brasil", "ned.cup": "KNVB Beker", "por.taca": "Taça de Portugal",
    "concacaf.champions": "Concachampions", "usa.open": "US Open Cup", "afc.champions": "AFC Champions",
}

STAT_MAP = {  # nome ESPN -> nome usado em analysis.py
    "wonCorners": "Corner Kicks", "yellowCards": "Yellow Cards", "redCards": "Red Cards",
    "totalShots": "Total Shots", "shotsOnTarget": "Shots on Goal", "foulsCommitted": "Fouls",
    "offsides": "Offsides", "possessionPct": "Ball Possession", "saves": "Goalkeeper Saves",
    "blockedShots": "Blocked Shots", "totalTackles": "Tackles",
}
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) FutStats/1.0"}


# ----------------------------------------------------------------- DB
def db():
    con = sqlite3.connect(DB_PATH, check_same_thread=False, timeout=30)
    con.row_factory = sqlite3.Row
    return con


def init_db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    with db() as con:
        con.executescript(
            """
            CREATE TABLE IF NOT EXISTS fixtures(
                id INTEGER PRIMARY KEY,
                date TEXT, ts INTEGER, league_id TEXT, league_name TEXT,
                home_id INTEGER, home_name TEXT, home_logo TEXT,
                away_id INTEGER, away_name TEXT, away_logo TEXT,
                home_goals INTEGER, away_goals INTEGER, status TEXT,
                stats_json TEXT, players_json TEXT
            );
            CREATE INDEX IF NOT EXISTS ix_home ON fixtures(home_id, ts);
            CREATE INDEX IF NOT EXISTS ix_away ON fixtures(away_id, ts);
            CREATE TABLE IF NOT EXISTS cache(key TEXT PRIMARY KEY, value TEXT, saved_at INTEGER);
            """
        )


def cache_get(key, max_age):
    with db() as con:
        r = con.execute("SELECT value, saved_at FROM cache WHERE key=?", (key,)).fetchone()
    if r and time.time() - r["saved_at"] < max_age:
        return json.loads(r["value"])
    return None


def cache_set(key, value):
    with db() as con:
        con.execute("INSERT OR REPLACE INTO cache VALUES(?,?,?)", (key, json.dumps(value), int(time.time())))


def get(path, **params):
    r = requests.get(f"{BASE}/{path}", params=params, headers=HEADERS, timeout=25)
    r.raise_for_status()
    return r.json()


# ------------------------------------------------------------ parsing
def _event_row(e, league_id):
    c = e["competitions"][0]
    home = next(x for x in c["competitors"] if x["homeAway"] == "home")
    away = next(x for x in c["competitors"] if x["homeAway"] == "away")
    st = c["status"]["type"]
    status = "FT" if st.get("completed") else ("NS" if st.get("state") == "pre" else "LIVE")
    dt = datetime.strptime(e["date"], "%Y-%m-%dT%H:%MZ").replace(tzinfo=timezone.utc)
    local = dt.astimezone(LOCAL_TZ)

    def score(x):
        s = x.get("score")
        if isinstance(s, dict):
            s = s.get("value", s.get("displayValue"))
        try:
            return int(float(s))
        except (TypeError, ValueError):
            return None

    def logo(x):
        t = x["team"]
        if t.get("logo"):
            return t["logo"]
        if t.get("logos"):
            return t["logos"][0]["href"]
        return f"https://a.espncdn.com/i/teamlogos/soccer/500/{t['id']}.png"

    return dict(
        id=int(e["id"]), date=local.isoformat(), ts=int(dt.timestamp()),
        league_id=league_id, league_name=(LEAGUES[league_id][0] if league_id in LEAGUES else CUP_NAMES.get(league_id, league_id)),
        home_id=int(home["team"]["id"]), home_name=home["team"]["displayName"], home_logo=logo(home),
        away_id=int(away["team"]["id"]), away_name=away["team"]["displayName"], away_logo=logo(away),
        home_goals=score(home), away_goals=score(away), status=status,
        status_detail=st.get("shortDetail", ""),
    )


def upsert_fixture(row):
    with db() as con:
        con.execute(
            """INSERT INTO fixtures(id,date,ts,league_id,league_name,home_id,home_name,home_logo,
                 away_id,away_name,away_logo,home_goals,away_goals,status)
               VALUES(:id,:date,:ts,:league_id,:league_name,:home_id,:home_name,:home_logo,
                 :away_id,:away_name,:away_logo,:home_goals,:away_goals,:status)
               ON CONFLICT(id) DO UPDATE SET date=excluded.date, ts=excluded.ts,
                 home_goals=excluded.home_goals, away_goals=excluded.away_goals, status=excluded.status""",
            row,
        )


# ------------------------------------------------------ jogos do dia
def fixtures_by_date(d: str, leagues=None):
    """d = 'YYYY-MM-DD' (horário local). Consulta o dia e o seguinte em UTC e filtra."""
    leagues = leagues or list(LEAGUES)
    key = f"day:{d}:{len(leagues)}:{hash(tuple(leagues)) & 0xffffff}"
    cached = cache_get(key, 600)
    if cached is not None:
        return cached
    day = datetime.strptime(d, "%Y-%m-%d").date()
    dates = [f"{day:%Y%m%d}", f"{(day + timedelta(days=1)):%Y%m%d}"]

    def one(arg):
        lg, dt = arg
        try:
            data = get(f"{lg}/scoreboard", dates=dt)
        except Exception:
            return []
        return [_event_row(e, lg) for e in data.get("events", [])]

    rows, seen = [], set()
    with ThreadPoolExecutor(8) as ex:
        for lst in ex.map(one, [(lg, dt) for lg in leagues for dt in dates]):
            for r in lst:
                if r["id"] not in seen:
                    seen.add(r["id"]); rows.append(r)
    rows = [r for r in rows if r["date"][:10] == d]
    for r in rows:
        upsert_fixture(r)
    rows.sort(key=lambda r: r["ts"])
    cache_set(key, rows)
    return rows


# ------------------------------------------------- histórico do time
def _season_year(league_id):
    today = datetime.now(LOCAL_TZ)
    if league_id.startswith(("bra", "conmebol", "arg", "swe", "nor", "fin", "usa", "jpn", "mex", "fifa", "uefa.nations", "uefa.euro")):
        return today.year
    return today.year if today.month >= 7 else today.year - 1


def _sched(team_id, lg, season=None):
    key = f"sched:{lg}:{team_id}:{season or 'cur'}"
    cached = cache_get(key, 6 * 3600 if season is None else 30 * 86400)
    if cached is None:
        try:
            params = {"season": season} if season else {}
            data = get(f"{lg}/teams/{team_id}/schedule", **params)
            cached = [_event_row(e, lg) for e in data.get("events", [])]
        except Exception:
            cached = []
        cache_set(key, cached)
    return cached


def team_schedule(team_id, league_id, n=10):
    """Últimos jogos finalizados do time: liga + copas/continentais; se faltar, temporada anterior."""
    comps = [league_id] + [c for c in extras_for(league_id) if c != league_id]
    events = {}
    with ThreadPoolExecutor(4) as ex:
        for lst in ex.map(lambda lg: _sched(team_id, lg), comps):
            for r in lst:
                events[r["id"]] = r
    fin = [r for r in events.values() if r["status"] == "FT" and r["home_goals"] is not None]
    if len(fin) < n:  # início de temporada: completa com a anterior
        prev = _season_year(league_id) - 1
        with ThreadPoolExecutor(4) as ex:
            for lst in ex.map(lambda lg: _sched(team_id, lg, prev), comps):
                for r in lst:
                    if r["id"] not in events and r["status"] == "FT" and r["home_goals"] is not None:
                        events[r["id"]] = r; fin.append(r)
    fin.sort(key=lambda r: -r["ts"])
    return fin


def fetch_summary(fid, league_id):
    """Estatísticas + jogadores de um jogo finalizado (salvo para sempre)."""
    with db() as con:
        r = con.execute("SELECT stats_json FROM fixtures WHERE id=?", (fid,)).fetchone()
    if r and r["stats_json"]:
        return True
    try:
        data = get(f"{league_id}/summary", event=fid)
    except Exception:
        return False
    stats, players = {}, {}
    for t in data.get("boxscore", {}).get("teams", []):
        d = {}
        for s in t.get("statistics", []):
            name = STAT_MAP.get(s["name"])
            if name:
                try:
                    d[name] = float(s["displayValue"])
                except ValueError:
                    d[name] = 0
        stats[str(t["team"]["id"])] = d
    for t in data.get("rosters", []):
        lst = []
        for p in t.get("roster", []):
            st = {s["name"]: s.get("value") or 0 for s in p.get("stats", [])}
            if not st.get("appearances") and not p.get("starter"):
                continue
            a = p["athlete"]
            lst.append(dict(
                id=int(a["id"]), name=a["displayName"], photo=a.get("headshot", {}).get("href") if isinstance(a.get("headshot"), dict) else None,
                minutes=0, shots=st.get("totalShots", 0), shots_on=st.get("shotsOnTarget", 0),
                goals=st.get("totalGoals", 0), assists=st.get("goalAssists", 0),
                fouls=st.get("foulsCommitted", 0), fouled=st.get("foulsSuffered", 0),
                yellow=st.get("yellowCards", 0), red=st.get("redCards", 0), tackles=0, key_passes=0,
            ))
        players[str(t["team"]["id"])] = lst
    # 1º tempo: placar do intervalo + cartões por período
    try:
        for x in data["header"]["competitions"][0]["competitors"]:
            ls = x.get("linescores") or []
            if ls:
                stats.setdefault(str(x["team"]["id"]), {})["HT Goals"] = float(ls[0].get("displayValue") or 0)
    except (KeyError, IndexError, ValueError):
        pass
    for k in data.get("keyEvents", []):
        tid = str((k.get("team") or {}).get("id", ""))
        if tid not in stats or (k.get("period") or {}).get("number") != 1:
            continue
        txt = (k.get("type") or {}).get("text", "")
        if "Card" in txt:
            stats[tid]["HT Cards"] = stats[tid].get("HT Cards", 0) + 1
    for tid in stats:
        stats[tid].setdefault("HT Cards", 0)
    if not stats:
        return False
    with db() as con:
        con.execute("UPDATE fixtures SET stats_json=?, players_json=? WHERE id=?",
                    (json.dumps(stats), json.dumps(players), fid))
    return True


def team_history(team_id, league_id, n=10):
    sched = team_schedule(team_id, league_id, n)[:n]
    for r in sched:
        upsert_fixture(r)
    with ThreadPoolExecutor(4) as ex:
        list(ex.map(lambda r: fetch_summary(r["id"], r["league_id"]), sched))
    ids = [r["id"] for r in sched]
    if not ids:
        return []
    with db() as con:
        rows = con.execute(
            f"SELECT * FROM fixtures WHERE id IN ({','.join('?' * len(ids))}) AND stats_json IS NOT NULL ORDER BY ts DESC",
            ids,
        ).fetchall()
    return [dict(r) for r in rows]


def h2h(home_id, away_id, limit=5):
    with db() as con:
        return [dict(r) for r in con.execute(
            """SELECT id,date,league_name,home_name,away_name,home_goals,away_goals FROM fixtures
               WHERE status='FT' AND ((home_id=? AND away_id=?) OR (home_id=? AND away_id=?))
               ORDER BY ts DESC LIMIT ?""", (home_id, away_id, away_id, home_id, limit)).fetchall()]


# ------------------------------------------------------ confronto direto (ESPN)
H2H_MAX = 10


def h2h_espn(fid, league_id, home_id, away_id):
    """Últimos confrontos diretos (ESPN 'seasonseries') com estatísticas de cada jogo. Cache 12h."""
    ck = f"h2h3:{fid}"
    c = cache_get(ck, 12 * 3600)
    if c is not None:
        return c
    out = dict(games=[], summary=None)
    try:
        data = get(f"{league_id}/summary", event=fid)
        series = [x for x in data.get("seasonseries", []) if x.get("events")]
        evs = series[0]["events"] if series else []
    except Exception:
        evs = []
    hid, aid = str(home_id), str(away_id)
    found = {}
    for e in evs:
        if (e.get("statusType") or {}).get("state") != "post":
            continue
        try:
            comp = {x["homeAway"]: x for x in e["competitors"]}
            th, ta = comp["home"]["team"], comp["away"]["team"]
            gh, ga = int(comp["home"].get("score") or 0), int(comp["away"].get("score") or 0)
        except (KeyError, ValueError, TypeError):
            continue
        found[str(e["id"])] = dict(id=str(e["id"]), date=e["date"][:10], competition=e.get("competitionName") or "",
                 home_id=str(th["id"]), away_id=str(ta["id"]), home_name=th.get("shortDisplayName") or th.get("displayName"),
                 away_name=ta.get("shortDisplayName") or ta.get("displayName"), home_goals=gh, away_goals=ga,
                 home_logo=th.get("logo"), away_logo=ta.get("logo"), stats={})
    # amplia: varre as últimas temporadas (liga + copas) do mandante procurando o adversário
    comps = [league_id] + [c for c in extras_for(league_id) if c != league_id]
    cur = _season_year(league_id)
    jobs = [(lg, yr) for yr in range(cur, cur - 5, -1) for lg in comps]
    with ThreadPoolExecutor(4) as ex:
        for lst in ex.map(lambda j: _sched(home_id, j[0], None if j[1] == cur else j[1]), jobs):
            for r in lst:
                if r["status"] != "FT" or r["home_goals"] is None or str(r["id"]) in found:
                    continue
                if {str(r["home_id"]), str(r["away_id"])} == {hid, aid}:
                    found[str(r["id"])] = dict(id=str(r["id"]), date=r["date"][:10], competition=r.get("league_name") or "",
                        home_id=str(r["home_id"]), away_id=str(r["away_id"]), home_name=r["home_name"], away_name=r["away_name"],
                        home_goals=r["home_goals"], away_goals=r["away_goals"], home_logo=r.get("home_logo"), away_logo=r.get("away_logo"), stats={})
    ordered = sorted(found.values(), key=lambda g: g["date"], reverse=True)[:H2H_MAX]
    games = []
    def _stats(g):
        try:  # estatísticas do jogo (escanteios, cartões, chutes…)
            d = get(f"{league_id}/summary", event=g["id"])
            for t in d.get("boxscore", {}).get("teams", []):
                st = {}
                for x in t.get("statistics", []):
                    n = STAT_MAP.get(x["name"])
                    if n:
                        try:
                            st[n] = float(x["displayValue"])
                        except ValueError:
                            st[n] = 0
                g["stats"][str(t["team"]["id"])] = st
            for x in d["header"]["competitions"][0]["competitors"]:
                ls = x.get("linescores") or []
                if ls:
                    g["stats"].setdefault(str(x["team"]["id"]), {})["HT Goals"] = float(ls[0].get("displayValue") or 0)
        except Exception:
            pass
        return g
    with ThreadPoolExecutor(3) as ex:
        games = list(ex.map(_stats, ordered))
    if games:
        def tot(g, k):
            v = [g["stats"].get(t, {}).get(k) for t in (g["home_id"], g["away_id"])]
            return None if any(x is None for x in v) else v[0] + v[1]
        def side(g, tid, k):
            return g["stats"].get(tid, {}).get(k)
        n = len(games)
        hw = sum(1 for g in games if (g["home_goals"] > g["away_goals"]) == (g["home_id"] == hid) and g["home_goals"] != g["away_goals"])
        dr = sum(1 for g in games if g["home_goals"] == g["away_goals"])
        goals = [g["home_goals"] + g["away_goals"] for g in games]
        def avg(xs):
            xs = [x for x in xs if x is not None]
            return round(sum(xs) / len(xs), 1) if xs else None
        def pct(xs):
            xs = [x for x in xs if x is not None]
            return round(100 * sum(1 for x in xs if x) / len(xs)) if xs else None
        gf = lambda g, tid: g["home_goals"] if g["home_id"] == tid else g["away_goals"]
        out["summary"] = dict(
            n=n, home_wins=hw, draws=dr, away_wins=n - hw - dr,
            avg_goals=avg(goals), over15=pct([x > 1.5 for x in goals]), over25=pct([x > 2.5 for x in goals]),
            btts=pct([g["home_goals"] > 0 and g["away_goals"] > 0 for g in games]),
            avg_corners=avg([tot(g, "Corner Kicks") for g in games]), over85c=pct([(tot(g, "Corner Kicks") or 0) > 8.5 if tot(g, "Corner Kicks") is not None else None for g in games]),
            avg_cards=avg([tot(g, "Yellow Cards") for g in games]), over35k=pct([(tot(g, "Yellow Cards") or 0) > 3.5 if tot(g, "Yellow Cards") is not None else None for g in games]),
            avg_shots=avg([tot(g, "Total Shots") for g in games]),
            home=dict(gf=avg([gf(g, hid) for g in games]), corners=avg([side(g, hid, "Corner Kicks") for g in games]), cards=avg([side(g, hid, "Yellow Cards") for g in games]), shots=avg([side(g, hid, "Total Shots") for g in games])),
            away=dict(gf=avg([gf(g, aid) for g in games]), corners=avg([side(g, aid, "Corner Kicks") for g in games]), cards=avg([side(g, aid, "Yellow Cards") for g in games]), shots=avg([side(g, aid, "Total Shots") for g in games])),
        )
    out["games"] = games
    cache_set(ck, out)
    return out
