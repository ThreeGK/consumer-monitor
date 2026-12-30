"""Update the New York Fed card delinquency history from a downloaded Household Debt and Credit Report.

Usage: python3 -I nyfed.py <converted report> <csv path>
The input is HHD_C_Report_YYYYQn.xlsx converted to markdown tables (plain markdown, or JSON with a "markdown" field).
It reads the "Page 14 Data" table (New Seriously Delinquent Balances by Loan Type, percent) and keeps the CC and AUTO
columns: the share of card and auto balances newly 90+ days delinquent, a four-quarter flow. Existing rows are kept;
new or revised quarters overwrite them. Exits non-zero, leaving the CSV untouched, if the table can't be found.
"""
import json, sys, csv, os

def parse(text):
    s = text.find('## Page 14 Data')
    if s < 0: return None
    e = text.find('## Page 15', s)
    block = text[s:e if e > 0 else None]
    header, rows = None, {}
    for line in block.split('\n'):
        if not line.startswith('|'): continue
        cells = [c.strip() for c in line.strip().strip('|').split('|')]
        if 'CC' in cells and 'AUTO' in cells: header = cells; continue
        if header and ':Q' in cells[0]:
            yy, qq = cells[0].split(':Q')
            try:
                cc = float(cells[header.index('CC')]); auto = float(cells[header.index('AUTO')])
            except (ValueError, IndexError):
                continue
            rows[f"{2000 + int(yy)}-{3 * (int(qq) - 1) + 1:02d}-01"] = (cc, auto)
    return rows if header and len(rows) > 40 else None

def main(src, dst):
    raw = open(src).read()
    try: raw = json.loads(raw).get('markdown', raw)
    except Exception: pass
    new = parse(raw)
    if not new: sys.exit('Page 14 table not found; CSV left unchanged')
    old = {}
    if os.path.exists(dst):
        for r in csv.DictReader(open(dst)): old[r['date']] = (float(r['cc_flow_90']), float(r['auto_flow_90']))
    old.update(new)
    with open(dst, 'w', newline='') as f:
        w = csv.writer(f); w.writerow(['date', 'cc_flow_90', 'auto_flow_90'])
        for k in sorted(old): w.writerow([k, *old[k]])
    last = max(new); print(f'NY Fed card flow through quarter starting {last}: {new[last][0]}% ({len(old)} quarters)')

if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2])
