# Monthly ward email: one issue per ward, written to docs/letter/latest.json for the Apps Script that sends it.
# Changes (new, moved, removed cameras; status changes) are measured against the camera snapshot taken when the previous
# data month arrived (data/letter_state.json). The script fills {{INTRO}} (welcome line or nothing) and {{UNSUB}}.
import json, math, datetime as dt, html as _h

FL = {'spd': 100, 'red': 150, 'stp': 100, 'trk': 0}   # lowest fine per type, as on the map
KINDS = {'spd': 'speed', 'red': 'red light', 'stp': 'stop sign', 'trk': 'truck restriction'}
WARDS = [str(w) for w in range(1, 9)]
ORD = {1: '1st', 2: '2nd', 3: '3rd'}
E = _h.escape
# the map's own tokens: ink, secondary ink, muted, hairline, red ink (buttons), link blue, page grey, accent red
INK, INK2, MUTED, HAIR, RED, BLUE, BG, ACC = '#111418', '#4a5159', '#666e77', '#dde0e3', '#c2491a', '#226ac2', '#f3f4f5', '#eb6834'
DOT = {'spd': '#2a78d6', 'red': '#eb6834', 'stp': '#1baf7a', 'trk': '#52514e', 'unv': '#c99a06'}
SANS = "-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif"
MONO = "'SF Mono',Menlo,Consolas,monospace"


def usd(v): return f'${v / 1e6:.1f}M' if v >= 999_500 else f'${round(v / 1e3)}k'   # 999,600 reads $1.0M, never $1000k
def mname(ym, full=True): return dt.date(int(ym[:4]), int(ym[5:]), 1).strftime('%B %Y' if full else '%B')
def cap(s): return s[:1].upper() + s[1:]
def pct(a, b):
    if not b: return ''
    p = round(100 * (a - b) / b)
    return '±0%' if p == 0 else f'{"+" if p > 0 else "−"}{abs(p)}%'
def ordinal(n): return ORD.get(n, f'{n}th')


