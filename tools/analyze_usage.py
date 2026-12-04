"""
구글 시트의 usage 탭(이용 기록)에서 지표를 계산하고 정확 이항 검정(Exact Binomial)을 한다. 시트의 summary 탭이 없어도 된다.

  python tools/analyze_usage.py --sheet-id 시트주소의_긴_글자 --p0 0.3 --days 7
  python tools/analyze_usage.py --csv usage.csv --p0 0.3

가설의 모양(예): "자료를 등록한 사람(X) 가운데 7일(Z) 안에 첫 복습을 끝낸 사람이 30%(p0)보다 많다(Y)."
 - 시트는 "링크가 있는 모든 사용자 - 뷰어"여야 한다 (공개 시트를 그대로 읽는다).
 - 시험용 기기(번호가 test- 로 시작)와 샘플 체험(report_preview)은 센다고 하지 않는다.
 - 사람은 브라우저마다 만든 무작위 번호 기준이다. 같은 사람이 기기를 바꾸면 따로 센다.
 - 기록 주소가 공개되어 있어 누구나 가짜 기록을 보낼 수 있다. 이 결과는 참고 자료다.
"""
import argparse
import csv
import io
import re
import urllib.request
from datetime import datetime, timedelta
from math import comb

# 구글 시트가 한국어로 내보내는 시각: "2026. 12. 4 오전 10:53:49"
_KOREAN_TIME = re.compile(r'(\d{4})\.\s*(\d{1,2})\.\s*(\d{1,2})\s*(오전|오후)\s*(\d{1,2}):(\d{2}):(\d{2})')


def parse_time(text):
    text = str(text or '').strip()
    found = _KOREAN_TIME.match(text)
    if found:
        year, month, day, half, hour, minute, second = found.groups()
        hour = int(hour) % 12 + (12 if half == '오후' else 0)
        return datetime(int(year), int(month), int(day), hour, int(minute), int(second))
    for fmt in ('%Y-%m-%d %H:%M:%S', '%Y-%m-%dT%H:%M:%S', '%Y-%m-%d'):
        try:
            return datetime.strptime(text[:19], fmt)
        except ValueError:
            continue
    return None


def read_rows(text):
    return [row for row in csv.DictReader(io.StringIO(text)) if row.get('user')]


def fetch_sheet(sheet_id, tab='usage'):
    url = f'https://docs.google.com/spreadsheets/d/{sheet_id}/gviz/tq?tqx=out:csv&sheet={tab}'
    with urllib.request.urlopen(url, timeout=40) as response:
        return response.read().decode('utf-8')


def analyze(rows, days=None):
    """
    X: 자료를 등록한 사람. Y: 그 가운데 (등록한 뒤 days일 안에) 복습을 끝낸 사람.
    days가 None이면 기간 제한 없이 센다.
    """
    real = [r for r in rows if not r['user'].startswith('test-')]
    visitors = {r['user'] for r in real if r['event'] == 'visit'}
    registered = {}
    for r in real:
        when = parse_time(r['time'])
        if r['event'] == 'material_added' and when and (r['user'] not in registered or when < registered[r['user']]):
            registered[r['user']] = when
    done = set()
    for r in real:
        when = parse_time(r['time'])
        start = registered.get(r['user'])
        if r['event'] == 'report_done' and when and start and when >= start:
            if days is None or when <= start + timedelta(days=days):
                done.add(r['user'])
    return {'visitors': len(visitors), 'registered': len(registered), 'done': len(done),
            'practice': len({r['user'] for r in real if r['event'] == 'practice_done'}),
            'reschedule': len({r['user'] for r in real if r['event'] == 'reschedule'}),
            'test_rows': len(rows) - len(real)}


def tail(k, n, p):
    """P(X >= k), X ~ Binomial(n, p)"""
    return sum(comb(n, i) * p ** i * (1 - p) ** (n - i) for i in range(k, n + 1))


