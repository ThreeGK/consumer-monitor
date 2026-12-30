# The Shopper Squeeze Index & The Trade Down Monitor: monthly refresh.
# Usage: python3 -I refresh.py <folder of saved FRED downloads> <out-dir> [public_template.html]
# Input: saved JSON responses holding FRED series observations (each with "observations" and the series'
#        FRED URL or id). Optional extras in the same folder: umich_ics.csv (Michigan's monthly sentiment file).
# Metro series (METRO_SERIES) are optional: without them the page skips the metro panel.
# Output: public_data.json, trade_down.json and squeeze.json (full monthly history), share.png,
#         and public.html (if a template with __DATA__ is given).
import json, sys, os, glob, warnings
import pandas as pd, numpy as np
warnings.filterwarnings('ignore')

SERIES = ['RSFSDP', 'CUSR0000SAF11', 'CUSR0000SEFV', 'DFXARC1M027SBEA', 'DFXARG3M086SBEA', 'SM452319USS', 'RSCCAS', 'RSFHFS',
          'CPIAPPSL', 'CUSR0000SAH3', 'CUSR0000SACL1E', 'MRTSSM45330USN', 'MRTSSM4481USN', 'MRTSSM44112USN', 'MRTSSM44111USN',
          'CUSR0000SETA01', 'CUSR0000SETA02', 'APU000074714', 'CUSR0000SEHA', 'CUSR0000SAH2', 'AHETPI', 'CPIAUCSL', 'UNRATE',
          'ICSA', 'PSAVERT', 'DRCCLACBS', 'CDSP', 'UMCSENT']
QUARTERLY = ['DRCCLACBS', 'CDSP']
LAGGED = ('PSAVERT', 'UNRATE', 'ICSA', 'AHETPI', 'APU000074714')
# Metro Squeeze (local food at home, rent and gasoline prices, local unemployment; savings and credit stay national).
# BLS stopped metro household-energy indexes after Dec 2024, and FRED lacks Los Angeles after the 2018 area redesign.
METRO = {'New York': ('A101', 'NEWY636UR'), 'Chicago': ('A207', 'CHIC917UR'), 'San Francisco': ('A422', 'SANF806UR'),
         'Miami': ('A320', 'MIAM112UR'), 'Atlanta': ('A319', 'ATLA013UR'), 'Dallas': ('A316', 'DALL148UR')}
METRO_ITEMS = ('SAF11', 'SEHA', 'SETB01')
METRO_SERIES = [f'CUUR{a}{i}' for a, _ in METRO.values() for i in METRO_ITEMS] + [u for _, u in METRO.values()] + [f'CUUR0000{i}' for i in METRO_ITEMS]
UMICH_MODE_ADJ = 6.6  # Michigan's own estimate of the 2024 phone-to-web level effect
B = ('2011-01-01', '2019-12-01')
L = np.log

def observation_blocks(d):
    # Every dict in a saved response that carries a FRED observations list, wherever it sits.
    if isinstance(d, dict):
        if isinstance(d.get('observations'), list) and (d.get('series_id') or d.get('source_url')):
            yield d
        else:
            for v in d.values(): yield from observation_blocks(v)
    elif isinstance(d, list):
        for v in d: yield from observation_blocks(v)

def load(indir):
    frames = {}
    for f in sorted(glob.glob(os.path.join(indir, '*'))):
        try: d = json.load(open(f))
        except Exception: continue
        if isinstance(d, list) and d and isinstance(d[0], dict) and 'text' in d[0]: d = json.loads(d[0]['text'])
        for r in observation_blocks(d):
            sid = r.get('series_id') or r['source_url'].rstrip('/').split('/')[-1]
            s = pd.Series({o['date']: (float(o['value']) if o['value'] not in ('.', '') else np.nan) for o in r['observations']})
            s.index = pd.to_datetime(s.index)
            s = s.resample('MS').mean() if sid == 'ICSA' and len(s) > 400 else s
            frames[sid] = s
    missing = [s for s in SERIES if s not in frames]
    if missing: sys.exit('Missing series: ' + ', '.join(missing))
    df = pd.DataFrame(frames).sort_index().asfreq('MS')
    # FRED posts Michigan sentiment a month or more late. If the fetch folder holds Michigan's own monthly file
    # (https://www.sca.isr.umich.edu/files/tbmics.csv, columns Month,YYYY,ICS_ALL), its values take priority.
    mf = os.path.join(indir, 'umich_ics.csv')
    if os.path.exists(mf):
        u = pd.read_csv(mf)
        u.index = pd.to_datetime(u.Month + ' ' + u.YYYY.astype(str), format='%B %Y')
        u = u.ICS_ALL.astype(float)
        df = df.reindex(df.index.union(u.index)).asfreq('MS')
        df['UMCSENT'] = u.reindex(df.index).combine_first(df['UMCSENT'])
    return df

