/*
 문제별로 "지금 기억하고 있을 가능성"을 ts-fsrs(오픈소스 간격 반복 알고리즘, MIT)로 추정한다.
 쓰임: 각 회차에서 문제를 내는 순서. 복습 "날짜"는 바꾸지 않는다 (날짜는 course.js의 목표일 규칙).
 평가: "기억났습니다" = Good, "기억나지 않았습니다" = Again. 기본 매개변수를 쓰며 개인별 최적화는 하지 않는다.
 불러오지 못하면(인터넷 없음 등) null을 돌려주고, course.js는 "푼 지 오래된 순"으로 대신 정한다.
*/
(function () {
    var SOURCE = 'https://cdn.jsdelivr.net/npm/ts-fsrs@6.0.0/+esm';
    var lib = null, scheduler = null;

    var ready = import(SOURCE).then(function (module) {
        lib = module;
        scheduler = lib.fsrs({ enable_fuzz: false });
        return true;
    }).catch(function () { return false; });

    // 날짜 'YYYY-MM-DD' -> 그날 낮 12시 (앱은 날짜 단위로 복습한다)
    function at(day) { return new Date(day + 'T12:00:00'); }

    // 저장했던 모양(날짜가 글자)을 라이브러리가 쓰는 카드로 되살린다
    function revive(stored) {
        var card = Object.assign({}, stored, { due: new Date(stored.due) });
        if (stored.last_review) card.last_review = new Date(stored.last_review);
        return card;
    }

    // 한 번 푼 결과를 반영한 카드(저장할 수 있는 모양). 라이브러리가 없으면 undefined (이전 값 유지)
    function review(stored, right, day) {
        if (!scheduler) return undefined;
        try {
            var card = stored ? revive(stored) : lib.createEmptyCard(at(day));
            var next = scheduler.next(card, at(day), right ? lib.Rating.Good : lib.Rating.Again).card;
            return JSON.parse(JSON.stringify(next));
        } catch (e) { return undefined; }
    }

    // 그날 기억하고 있을 가능성 0~1. 알 수 없으면 null
    function chance(stored, day) {
        if (!scheduler || !stored) return null;
        try {
            var value = scheduler.retrievability(revive(stored), at(day));
            return typeof value === 'number' && isFinite(value) ? value : null;
        } catch (e) { return null; }
    }

    window.Recall = { ready: ready, review: review, chance: chance };
})();