def exact_test(k, n, p0, side='greater'):
    """정확 이항 검정의 p값. greater: p > p0, less: p < p0, two: 양쪽(작은 확률의 합)."""
    if n == 0:
        return None
    if side == 'greater':
        return tail(k, n, p0)
    if side == 'less':
        return 1 - tail(k + 1, n, p0) if k < n else 1.0
    probs = [comb(n, i) * p0 ** i * (1 - p0) ** (n - i) for i in range(n + 1)]
    return min(1.0, sum(p for p in probs if p <= probs[k] * (1 + 1e-9)))


def clopper_pearson(k, n, alpha=0.05):
    """정확 신뢰구간 (Clopper-Pearson). 이분법으로 구한다."""
    if n == 0:
        return None

    lower, upper = 0.0, 1.0
    if k > 0:
        # P(X >= k | p)가 alpha/2가 되는 p (p가 커질수록 커진다)
        low, high = 0.0, 1.0
        for _ in range(80):
            mid = (low + high) / 2
            if tail(k, n, mid) >= alpha / 2:
                high = mid
            else:
                low = mid
        lower = (low + high) / 2
    if k < n:
        # P(X <= k | p)가 alpha/2가 되는 p (p가 커질수록 작아진다)
        low, high = 0.0, 1.0
        for _ in range(80):
            mid = (low + high) / 2
            if 1 - tail(k + 1, n, mid) >= alpha / 2:
                low = mid
            else:
                high = mid
        upper = (low + high) / 2
    return lower, upper


def report(rows, p0, days, side, alpha):
    m = analyze(rows, days)
    n, k = m['registered'], m['done']
    lines = [
        '이용 기록 요약', '-' * 40,
        f"앱을 연 사람                 {m['visitors']}명",
        f"자료를 등록한 사람 (X)        {n}명",
        f"  그 가운데 첫 복습을 끝낸 사람 (Y)  {k}명" + (f" ({days}일 안)" if days else ''),
        f"연습을 한 사람               {m['practice']}명",
        f"일정을 다시 짠 사람           {m['reschedule']}명",
        f"제외한 시험 기록 줄           {m['test_rows']}줄 (번호가 test- 로 시작)",
        '',
    ]
    if n == 0:
        lines.append('자료를 등록한 사람이 아직 없어 검정을 하지 못한다.')
        return '\n'.join(lines)
    low, high = clopper_pearson(k, n, alpha)
    p_value = exact_test(k, n, p0, side)
    names = {'greater': f'p > {p0}', 'less': f'p < {p0}', 'two': f'p ≠ {p0}'}
    lines += [
        f'비율 Y/X                     {k}/{n} = {k / n:.1%}',
        f'{round((1 - alpha) * 100)}% 정확 신뢰구간 (Clopper-Pearson)  {low:.1%} ~ {high:.1%}',
        f'정확 이항 검정: H0 p = {p0}, H1 {names[side]}',
        f'  p값 = {p_value:.4f}  →  ' + (f'유의수준 {alpha}에서 H0를 기각한다' if p_value < alpha else f'유의수준 {alpha}에서 H0를 기각하지 못한다'),
    ]
    if n < 10:
        lines.append(f'주의: 표본이 {n}명으로 작아 결과가 불안정하다. 신뢰구간의 폭을 함께 본다.')
    return '\n'.join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description='usage 기록으로 지표와 정확 이항 검정을 계산한다')
    parser.add_argument('--sheet-id', help='공개 시트 주소의 /d/ 와 /edit 사이의 긴 글자')
    parser.add_argument('--csv', help='내려받은 usage 탭의 CSV 파일')
    parser.add_argument('--p0', type=float, default=0.3, help='귀무가설의 비율 (기본 0.3)')
    parser.add_argument('--days', type=int, default=None, help='등록한 뒤 며칠 안에 끝낸 것만 센다')
    parser.add_argument('--side', choices=['greater', 'less', 'two'], default='greater')
    parser.add_argument('--alpha', type=float, default=0.05)
    args = parser.parse_args(argv)
    if not args.sheet_id and not args.csv:
        parser.error('--sheet-id 또는 --csv 가 필요하다')
    text = open(args.csv, encoding='utf-8-sig').read() if args.csv else fetch_sheet(args.sheet_id)
    print(report(read_rows(text), args.p0, args.days, args.side, args.alpha))


if __name__ == '__main__':
    main()