CARD_CSV = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data', 'nyfed_card_flow.csv')
CARD_SOURCE = {'name': None}

def card_input(df, end):
    """Card balances newly 90+ days delinquent, all lenders (New York Fed Consumer Credit Panel/Equifax), quarterly.
    Falls back to the commercial-bank delinquency rate (DRCCLACBS) if the saved history is missing or more than
    eight months stale, and records which source was used."""
    try:
        c = pd.read_csv(CARD_CSV, parse_dates=['date']).set_index('date').cc_flow_90
        if (end - c.index[-1]).days <= 245:
            CARD_SOURCE['name'] = f"nyfed (through quarter starting {c.index[-1].date()})"
            return c.reindex(df.index).ffill(limit=8)
        print(f'WARNING: NY Fed card data stale (last quarter {c.index[-1].date()}); using bank delinquency', file=sys.stderr)
    except Exception as e:
        print(f'WARNING: NY Fed card data unavailable ({e}); using bank delinquency', file=sys.stderr)
    CARD_SOURCE['name'] = 'bank (DRCCLACBS fallback)'
    return df.DRCCLACBS.ffill(limit=8)

def build(df):
    end = df['CPIAUCSL'].last_valid_index()
    df = df.loc[:end].copy()
    for col in df.columns:
        if col in QUARTERLY: continue
        df[col] = df[col].interpolate(limit=1, limit_area='inside')
        last = df[col].last_valid_index()
        if col in LAGGED and last is not None and last < end:
            df.loc[last:end, col] = df.loc[last:end, col].ffill(limit=1)  # one-month publication lag
    def z(s, sign=1, cap=3):
        b = s[B[0]:B[1]]; return (sign * (s - b.mean()) / b.std()).clip(-cap, cap)
    rb = lambda x: x / x['2019'].mean()
    # Trade Down
    eat = L(df.DFXARC1M027SBEA / df.DFXARG3M086SBEA) - L(df.RSFSDP / df.CUSR0000SEFV)
    vd = np.exp(.6 * L(rb(df.CUSR0000SAF11)) + .4 * L(rb(df.CUSR0000SACL1E)))
    val = L(df.SM452319USS / vd) - L(df.RSCCAS / df.CPIAPPSL + df.RSFHFS / df.CUSR0000SAH3)
    sec = L(df.MRTSSM45330USN / df.CUSR0000SACL1E) - L(df.MRTSSM4481USN / df.CPIAPPSL)
    veh = L(df.MRTSSM44112USN / df.CUSR0000SETA02) - L(df.MRTSSM44111USN / df.CUSR0000SETA01)
    td = pd.DataFrame({'eat_in': z(eat.diff(12)), 'value_goods': z(val.diff(12)), 'secondhand': z(sec.diff(12)), 'used_vs_new': z(veh.diff(12))})
    W = {'eat_in': .4, 'value_goods': .2, 'secondhand': .2, 'used_vs_new': .2}
    td['composite_z'] = sum(td[k] * w for k, w in W.items()).where(td[list(W)].notna().all(axis=1))
    td['trade_down_index'] = 100 + 10 * td.composite_z
    td['trade_down_3m'] = td.trade_down_index.rolling(3, min_periods=3).mean()
    # Squeeze
    cpi = df.CPIAUCSL
    c = pd.DataFrame({
        'food_home': z(df.CUSR0000SAF11.pct_change(12)), 'rent': z(df.CUSR0000SEHA.pct_change(12)),
        'gasoline': z(df.APU000074714.pct_change(12)), 'home_energy': z(df.CUSR0000SAH2.pct_change(12)),
        'real_wages': z(df.AHETPI.pct_change(12) - cpi.pct_change(12), -1), 'unemployment': z(df.UNRATE.diff(12)),
        'jobless_claims': z(df.ICSA.pct_change(12)), 'saving_rate': z(df.PSAVERT, -1),
        'card_delinq': z(card_input(df, end)), 'debt_service': z(df.CDSP.ffill(limit=8))})
    P = {'costs': ['food_home', 'rent', 'gasoline', 'home_energy'], 'income_jobs': ['real_wages', 'unemployment', 'jobless_claims'],
         'cushion_credit': ['saving_rate', 'card_delinq', 'debt_service']}
    for p, cols in P.items(): c[p] = c[cols].mean(axis=1)
    c['composite_z'] = c[list(P)].mean(axis=1).where(c.costs.notna() & c.income_jobs.notna())
    c['squeeze_index'] = 100 + 10 * c.composite_z
    c['squeeze_3m'] = c.squeeze_index.rolling(3, min_periods=3).mean()
    # Michigan moved from phone to web interviews between April and July 2024. Web respondents read lower, and Michigan
    # estimated the level effect at 6.6 points. Add it back, phased in over the transition, so recent readings sit on the
    # same footing as the phone-era 2011-2019 baseline.
    mode = pd.Series(0.0, index=df.index)
    for m, w in (('2024-04-01', .25), ('2024-05-01', .5), ('2024-06-01', .75)): mode[m] = w
    mode[mode.index >= '2024-07-01'] = 1.0
    c['sentiment_implied_index'] = 100 + 10 * z(df.UMCSENT + UMICH_MODE_ADJ * mode, -1, cap=99)
    return td['2011':end], c['2011':end], end