def build(recs, cor, months, fetched, site, docs, data, slugof):
    cur = months[-1]
    snap = {c['id']: [c['x'], c['y'], c['s'], str(c['ward']), c['loc'], c['t']] for c in recs}
    path = data / 'letter_state.json'
    if path.exists(): state = json.load(open(path))
    else:   # first run: as if this data month arrived on the 12th of the following month
        nxt = dt.date(int(cur[:4]) + (cur[5:] == '12'), int(cur[5:]) % 12 + 1, 12)
        state = dict(month=cur, rolled=nxt.isoformat(), cams=snap, prev=None)
    if state['month'] != cur:   # new data month: the snapshot and credits of the issue just sent become the baseline
        state = dict(month=cur, rolled=fetched.isoformat(), cams=snap,
                     prev=dict(month=state['month'], rolled=state['rolled'], cams=state['cams']))
    # state['cams'] stays as taken when this data month arrived (the issue subscribers received). Re-running the build in
    # the same month must not overwrite it: camera changes made after the issue went out would then join next month's
    # baseline and never be reported (Nov 2026: 3 new, 7 removed, 1 status change between 15 Nov and 16 Dec were lost).
    state.pop('credited', None)
    path.write_text(json.dumps(state, separators=(',', ':')) + '\n')
    prev = state['prev']
    # credits: corrections added after the previous data month arrived and up to this one's arrival; a fix made after
    # that waits for next month's issue, so nobody is thanked twice
    since, until = (prev['rolled'] if prev else ''), state['rolled']

    site_url = site['site_url'].rstrip('/') + '/'
    url = lambda cid: f'{site_url}c/{cid.replace(" ", "").lower()}/'
    real = [c for c in recs if c['s'] != 'unv']
    last, before = mname(cur), mname(months[-2], False)
    tot = {w: sum(c['m'][-1] for c in real if str(c['ward']) == w) for w in WARDS}
    order = sorted(WARDS, key=lambda w: -tot[w])

    # what changed, per ward: (tag, location, type)
    news = {w: [] for w in WARDS}
    credited = {o.camera_id for o in cor.itertuples() if since < (o.added or '') <= until}
    if prev:
        old = prev['cams']
        gone_unv = [(v[0], v[1]) for k, v in old.items() if k not in snap and v[2] == 'unv']   # reports dropped once DDOT lists them
        near_report = lambda x, y: any(math.hypot(x - a, y - b) * 1609.344 / 100 < 150 for a, b in gone_unv)
        for cid, (x, y, s, w, loc, t) in snap.items():
            if cid in credited and cid not in old: continue   # shown under "Fixed thanks to readers"
            if cid not in old:
                tg = 'Reported' if s == 'unv' else 'Confirmed' if near_report(x, y) else 'New'
                news[w].append((tg, loc, 'unv' if s == 'unv' else t, cid)); continue
            ox, oy, os_ = old[cid][:3]
            if os_ != s and s == 'live': news[w].append(('Now ticketing', loc, t, cid))
            elif os_ != s and s == 'warn': news[w].append(('Warning period', loc, t, cid))
            elif os_ == 'unv' and s != 'unv': news[w].append(('Confirmed', loc, t, cid))
            if cid not in credited and math.hypot(x - ox, y - oy) * 1609.344 / 100 > 50: news[w].append(('Moved', loc, t, cid))
        for cid, (x, y, s, w, loc, t) in old.items():
            if cid not in snap and s != 'unv': news[w].append(('Removed', loc, t, None))
    by_id = {c['id']: c for c in recs}
    thanks = [(by_id[o.camera_id], {'move': 'moved', 'include': 'added', 'report': 'reported', 'label': 'relabelled'}.get(o.action, 'fixed'), o.credit.strip() or 'a visitor')
              for o in cor.itertuples() if o.camera_id in credited and o.camera_id in by_id]
    # one line per spot: the same fix on both directions of a street reads "both directions"
    merged, seen = [], {}
    for c, how, who in thanks:
        base = c['loc'].rsplit(', ', 1)[0] if c['loc'].endswith('bound') else c['loc']
        k = (base, how, who)
        if k in seen: merged[seen[k]] = (dict(merged[seen[k]][0], loc=f'{base}, both directions'), how, who)
        else: seen[k] = len(merged); merged.append((c, how, who))
    thanks = merged


    city, city_b = sum(tot.values()), sum(c['m'][-2] for c in real)
    city_usd = sum(c['m'][-1] * FL[c['t']] for c in real)
    paid = site.get('newsletter_url')   # paid email: the $1.99 supporter line gives way to the subscription
    monthly, manage = (None if paid else site.get('supporter_url')), site.get('supporter_manage')
    # $0.99-a-month map supporter: shown in the coffee box once site.json has its Stripe link (map_monthly_url). It funds
    # the free map, so the line is true for every reader, paying email subscribers included.
    mm, mm_price = site.get('map_monthly_url'), site.get('map_monthly_price', '$0.99')
    mm_note = ''
    if mm:
        year = round(12 * float(mm_price.lstrip('$')), 2); k = int(100 // year)   # years of it one $100 speed-camera ticket pays for
        words = {1: 'one', 2: 'two', 3: 'three', 4: 'four', 5: 'five', 6: 'six', 7: 'seven', 8: 'eight', 9: 'nine', 10: 'ten'}
        mm_note = f'A year costs ${year:.2f}' + (f': one $100 speed-camera ticket would pay for {words.get(k, k)}' if k >= 2 else '') + '. Cancel anytime.'
    sp = data / 'supporters.csv'   # monthly supporters who typed a name for the thanks line (first name + initial)
    backers = [l.split(',')[0].strip() for l in sp.read_text().splitlines()[1:] if l.strip()] if sp.exists() else []

    # building blocks, inline-styled for mail clients
    lab = lambda t, top=26: f'<div style="margin:{top}px 0 8px;font:600 11px/1 {SANS};letter-spacing:.09em;text-transform:uppercase;color:{MUTED}">{t}</div>'
    dot = lambda t: f'<span style="display:inline-block;width:10px;height:10px;border-radius:50%;background:{DOT[t]}"></span>'
    tag = lambda t: (f'<span style="display:inline-block;padding:2px 6px 1px;border:1px solid {HAIR};border-radius:3px;font:600 10px/1.4 {MONO};'
                     f'letter-spacing:.06em;text-transform:uppercase;color:{INK2};white-space:nowrap">{t}</span>')
    link = lambda cid, loc: f'<a href="{url(cid)}" style="color:{INK};text-decoration:none;font-weight:600">{E(loc)}</a>'
    def rows(items):   # items: (left cell html, main html, sub text, right html)
        out = ''
        for i, (l, main, sub, r) in enumerate(items):
            bt = f'border-top:1px solid {HAIR};' if i else ''
            out += (f'<tr><td style="{bt}padding:9px 10px 9px 0;width:14px;vertical-align:top;line-height:20px">{l}</td>'
                    f'<td style="{bt}padding:8px 0;vertical-align:top;font:400 15px/1.35 {SANS};color:{INK}">{main}'
                    + (f'<div style="font-size:13px;color:{MUTED};margin-top:1px">{sub}</div>' if sub else '') + '</td>'
                    f'<td style="{bt}padding:8px 0 8px 10px;vertical-align:top;text-align:right;white-space:nowrap;font:500 14px/1.35 {MONO};color:{INK2}">{r}</td></tr>')
        return f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="border-collapse:collapse">{out}</table>'
    pills = ''.join(f'<a href="{E(a["url"])}" style="display:inline-block;margin:0 6px 6px 0;padding:8px 14px 7px;border:1.5px solid {RED};'
                    f'border-radius:999px;color:{RED};font:700 14px/1 {SANS};text-decoration:none">{E(a["label"])}</a>' for a in site.get('tip_amounts', []))

    issue = dict(id=cur, label=last, built=fetched.isoformat(), subscribe=paid or '', price=site.get('newsletter_price', ''), manage=manage or '', wards={})
    for w in WARDS:
        cs = [c for c in real if str(c['ward']) == w]
        n, nb, money = tot[w], sum(c['m'][-2] for c in cs), sum(c['m'][-1] * FL[c['t']] for c in cs)
        series = [sum(c['m'][i] for c in cs) for i in range(len(months))]
        rank = order.index(w) + 1
        top = sorted((c for c in cs if c['m'][-1]), key=lambda c: -c['m'][-1])[:3]
        newsloc = {x[1] for x in news[w]}
        heads = [c for c in cs if c['s'] == 'warn' and c['loc'] not in newsloc]
        subject = f'Last month in Ward {w}: {n:,} camera tickets'

        # header band: the map's dark hero, with a 12-month column chart (last month in the accent red)
        mx = max(series) or 1
        bars = ''.join(f'<td valign="bottom" style="padding:0 1px;height:64px"><div title="{mname(ym)}: {v:,} tickets" '
                       f'style="height:{max(2, round(60 * v / mx)) if v else 0}px;background:{ACC if i == len(series) - 1 else "#4b5259"};border-radius:3px 3px 0 0"></div></td>'
                       for i, (ym, v) in enumerate(zip(months, series)))
        ticks = ''.join(f'<td style="padding-top:5px;text-align:center;font:500 10px/1 {MONO};color:{"#ffffff" if i == len(months) - 1 else "#8a9199"}">'
                        f'{mname(ym, False)[0]}</td>' for i, ym in enumerate(months))
        stat = lambda big, small, pad='22px': (f'<td style="padding:0 {pad} 0 0;vertical-align:bottom"><div style="font:800 30px/1 {SANS};color:#ffffff;letter-spacing:-.02em">{big}</div>'
                                               f'<div style="margin-top:6px;font:600 10px/1 {MONO};letter-spacing:.09em;text-transform:uppercase;color:#9aa1a8">{small}</div></td>')
        band = (f'<div style="background:{INK};border-radius:8px;padding:20px 20px 16px;color:#ffffff">'
                f'<div style="font:600 11px/1 {MONO};letter-spacing:.12em;text-transform:uppercase;color:{ACC}">DC Traffic Cameras · Ward {w}</div>'
                f'<div style="margin:8px 0 16px;font:800 24px/1.15 {SANS};color:#ffffff">Last month in Ward {w}</div>'
                '<table role="presentation" cellpadding="0" cellspacing="0" style="border-collapse:collapse"><tr>'
                + stat(f'{n:,}', 'tickets') + stat(usd(money), 'in fines', '0' if not nb else '22px') + (stat(pct(n, nb), f'vs {before}', '0') if nb else '') + '</tr></table>'
                f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="border-collapse:collapse;margin-top:18px;table-layout:fixed">'
                f'<tr>{bars}</tr><tr>{ticks}</tr></table>'
                f'<div style="margin-top:10px;font:400 12px/1.4 {SANS};color:#9aa1a8">Tickets per month, {mname(months[0])} to {last}. '
                f'Ward {w} ranks {ordinal(rank)} of DC\'s 8 wards.</div></div>')

        parts = ['{{INTRO}}', band, lab('Busiest cameras'),
                 rows([(dot(c['t']), link(c['id'], c['loc']), f'{KINDS[c["t"]]} · ' + (E(c['hood']) if c['hood'].lower().startswith('near') else f'near {E(c["hood"])}'), f'{c["m"][-1]:,}') for c in top])]
        what = [(dot(t), link(cid, loc) if cid else f'<b>{E(loc)}</b>', None, tag(tg)) for tg, loc, t, cid in news[w]] + \
               [(dot(c['t']), link(c['id'], c['loc']), 'warning period: tickets start soon', tag('Heads-up')) for c in heads]
        if what: parts += [lab('What\'s new'), rows(what)]
        parts.append(f'<p style="margin:22px 0 0;font:400 14px/1.5 {SANS};color:{INK2}"><b style="color:{INK}">Citywide</b> &nbsp;'
                     f'<span style="font-family:{MONO}">{city:,}</span> tickets · <span style="font-family:{MONO}">{usd(city_usd)}</span> · '
                     f'<span style="font-family:{MONO}">{pct(city, city_b)}</span> vs {before}</p>')
        if thanks: parts += [lab('Fixed thanks to readers'), rows([(dot(c['t']), link(c['id'], c['loc']), f'thanks to {E(who)}', tag(how)) for c, how, who in thanks])]
        parts += [
            f'<p style="margin:14px 0 0;font:400 14px/1.5 {SANS};color:{INK2}">Missing or misplaced camera? Just reply to this email.</p>',
            f'<div style="margin:26px 0 0;padding:14px 16px 10px;border:1px solid {HAIR};border-left:3px solid {ACC};border-radius:6px">'
            f'<div style="font:600 11px/1 {MONO};letter-spacing:.12em;text-transform:uppercase;color:{RED}">Saved you a ticket?</div>'
            f'<p style="margin:8px 0 12px;font:600 15px/1.45 {SANS};color:{INK}">Please consider buying me a coffee ☕ to keep the map free and accessible to everyone.</p>{pills}'
            + (f'<p style="margin:4px 0 4px;font:400 13px/1.45 {SANS};color:{INK2}">Or <a href="{E(monthly)}" style="color:{RED}">chip in {E(site.get("supporter_label", "monthly"))}</a> to keep these emails coming. Cancel anytime.</p>' if monthly else '')
            + (f'<div style="margin:8px 0 6px;padding-top:14px;border-top:1px dashed {HAIR}">'
               f'<p style="margin:0 0 10px;font:400 15px/1.45 {SANS};color:{INK}"><b>or…</b> skip the coffee and keep the map free for everyone '
               f'for <b style="white-space:nowrap">{E(mm_price)} a month</b>.</p>'
               f'<a href="{E(mm)}" style="display:inline-block;padding:9px 16px 8px;border-radius:999px;background:{RED};color:#ffffff;'
               f'font:700 14px/1 {SANS};text-decoration:none">Keep the map free · {E(mm_price)}/month</a>'
               f'<p style="margin:8px 0 0;font:400 12.5px/1.45 {SANS};color:{MUTED}">{E(mm_note)}</p></div>' if mm else '')
            + (f'<p style="margin:6px 0 4px;font:400 13px/1.45 {SANS};color:{INK2}">Kept going by {E(", ".join(backers))}. Thank you!</p>' if backers else '')
            + '</div>',
            f'<p style="margin:24px 0 0;font:400 14px/1.5 {SANS};color:{INK}">Drive safe,<br>DC Traffic Cameras Map Team<br>'
            f'<a href="{site_url}" style="color:{BLUE}">{site_url.split("//")[1].rstrip("/")}</a></p>',
        ]
        fine = (f'Last data: {last}. DDOT publishes each month\'s ticket counts around the 10th of the next month. Dollar figures use '
                f'the lowest fine for each camera type. You get this email because you signed up for Ward {w} on the map; to switch wards, '
                + ('reply with the new ward number' if paid else 'sign up again with the new one') + f'. <a href="{{{{UNSUB}}}}" style="color:{MUTED}">Unsubscribe</a>.'
                + (f' {"Subscribers and monthly supporters" if paid and mm else "Subscribers" if paid else "Monthly supporters"} can <a href="{E(manage)}" style="color:{MUTED}">{"manage or cancel" if paid else "cancel"} anytime here</a>.' if manage else ''))
        html = (f'<div style="background:{BG};padding:20px 10px"><div style="max-width:560px;margin:0 auto;background:#ffffff;border:1px solid {HAIR};'
                f'border-radius:10px;padding:20px;font:400 15px/1.5 {SANS};color:{INK}">' + '\n'.join(parts) + '</div>'
                f'<p style="max-width:560px;margin:14px auto 0;font:400 11.5px/1.5 {SANS};color:{MUTED}">{fine}</p></div>')

        txt = ['{{INTRO}}', f'LAST MONTH IN WARD {w}', '', f'{n:,} tickets · {usd(money)} in fines' + (f' · {pct(n, nb)} vs {before}' if nb else ''),
               f'Ward {w} ranks {ordinal(rank)} of DC\'s 8 wards.', '', 'Busiest cameras:']
        txt += [f'- {c["loc"]} ({KINDS[c["t"]]}): {c["m"][-1]:,}  {url(c["id"])}' for c in top]
        if what: txt += ['', "What's new:"] + [f'- {tg}: {loc}' for tg, loc, t, cid in news[w]] + [f'- Heads-up, warning period: {c["loc"]}' for c in heads]
        txt += ['', f'Citywide: {city:,} tickets · {usd(city_usd)} · {pct(city, city_b)} vs {before}']
        if thanks: txt += ['', 'Fixed thanks to readers:'] + [f'- {c["loc"]} ({how}, thanks to {who})' for c, how, who in thanks]
        txt += ['', 'Missing or misplaced camera? Just reply to this email.', '',
                'Saved you a ticket? Please consider buying me a coffee ☕ to keep the map free and accessible to everyone:']
        txt += [f'{"Other amount" if a["label"] == "Other" else a["label"]}: {a["url"]}' for a in site.get('tip_amounts', [])]
        if monthly: txt += [f'Or chip in {site.get("supporter_label", "monthly")} to keep these emails coming (cancel anytime): {monthly}']
        if mm: txt += ['', f'Or… skip the coffee and keep the map free for everyone for {mm_price} a month. {mm_note}', mm]
        if backers: txt += [f'Kept going by {", ".join(backers)}. Thank you!']
        txt += ['', 'Drive safe,', 'DC Traffic Cameras Map Team', site_url, '', '--',
                f'Last data: {last}. DDOT publishes each month\'s ticket counts around the 10th of the next month. Dollar figures use the lowest '
                f'fine for each camera type. You signed up for Ward {w} on the map; to switch wards, ' + ('reply with the new ward number' if paid else 'sign up again')
                + '. To unsubscribe, reply with the word unsubscribe.'
                + (f' {"Subscribers and monthly supporters can manage or cancel" if paid and mm else "Subscribers can manage or cancel" if paid else "Monthly supporters can cancel"} anytime: {manage}' if manage else '')]
        issue['wards'][w] = dict(subject=subject, html=html, text='\n'.join(txt))
    out = docs / 'letter'; out.mkdir(exist_ok=True)
    (out / 'latest.json').write_text(json.dumps(issue, ensure_ascii=False, separators=(',', ':')))
    return issue, {w: len(news[w]) for w in WARDS}, len(thanks)
