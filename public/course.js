/*
 리코스의 핵심 규칙 (화면 코드와 분리되어 있어 따로 시험한다).
  1) 일정: 목표일까지의 복습 날짜를 만들고, 상태를 계산하고, 놓치면 다시 짠다.
  2) 자료 제공: 회차와 지난 결과에 따라 그날 풀 문제와 다시 볼 원문을 고른다.
 날짜는 'YYYY-MM-DD' 문자열이고, 모든 함수는 입력을 바꾸지 않는다.
*/
(function () {
    var BASE_POINTS = [0.07, 0.2, 0.43];   // 남은 기간에서의 위치 (자체 설계값)
    var LATE_POINT = 0.7;                  // 뒤쪽이 너무 비면 추가하는 위치
    var MAX_LAST_GAP = 10;                 // 최종 복습 앞의 빈 기간이 이 날수를 넘으면 추가
    var SESSION_LIMIT = 10;                // 단원 복습(작은 복습)의 문제 수. 빈칸·O/X·서술형을 섞어 한 회차 10문제
    var NEW_LIMIT = 10;                    // 한 회차에 새로 내는 문제의 최대 수
    var REVIEW_ROOM = 4;                   // 새 문제가 많아도 틀린 문제에 남겨 두는 자리
    var FINAL_LIMIT = 10;                  // 단원 복습의 마지막 회차 문제 수
    var MOCK_LIMIT = 20;                   // 과목 전체 복습(모의고사)의 문제 수
    var DAILY_BUDGET = 50;                 // 하루에 풀 문제의 대략적인 상한. 단원이 4개를 넘게 겹치는 날에만 적용한다
    var DAILY_FREE_UNITS = 4;              // 오늘 복습할 단원이 이 수 이하면 단원마다 원래 분량(10문제)을 낸다
    var MIN_PER_UNIT = 6;                  // 겹치는 날에도 단원마다 이만큼은 낸다 (그래서 단원이 아주 많으면 예산을 넘는다)

    function dayNum(s) { var p = s.split('-'); return Math.round(Date.UTC(+p[0], +p[1] - 1, +p[2]) / 86400000); }
    function dateOf(n) { return new Date(n * 86400000).toISOString().slice(0, 10); }
    function addDays(s, n) { return dateOf(dayNum(s) + n); }
    function daysBetween(a, b) { return dayNum(b) - dayNum(a); }

    // 시작일부터 목표일까지 D일일 때 복습하는 날(시작일에서 며칠 뒤인지). 마지막은 목표일 전날.
    function offsets(D) {
        var out = [];
        function add(d) { if (d >= 1 && d <= D - 1 && out.indexOf(d) < 0) out.push(d); }
        BASE_POINTS.forEach(function (f) { add(Math.max(1, Math.round(D * f))); });
        var third = Math.max(1, Math.round(D * BASE_POINTS[2]));
        if (D - 1 - third > MAX_LAST_GAP) add(Math.round(D * LATE_POINT));
        add(D - 1);
        return out.sort(function (a, b) { return a - b; });
    }

    /*
     복습 날짜 분산. 위의 규칙으로 정한 날짜를 기준으로 삼되, 이미 잡힌 복습이 적은 날로 조금 옮긴다.
     (복습 간격 연구는 "이 날짜가 최적"이라고 말하지 않는다. 같은 날에 몰리는 부담이 더 큰 문제다.
      단원을 하루에 몰아 등록해도 복습이 모두 같은 날로 잡히지 않게 한다)
      - 첫 복습은 공부한 다음 날부터 2일 뒤까지 중에서 고른다. 같은 날에 등록한 단원이 많으면 1~3일째로 나뉜다.
      - 가운데 복습은 기준에서 앞뒤 2일 안에서, 순서가 뒤바뀌지 않게 옮긴다.
      - 마지막 복습은 시험 4일 전부터 전날까지 중에서 고른다.
      - load: { 날짜: 그날 이미 잡힌 복습 수 }. 없거나 비어 있으면 기준 날짜 그대로다. 같으면 기준에 가까운 쪽, 그다음은 이른 쪽을 고른다.
      - keep: 앞에서 옮기지 않을 개수(다시 짜기에서 "오늘 바로 시작"하는 회차).
      - 기간이 6일보다 짧으면 옮기지 않는다.
    */
    var SPREAD_FIRST = 2, SPREAD_MIDDLE = 2, SPREAD_FINAL = 4, SPREAD_MIN_DAYS = 6;
    function spread(days, start, D, load, keep) {
        if (!load || D < SPREAD_MIN_DAYS || days.length <= keep) return days.slice();
        var out = days.slice();
        for (var i = keep; i < days.length; i++) {
            var last = i === days.length - 1;
            var ideal = days[i];
            var before = i ? out[i - 1] : 0;
            var lo, hi;
            if (last) { lo = Math.max(D - SPREAD_FINAL, before + 1); hi = D - 1; }
            else if (i === 0) { lo = ideal; hi = Math.min(ideal + SPREAD_FIRST, days[i + 1] - 1, D - 2); }
            else { lo = Math.max(ideal - SPREAD_MIDDLE, before + 1); hi = Math.min(ideal + SPREAD_MIDDLE, days[i + 1] - 1, D - 2); }
            if (lo > hi) { out[i] = ideal; continue; }
            var best = null;
            for (var d = lo; d <= hi; d++) {
                var weight = load[addDays(start, d)] || 0;
                var distance = Math.abs(d - ideal);
                if (!best || weight < best.weight || (weight === best.weight && distance < best.distance)) best = { day: d, weight: weight, distance: distance };
            }
            out[i] = best.day;
        }
        return out;
    }

    // 끝내지 않은 복습을 날짜별로 센다 (from 이후의 날짜만). 새 단원의 날짜를 정할 때 load에 더해 간다
    function addLoad(load, plan, from) {
        plan.forEach(function (r) {
            if (!r.doneOn && (!from || r.date >= from)) load[r.date] = (load[r.date] || 0) + 1;
        });
        return load;
    }

    function createPlan(start, exam, load) {
        var D = daysBetween(start, exam);
        return spread(offsets(D), start, D, load, 0).map(function (d, i) {
            return { id: 'r' + (i + 1), date: addDays(start, d), doneOn: null, result: null };
        });
    }

    /*
     오늘 기준 상태.
      state: done | today(오늘 예정) | missed(지났는데 안 함) | upcoming
      current: 지금 해야 하는 회차. 지난 회차가 여러 개면 가장 최근 것 하나만 (더 뒤의 회차를 끝냈으면 없음)
      kind: due | done_today | waiting | complete(모든 회차를 마침) | finished(목표일이 지남)
    */
    function stateOf(plan, exam, today) {
        var examIn = daysBetween(today, exam);
        var items = plan.map(function (r, i) {
            var state = r.doneOn ? 'done' : (r.date < today ? 'missed' : (r.date === today ? 'today' : 'upcoming'));
            return { id: r.id, date: r.date, doneOn: r.doneOn, result: r.result, index: i, state: state, final: i === plan.length - 1 };
        });
        var current = null, next = null;
        items.forEach(function (r) {
            if (r.date <= today) current = r.doneOn ? null : r;
            else if (!next && !r.doneOn) next = r;
        });
        var missed = items.filter(function (r) { return r.state === 'missed'; }).length;
        var kind;
        if (examIn < 0) { kind = 'finished'; current = null; next = null; }
        else if (current) kind = 'due';
        else if (items.some(function (r) { return r.doneOn === today; })) kind = 'done_today';
        else if (next) kind = 'waiting';
        else kind = 'complete';
        return { examIn: examIn, items: items, current: current, next: next, missed: missed, kind: kind, canReplan: missed > 0 && examIn >= 0 };
    }

    function complete(plan, id, today, result) {
        return plan.map(function (r) {
            return r.id === id && !r.doneOn ? { id: r.id, date: r.date, doneOn: today, result: result || null } : r;
        });
    }

    /*
     놓친 일정 다시 짜기.
      - 끝낸 회차와 그 결과는 그대로 둔다.
      - 남은 회차 수를 넘기지 않는다.
      - 오늘 이미 복습하지 않았다면 첫 회차를 오늘로 잡는다 (밀린 것을 바로 시작).
      - 남은 기간이 2일 이상이면 마지막 회차는 목표일 전날이다.
    */
    function replan(plan, exam, today, load) {
        var done = plan.filter(function (r) { return r.doneOn; });
        var left = plan.length - done.length;
        var rest = daysBetween(today, exam);
        if (!left || rest < 0) return plan.slice();
        var studiedToday = done.some(function (r) { return r.doneOn === today; });
        var days = (studiedToday ? [] : [0]).concat(offsets(rest));
        if (days.length > left) {
            days = left === 1 ? [days[0]] : days.slice(0, left - 1).concat(days[days.length - 1]);
        }
        days = spread(days, today, rest, load, studiedToday ? 0 : 1);
        var used = {};
        done.forEach(function (r) { used[r.id] = true; });
        var n = 0;
        var fresh = days.map(function (d) {
            do { n++; } while (used['r' + n]);
            return { id: 'r' + n, date: addDays(today, d), doneOn: null, result: null };
        });
        return done.concat(fresh).sort(function (a, b) { return a.date < b.date ? -1 : a.date > b.date ? 1 : 0; });
    }

    /*
     목표일을 바꿨을 때의 일정.
      - 끝낸 회차와 결과는 둔다 (백업 형식의 회차 수 한도 때문에 최근 5개까지).
      - 남은 날짜는 오늘부터 새 목표일까지를 새로 나눈다. 공부한 적 없는 자료에 오늘 복습을 억지로 넣지 않는다.
      - 끝낸 회차를 합쳐 MAX_ROUNDS를 넘지 않게 하되, 적어도 한 번(목표일 전날)은 남긴다.
    */
    var MAX_ROUNDS = 5;
    function reschedule(plan, exam, today, load) {
        var done = plan.filter(function (r) { return r.doneOn; }).slice(-MAX_ROUNDS);
        var days = offsets(daysBetween(today, exam));
        var room = Math.max(1, MAX_ROUNDS - done.length);
        if (days.length > room) days = (room === 1 ? [] : days.slice(0, room - 1)).concat(days[days.length - 1]);
        days = spread(days, today, daysBetween(today, exam), load, 0);
        var used = {};
        done.forEach(function (r) { used[r.id] = true; });
        var n = 0;
        var fresh = days.map(function (d) {
            do { n++; } while (used['r' + n]);
            return { id: 'r' + n, date: addDays(today, d), doneOn: null, result: null };
        });
        return done.concat(fresh).sort(function (a, b) { return a.date < b.date ? -1 : a.date > b.date ? 1 : 0; });
    }

    /*
     어려운 단원의 재복습: 남은 기간을 더 촘촘하게 다시 나눈다.
      - 끝낸 회차와 결과는 그대로 둔다 (백업 형식의 회차 수 한도 때문에 전체 10회까지, 끝낸 회차는 최근 5개).
      - 오늘부터 1·2·4·7·11·16·22일 뒤를 기준으로 하고, 마지막은 목표일 전날이다. 목표일 3일 전부터는 쓸 수 있다.
      - 같은 날에 몰리지 않게 load가 있으면 spread로 조금 옮긴다.
    */
    var DENSE_POINTS = [1, 2, 4, 7, 11, 16, 22], TOTAL_LIMIT = 10, MIN_DENSE_DAYS = 3;
    function denseOffsets(rest) {
        var out = DENSE_POINTS.filter(function (d) { return d <= rest - 2; });
        out.push(rest - 1);
        return out;
    }
    function intensify(plan, exam, today, load) {
        var rest = daysBetween(today, exam);
        if (rest < MIN_DENSE_DAYS) return plan.slice();
        var done = plan.filter(function (r) { return r.doneOn; }).slice(-MAX_ROUNDS);
        var days = denseOffsets(rest);
        var room = Math.max(1, TOTAL_LIMIT - done.length);
        if (days.length > room) days = (room === 1 ? [] : days.slice(0, room - 1)).concat(days[days.length - 1]);
        days = spread(days, today, rest, load, 0);
        var used = {};
        done.forEach(function (r) { used[r.id] = true; });
        var n = 0;
        var fresh = days.map(function (d) {
            do { n++; } while (used['r' + n]);
            return { id: 'r' + n, date: addDays(today, d), doneOn: null, result: null };
        });
        return done.concat(fresh).sort(function (a, b) { return a.date < b.date ? -1 : a.date > b.date ? 1 : 0; });
    }

    /*
     달력에 그릴 날짜 범위: { start: 일요일 날짜, length: 칸 수 }.
     지난 일정이 있으면 최대 2주 전까지, 앞으로는 마지막 일정이 있는 주까지(적어도 4주) 보여 준다.
    */
    var CALENDAR_BACK = 14, CALENDAR_MIN_WEEKS = 4, CALENDAR_MAX_WEEKS = 10;
    function weekday(date) {
        var p = date.split('-');
        return new Date(Date.UTC(+p[0], +p[1] - 1, +p[2])).getUTCDay();
    }
    function calendarRange(dates, today) {
        var first = today, last = today;
        var limit = addDays(today, -CALENDAR_BACK);
        dates.forEach(function (d) {
            if (d < first && d >= limit) first = d;
            if (d > last) last = d;
        });
        var start = addDays(first, -weekday(first));
        var weeks = Math.floor(daysBetween(start, last) / 7) + 1;
        weeks = Math.max(CALENDAR_MIN_WEEKS, Math.min(CALENDAR_MAX_WEEKS, weeks));
        return { start: start, length: weeks * 7 };
    }

    /*
     큰 자료(강의 PPT 100장 등)는 한 번에 만들 수도, 20문제로 다룰 수도 없다. 줄이 바뀌는 곳을 기준으로
     target 글자 안팎의 묶음으로 나눈다. 어느 묶음도 max(서버가 한 번에 받는 글자 수)를 넘지 않고, 글자를 버리지 않는다.
     끝에 아주 짧은 조각이 남으면 앞 묶음에 붙인다.
    */
    var PART_TARGET = 4500, PART_MAX = 12000;
    function splitParts(text, target, max) {
        target = target || PART_TARGET;
        max = max || PART_MAX;
        // 묶음 수를 먼저 정하고 크기를 고르게 나눈다. 단원마다 분량이 비슷해야 문제 수와 복습 일정이 한쪽으로 쏠리지 않는다
        // (예: 36쪽을 8,000자 + 1,600자로 나누면 앞 단원은 32쪽을 문제 20개로, 뒤 단원은 4쪽을 문제 20개로 다룬다)
        var total = String(text || '').replace(/^\s+|\s+$/g, '').length;
        var count = Math.max(1, Math.round(total / target), Math.ceil(total / max));
        var even = Math.ceil(total / count * 1.08);
        target = count > 1 ? Math.min(max, even) : max;
        // PDF에서 불러온 글은 쪽 구분이 있다. 쪽 하나는 한 덩어리로 두고, 너무 긴 쪽만 줄 단위로 푼다
        var units = [];
        String(text || '').split(/\n(?=\[\d{1,4}쪽\]\n)/).forEach(function (block) {
            if (/^\[\d{1,4}쪽\]\n/.test(block) && block.length <= target) units.push(block);
            else units.push.apply(units, block.split('\n'));
        });
        var lines = [];
        units.forEach(function (line) {
            // 줄바꿈 없이 아주 긴 줄은 문장 끝(없으면 빈칸)에서 자른다
            while (line.length > target) {
                var head = line.slice(0, target);
                var at = Math.max(head.lastIndexOf('. ') + 1, head.lastIndexOf('다. ') + 2);
                if (at < target * 0.5) at = head.lastIndexOf(' ');
                if (at < target * 0.5) at = target;
                lines.push(line.slice(0, at));
                line = line.slice(at).replace(/^\s+/, '');
            }
            lines.push(line);
        });
        // 줄(쪽)의 가운데 위치로 어느 묶음에 들어갈지 정한다. 앞에서부터 채우면 마지막에 짧은 조각이 남는다
        var parts = [], size = total / count, before = 0;
        lines.forEach(function (line) {
            var at = Math.min(count - 1, Math.floor((before + line.length / 2) / size));
            while (parts.length <= at) parts.push('');
            parts[at] += (parts[at] ? '\n' : '') + line;
            before += line.length + 1;
        });
        parts = parts.filter(Boolean);
        if (parts.length > 1) {
            var last = parts[parts.length - 1], prev = parts[parts.length - 2];
            if (last.length < target * 0.4 && prev.length + 1 + last.length <= max) parts.splice(parts.length - 2, 2, prev + '\n' + last);
        }
        return parts.map(function (p) { return p.trim(); }).filter(Boolean);
    }

    function roundName(item) { return item.mock ? '전체 복습' : (item.index + 1) + '차 복습'; }

    /*
     한 과목의 일정: 단원 복습(작은 복습)과 과목 전체 복습(큰 복습)이 번갈아 이어진다.
      작게 작게 → 전체 → 작게 → 전체 (마지막은 목표일 전날의 전체 복습)
      - 시작일(과목에 첫 단원을 넣은 날)부터 목표일까지가 5일 미만이면 전체 복습 없이 단원 복습만 한다.
      - 전체 복습: 기간의 절반쯤에 한 번 (20일 이상이면 50%와 78%에서 두 번), 마지막은 목표일 전날이다.
      - 단원 복습: 전체 복습 사이사이에 놓는다. 처음 구간은 간격이 점점 벌어지게 (최대 3번),
        그다음 구간은 4일에 한 번 꼴로 (최대 2번), 마지막 전체 복습 바로 앞 구간은 5일 넘게 비었을 때만 한 번.
      - 날짜는 시작일과 목표일로만 정해서, 단원을 더 넣어도 바뀌지 않는다.
    */
    function bigDays(D) {
        if (D < 5) return [];
        var days = [];
        (D >= 20 ? [0.5, 0.78] : [0.5]).forEach(function (f) {
            var d = Math.round(D * f);
            if (d >= 3 && d <= D - 3 && days.indexOf(d) < 0) days.push(d);
        });
        days.push(D - 1);
        return days.sort(function (a, b) { return a - b; });
    }
    var FIRST_SPOTS = { 1: [0.35], 2: [0.2, 0.6], 3: [0.14, 0.43, 0.72] };
    function smallDays(D, bigs) {
        var anchors = [0].concat(bigs), out = [];
        for (var i = 0; i < bigs.length; i++) {
            var a = anchors[i], b = anchors[i + 1], L = b - a, last = i === bigs.length - 1;
            var n = i === 0 ? Math.max(1, Math.min(3, Math.round(L / 2.5))) : Math.min(last ? 1 : 2, Math.round(L / 4));
            if (i && last && L < 5) n = 0;
            n = Math.min(n, L - 1);
            if (n < 1) continue;
            for (var k = 1; k <= n; k++) {
                var f = i === 0 ? FIRST_SPOTS[n][k - 1] : k / (n + 1);
                var d = Math.max(a + 1, Math.min(b - 1, a + Math.round(f * L)));
                if (out.indexOf(d) < 0) out.push(d);
            }
        }
        return out.sort(function (a, b) { return a - b; });
    }
    function layout(start, exam) {
        var D = daysBetween(start, exam);
        var bigs = bigDays(D);
        if (!bigs.length) return { big: [], small: offsets(D).map(function (d) { return addDays(start, d); }) };
        return {
            big: bigs.map(function (d) { return addDays(start, d); }),
            small: smallDays(D, bigs).map(function (d) { return addDays(start, d); })
        };
    }
    function mockDates(start, exam) { return layout(start, exam).big; }

    /*
     단원의 남은 복습을 과목 일정(layout)에 맞춘다. 끝낸 회차와 지나간(놓친) 회차는 그대로 둔다.
      - 오늘 이후의 단원 복습 날짜는 layout의 작은 복습 날짜로 바꾼다 (전체 복습이 없는 짧은 기간이면 그대로).
      - 새로 넣은 단원은 첫 복습이 3일 넘게 늦지 않게 내일을 앞에 붙인다.
      - 다시 짜기에서 오늘 바로 시작하는 회차는 오늘로 둔다.
      - load가 있으면 같은 날 몰리지 않게 앞뒤 하루까지만 옮긴다 (전체 복습 날과 앞뒤 회차는 피한다).
    */
    function fitPlan(plan, exam, start, today, load) {
        var lay = layout(start, exam);
        if (!lay.big.length) return plan;
        var keep = plan.filter(function (r) { return r.doneOn || r.date < today; });
        var movable = plan.filter(function (r) { return !r.doneOn && r.date >= today; });
        if (!movable.length) return plan;
        var days = lay.small.filter(function (d) { return d >= today; });
        if (movable[0].date === today && days[0] !== today && lay.big.indexOf(today) < 0) days.unshift(today);
        else if (!keep.length && days.length && daysBetween(today, days[0]) > 3 && lay.big.indexOf(addDays(today, 1)) < 0) days.unshift(addDays(today, 1));
        if (!days.length) return plan;
        days = days.slice(0, Math.max(1, 10 - keep.length));
        if (load) {
            for (var i = 0; i < days.length; i++) {
                if (days[i] === today || (i === 0 && days[i] === addDays(today, 1) && !keep.length)) continue;
                var lo = Math.max(addDays(days[i], -1), i ? addDays(days[i - 1], 1) : today);
                var hi = i < days.length - 1 ? addDays(days[i + 1], -1) : addDays(days[i], 1);
                var best = days[i];
                [addDays(days[i], -1), days[i], addDays(days[i], 1)].forEach(function (c) {
                    if (c < lo || c > hi || c < today || c >= exam || lay.big.indexOf(c) >= 0) return;
                    if ((load[c] || 0) < (load[best] || 0)) best = c;
                });
                days[i] = best;
            }
        }
        var used = {};
        plan.forEach(function (r) { used[r.id] = true; });
        var n = 0;
        var fresh = days.map(function (d) {
            do { n++; } while (used['r' + n]);
            used['r' + n] = true;
            return { id: 'r' + n, date: d, doneOn: null, result: null };
        });
        return keep.concat(fresh).sort(function (a, b) { return a.date < b.date ? -1 : a.date > b.date ? 1 : 0; });
    }

    // ---------- 자료 제공 ----------
    function questionKey(q) {
        // 서술형은 정답 낱말이 없어 질문으로 구분한다
        if (q.kind === 'essay') return 'essay|' + String(q.text).slice(0, 150);
        if (q.kind === 'judge') return 'judge|' + String(q.text).slice(0, 150);
        if (q.kind === 'calc') return 'calc|' + String(q.text).slice(0, 150);
        return q.answer + '|' + String(q.sentence).slice(0, 80);
    }

    /*
     그 회차에 낼 문제.
      - 순서: 지난번에 틀린 문제 -> 새 문제 -> 푼 지 오래된 문제 (유형은 따로 고르지 않고 섞어서 한 번에 10문제)
      - 새 문제는 남은 학습 회차(최종 제외, 이번 회차 포함)에 나눠, 최종 복습 전에 한 번씩 만나게 한다.
        단, 한 회차에 새 문제는 NEW_LIMIT개까지라 회차가 적고 자료가 많으면 남을 수 있다.
      - 최종 복습은 많이 틀린 문제를 앞에 두고, 남은 새 문제, 그 밖의 문제 순이다.
      - chance(기록) 함수를 주면(ts-fsrs, recall.js) 틀린 문제와 풀어 본 문제 안에서는
        "기억하고 있을 가능성"이 낮은 것부터 낸다. 값을 알 수 없으면 위의 순서를 쓴다.
    */
    /*
     오늘 복습할 단원이 많은 날(시험 전날에 최종 복습이 몰리는 경우 등)의 단원당 문제 수 상한. 0이면 상한 없음.
     4개 이하면 단원마다 원래 분량이고, 5개부터는 하루 약 80문제가 되도록 나눈다(단원당 8문제 미만으로는 줄이지 않는다).
     줄일 때는 틀린 문제와 잊었을 가능성이 높은 문제부터 내고, 못 낸 문제는 다음 복습에 나온다.
    */
    function dailyCap(dueUnits) {
        if (dueUnits <= DAILY_FREE_UNITS) return 0;
        return Math.max(MIN_PER_UNIT, Math.floor(DAILY_BUDGET / dueUnits));
    }

    /*
     빈칸, O/X, 서술형을 한 줄로 섞는다. 유형마다 원래 순서는 지키고, 개수에 맞춰 고르게 흩어 놓는다
     (예: 빈칸 6, O/X 2, 서술형 2면 빈칸 사이사이에 O/X와 서술형이 끼어든다).
    */
    function kindOf(q) {
        return q.kind === 'judge' || q.kind === 'essay' || q.kind === 'calc' ? q.kind : 'blank';
    }
    function mixKinds(quiz) {
        var groups = {}, names = [];
        quiz.forEach(function (q) {
            var k = kindOf(q);
            if (!groups[k]) { groups[k] = []; names.push(k); }
            groups[k].push(q);
        });
        if (names.length < 2) return quiz.slice();
        var slots = [];
        names.forEach(function (k, g) {
            var list = groups[k];
            list.forEach(function (q, i) { slots.push({ q: q, at: (i + 0.5) / list.length, g: g }); });
        });
        slots.sort(function (a, b) { return a.at - b.at || a.g - b.g; });
        return slots.map(function (s) { return s.q; });
    }

    function pickQuestions(quiz, memory, isFinal, learnRounds, chance, cap, finalLimit) {
        memory = memory || {};
        var wrong = [], fresh = [], seen = [];
        mixKinds(quiz).forEach(function (q, order) {
            var m = memory[questionKey(q)];
            var p = m && chance ? chance(m) : null;
            var x = { q: q, order: order, last: m ? m.last : 0, misses: m ? m.misses : 0, chance: typeof p === 'number' ? p : null };
            (!m ? fresh : (m.wrong ? wrong : seen)).push(x);
        });
        function oldest(a, b) { return a.last - b.last || b.misses - a.misses || a.order - b.order; }
        function hardest(a, b) { return b.misses - a.misses || oldest(a, b); }
        function weakest(fallback) {
            return function (a, b) {
                if (a.chance !== null && b.chance !== null && a.chance !== b.chance) return a.chance - b.chance;
                return fallback(a, b);
            };
        }
        wrong.sort(weakest(isFinal ? hardest : oldest));
        seen.sort(weakest(isFinal ? hardest : oldest));
        var out;
        if (isFinal) {
            out = wrong.concat(fresh, seen).slice(0, finalLimit || FINAL_LIMIT);
        } else {
            var share = Math.ceil(fresh.length / Math.max(1, learnRounds || 1));
            var newCount = Math.min(NEW_LIMIT, Math.max(Math.min(SESSION_LIMIT, fresh.length), share));
            // 한 회차는 SESSION_LIMIT개를 넘기지 않는다. 틀린 문제가 있으면 REVIEW_ROOM개 자리는 남긴다
            newCount = Math.min(newCount, SESSION_LIMIT - Math.min(wrong.length, REVIEW_ROOM));
            out = wrong.slice(0, SESSION_LIMIT - newCount).concat(fresh.slice(0, newCount));
            out = out.concat(seen.slice(0, Math.max(0, SESSION_LIMIT - out.length)));
        }
        if (cap && out.length > cap) out = out.slice(0, cap);
        return out.map(function (x) { return x.q; });
    }

    // 이번 회차를 포함해 남은 학습 회차 수 (최종 복습 제외)
    function learnRoundsLeft(plan, index) {
        return plan.filter(function (r, i) { return i >= index && i < plan.length - 1 && !r.doneOn; }).length;
    }

    function unseenOf(questions, memory) {
        return questions.filter(function (q) { return !(memory || {})[questionKey(q)]; });
    }

    // card: ts-fsrs 카드(recall.js). 없으면 이전 카드를 그대로 둔다
    function recordAnswer(memory, q, right, sessionNo, card) {
        var out = Object.assign({}, memory);
        var key = questionKey(q);
        var before = out[key] || { misses: 0 };
        out[key] = { last: sessionNo, wrong: right ? 0 : 1, misses: before.misses + (right ? 0 : 1) };
        var kept = card || before.card;
        if (kept) out[key].card = kept;
        return out;
    }

    /*
     이 앱은 이미 공부한 내용을 복습하는 데 쓴다. 모든 회차는 문제부터 풀고,
     틀린 문제의 원문만 다시 본 뒤 다시 푼다. 낼 문제가 없는 자료는 읽기만 한다.
    */
    function sessionSteps(hasQuiz) {
        return hasQuiz ? ['quiz', 'reread'] : ['read'];
    }

    /*
     틀린 빈칸 문제를 복습 정리의 어느 묶음에서 다시 볼지 고른다.
     blocks: [{ title, points, hits: { 정리 문장 번호: [그 문장에 해당하는 원문] } }] (정리의 순서대로)
     loose: 정리에 없어 원문 문장으로 보여 줄 문제
    */
    function reviewBlocks(notes, wrongQuestions) {
        var found = {}, loose = [];
        wrongQuestions.forEach(function (q) {
            if (q.kind === 'essay' || q.kind === 'calc') return;
            for (var b = 0; b < notes.length; b++) {
                var points = notes[b].points;
                for (var p = 0; p < points.length; p++) {
                    if (points[p].sources.indexOf(q.sentence) < 0) continue;
                    var block = found[b] || (found[b] = { title: notes[b].title, kind: notes[b].kind, summary: notes[b].summary, points: points, hits: {} });
                    var list = block.hits[p] || (block.hits[p] = []);
                    if (list.indexOf(q.sentence) < 0) list.push(q.sentence);
                    return;
                }
            }
            loose.push(q);
        });
        return {
            blocks: Object.keys(found).sort(function (a, b) { return a - b; }).map(function (k) { return found[k]; }),
            loose: loose
        };
    }

    // 주어진 문제들의 근거 문장. 같은 문장의 읽을거리가 있으면 함께 보여 준다.
    function reviewList(headlines, wrongQuestions) {
        var seen = {}, out = [];
        wrongQuestions.forEach(function (q) {
            if (seen[q.sentence]) return;
            seen[q.sentence] = true;
            var hit = headlines.filter(function (h) { return h.full === q.sentence; })[0];
            var item = { headline: hit ? hit.headline : '', full: q.sentence };
            if (hit && hit.extra && hit.extra.length) item.extra = hit.extra;
            out.push(item);
        });
        return out;
    }

    globalThis.Course = {
        SESSION_LIMIT: SESSION_LIMIT, FINAL_LIMIT: FINAL_LIMIT, MOCK_LIMIT: MOCK_LIMIT,
        addDays: addDays, daysBetween: daysBetween, offsets: offsets, createPlan: createPlan, addLoad: addLoad, spread: spread,
        stateOf: stateOf, complete: complete, replan: replan, reschedule: reschedule, intensify: intensify, MIN_DENSE_DAYS: MIN_DENSE_DAYS, calendarRange: calendarRange, roundName: roundName, mockDates: mockDates, layout: layout, fitPlan: fitPlan,
        questionKey: questionKey, pickQuestions: pickQuestions, dailyCap: dailyCap, learnRoundsLeft: learnRoundsLeft, unseenOf: unseenOf, recordAnswer: recordAnswer,
        sessionSteps: sessionSteps, reviewList: reviewList, reviewBlocks: reviewBlocks, splitParts: splitParts, PART_TARGET: PART_TARGET, PART_MAX: PART_MAX
    };
})();