def metro(df, sq):
    if any(s not in df.columns for s in METRO_SERIES): return None
    end = sq.index[-1]
    m = df[METRO_SERIES].loc[:end].interpolate(limit=2, limit_area='inside')
    def z(s):
        b = s[B[0]:B[1]]; return ((s - b.mean()) / b.std()).clip(-3, 3)
    cush = sq['cushion_credit']
    LBL = {'food': 'Food prices', 'rent': 'Rent', 'gas': 'Gas prices', 'jobs': 'Job market'}
    out = []
    for name, (a, u) in list(METRO.items()) + [('U.S., same inputs', ('0000', 'UNRATE'))]:
        parts = pd.DataFrame({'food': z(m[f'CUUR{a}SAF11'].pct_change(12)), 'rent': z(m[f'CUUR{a}SEHA'].pct_change(12)),
                              'gas': z(m[f'CUUR{a}SETB01'].pct_change(12))})
        ur = (df.UNRATE if u == 'UNRATE' else m[u]).loc[:end].ffill(limit=1)
        parts['jobs'] = z(ur.diff(12))
        costs = parts[['food', 'rent', 'gas']].mean(axis=1)
        comp = pd.concat([costs, parts.jobs, cush], axis=1).mean(axis=1).where(costs.notna() & parts.jobs.notna())
        s3 = (100 + 10 * comp).rolling(3, min_periods=3).mean()
        last = s3.last_valid_index()
        if last is None: return None
        p = parts.loc[last].dropna().sort_values()
        ago = s3.get(last - pd.DateOffset(years=1))
        out.append({'name': name, 'date': last.strftime('%Y-%m-%d'), 'v': round(float(s3[last]), 1),
                    'chg12': None if ago is None or pd.isna(ago) else round(float(s3[last] - ago), 1),
                    'band': band_sq(float(s3[last])), 'top': LBL[p.index[-1]], 'top_z': round(float(p.iloc[-1]), 1),
                    'low': LBL[p.index[0]], 'low_z': round(float(p.iloc[0]), 1)})
    return out


GAUGE = (85, 125)  # dial range; bands at 95 / 105 / 115
GAUGE_COLORS = {
    'sq': ['#b9cbe0', '#d9dce2', '#e8a0a5', '#c1121f'],   # Easing, Normal, Elevated, High
    'td': ['#c9ccd3', '#e3e5ea', '#86a7c6', '#0b4f8a'],   # Premium gaining, Normal, Trading down, Sharp trade down
}

def share_image(data, path, fontdir):
    """Monthly 1200x627 card with both gauges, for LinkedIn and link previews. Drawn at 3x and scaled down."""
    import math
    from PIL import Image, ImageDraw, ImageFont
    S = 3; W, H = 1200 * S, 627 * S
    try:
        F = lambda w, size: ImageFont.truetype(os.path.join(fontdir, f'literata-latin-{w}-normal.woff'), size * S)
        F(400, 10)
    except Exception:
        F = lambda w, size: ImageFont.truetype('DejaVuSerif-Bold.ttf' if w == 600 else 'DejaVuSerif.ttf', size * S)
    ink, mut, line, car, pru = '#10131a', '#5b6170', '#e3e5ea', '#c1121f', '#0b4f8a'
    im = Image.new('RGB', (W, H), 'white'); d = ImageDraw.Draw(im)
    MON = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December']
    mon = lambda s: f"{MON[int(s[5:7]) - 1]} {s[:4]}"
    P = 64 * S
    d.rectangle([0, 0, W, 10 * S], fill=ink)
    d.text((P, 44 * S), 'The Shopper Squeeze Index & The Trade Down Monitor', font=F(400, 22), fill=mut)
    pos = data['position']
    d.text((P, 76 * S), f'Shoppers are {pos.lower()}', font=F(600, 46), fill=ink)

    def gauge(cx, title, kind, r):
        v = r['v']; lo, hi = GAUGE
        R, w, cy = 158 * S, 30 * S, 412 * S
        ang = lambda x: 180 - (min(max(x, lo), hi) - lo) / (hi - lo) * 180
        edges = [lo, 95, 105, 115, hi]
        for i in range(4):
            a0, a1 = ang(edges[i]), ang(edges[i + 1])
            d.arc([cx - R, cy - R, cx + R, cy + R], start=-a0, end=-a1, fill=GAUGE_COLORS[kind][i], width=w)
        for tv in (95, 105, 115):
            a = math.radians(ang(tv)); r1, r2 = R + 6 * S, R + 18 * S
            d.line([cx + r1 * math.cos(a), cy - r1 * math.sin(a), cx + r2 * math.cos(a), cy - r2 * math.sin(a)], fill=mut, width=2 * S)
            tx, ty = cx + (R + 36 * S) * math.cos(a), cy - (R + 36 * S) * math.sin(a)
            d.text((tx, ty), str(tv), font=F(400, 18), fill=mut, anchor='mm')
        a = math.radians(ang(v)); L = R - 30 * S
        tip = (cx + L * math.cos(a), cy - L * math.sin(a))
        perp = (math.sin(a) * 9 * S, math.cos(a) * 9 * S)
        d.polygon([tip, (cx + perp[0], cy + perp[1]), (cx - perp[0], cy - perp[1])], fill=ink)
        d.ellipse([cx - 16 * S, cy - 16 * S, cx + 16 * S, cy + 16 * S], fill=ink)
        hotc = car if (kind == 'sq' and v >= 105) else ink
        d.text((cx, cy + 58 * S), f"{v:.1f}", font=F(600, 52), fill=hotc, anchor='mm')
        d.text((cx, cy + 104 * S), r['band'], font=F(600, 22), fill=hotc, anchor='mm')
        d.text((cx, 172 * S), title, font=F(600, 22), fill=car if kind == 'sq' else pru, anchor='mm')
        d.text((cx, cy + 136 * S), f"3-month average through {mon(r['date'])}", font=F(400, 17), fill=mut, anchor='mm')

    gauge(330 * S, 'Shopper Squeeze: budget pressure', 'sq', data['sq'])
    gauge(870 * S, 'Trade Down: shift to cheaper options', 'td', data['td'])
    d.line([P, 573 * S, W - P, 573 * S], fill=line, width=2 * S)
    g = data['mood']['gap']
    d.text((P, 598 * S), f"Position: {pos} · Mood Gap {'+' if g > 0 else ''}{g:.1f} · 100 = 2011–2019 normal", font=F(400, 18), fill=mut, anchor='lm')
    d.text((W - P, 598 * S), 'data.thecornerofmainandmain.com', font=F(600, 18), fill=pru, anchor='rm')
    im.resize((1200, 627), Image.LANCZOS).save(path)

def rows(d, cols):
    d = d[cols]; d = d[d.notna().any(axis=1)]
    return [{'date': ix.strftime('%Y-%m-%d'), **{k: (None if pd.isna(r[k]) else round(float(r[k]), 2)) for k in cols}} for ix, r in d.iterrows()]

def band_sq(v): return 'Easing' if v < 95 else 'Normal' if v < 105 else 'Elevated' if v < 115 else 'High'
def band_td(v): return 'Premium gaining' if v < 95 else 'Normal' if v < 105 else 'Trading down' if v < 115 else 'Sharp trade down'
def pos(q, t): return ('Retrenching' if t >= 105 else 'Absorbing') if q >= 105 else ('Choosing Value' if t >= 105 else 'Spending Freely' if t < 95 else 'Steady')

def main():
    indir, outdir = sys.argv[1], sys.argv[2]
    tmpl = sys.argv[3] if len(sys.argv) > 3 else None
    os.makedirs(outdir, exist_ok=True)
    df = load(indir)
    td, sq, end = build(df)
    pulled = pd.Timestamp.now(tz='UTC').strftime('%Y-%m-%d')
    tcols = ['eat_in', 'value_goods', 'secondhand', 'used_vs_new', 'composite_z', 'trade_down_index', 'trade_down_3m']
    scols = ['food_home', 'rent', 'gasoline', 'home_energy', 'real_wages', 'unemployment', 'jobless_claims', 'saving_rate', 'card_delinq',
             'debt_service', 'costs', 'income_jobs', 'cushion_credit', 'composite_z', 'squeeze_index', 'squeeze_3m', 'sentiment_implied_index']
    json.dump({'pulled': pulled, 'rows': rows(td, tcols)}, open(os.path.join(outdir, 'trade_down.json'), 'w'))
    json.dump({'pulled': pulled, 'rows': rows(sq, scols)}, open(os.path.join(outdir, 'squeeze.json'), 'w'))
    # public page data
    tl = td.trade_down_3m.dropna(); sl = sq.squeeze_3m.dropna()
    tdate, sdate = tl.index[-1], sl.index[-1]
    ago = lambda s, d: (round(round(float(s[d]), 2) - round(float(s[d - pd.DateOffset(years=1)]), 2) + 1e-9, 1) if (d - pd.DateOffset(years=1)) in s.index else None)
    both = sq[['squeeze_index', 'sentiment_implied_index']].dropna()
    md = both.index[-1]
    pairs = pd.concat([sl.rename('sq'), tl.rename('td')], axis=1).dropna(how='all')
    tdm = td.dropna(subset=['trade_down_index']).iloc[-1]; tdm_date = td.dropna(subset=['trade_down_index']).index[-1]
    sqm = sq.dropna(subset=['squeeze_index']).iloc[-1]; sqm_date = sq.dropna(subset=['squeeze_index']).index[-1]
    hist = pd.concat([sq.squeeze_3m.rename('sq'), td.trade_down_3m.rename('td')], axis=1).dropna(how='all')
    r1 = lambda v: None if pd.isna(v) else round(round(float(v), 2) + 1e-9, 1)  # round via 2 decimals so the page and the JSON history agree
    data = {
        'pulled': pulled,
        'sq': {'date': sdate.strftime('%Y-%m-%d'), 'v': r1(sl.iloc[-1]), 'month': r1(sq.squeeze_index[sdate]), 'chg12': ago(sl, sdate), 'band': band_sq(r1(sl.iloc[-1]))},
        'td': {'date': tdate.strftime('%Y-%m-%d'), 'v': r1(tl.iloc[-1]), 'month': r1(td.trade_down_index[tdate]), 'chg12': ago(tl, tdate), 'band': band_td(r1(tl.iloc[-1]))},
        'position': pos(r1(sl.iloc[-1]), r1(tl.iloc[-1])),
        'mood': {'date': md.strftime('%Y-%m-%d'), 'gap': r1(both.sentiment_implied_index[md] - both.squeeze_index[md])},
        'pairs': [{'d': i.strftime('%Y-%m-%d'), 'sq': r1(r.sq), 'td': r1(r.td), 'p': (pos(r1(r.sq), r1(r.td)) if pd.notna(r.sq) and pd.notna(r.td) else None)} for i, r in pairs.iloc[-24:].iterrows()],
        'hist': [{'d': i.strftime('%Y-%m-%d'), 'sq': r1(r.sq), 'td': r1(r.td)} for i, r in hist.iterrows()],
        'sqparts': {'date': sqm_date.strftime('%Y-%m-%d'), 'z': {k: r1(sqm[k]) for k in scols[:10]}},
        'tdparts': {'date': tdm_date.strftime('%Y-%m-%d'), 'z': {k: r1(tdm[k]) for k in tcols[:4]}},
        'metro': metro(df, sq),
    }
    json.dump(data, open(os.path.join(outdir, 'public_data.json'), 'w'))
    try:
        share_image(data, os.path.join(outdir, 'share.png'), os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fonts'))
    except Exception as e:
        print('share image skipped:', e, file=sys.stderr)
    if tmpl:
        html = open(tmpl).read().replace('__DATA__', json.dumps(data).replace('</', '<\\/'))
        open(os.path.join(outdir, 'public.html'), 'w').write(html)
    print(json.dumps({'squeeze_3m': data['sq'], 'trade_down_3m': data['td'], 'position': data['position'], 'mood': data['mood'], 'card_source': CARD_SOURCE['name'], 'metro': data['metro']}))

if __name__ == '__main__':
    main()
