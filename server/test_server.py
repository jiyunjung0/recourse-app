"""서버 시험. 실행: python -m unittest server.test_server  (AI 모델은 가짜 객체로 대신한다)"""
import contextlib
import json
import threading
import time
import unittest

from fastapi.testclient import TestClient

from server import compare, evalset, generator, meaning, nlp, providers, verify
from server import app as server_app
from server.app import create_app

MATERIAL = ('세종은 훈민정음을 창제하고 1446년에 반포하였다.\n'
            '측우기는 강우량을 정확하게 재기 위해 만든 기구이다.\n'
            '세종은 최윤덕과 김종서를 보내 4군과 6진을 개척하였다.')
S = verify.split_sentences(MATERIAL)


class Fake:
    name = 'fake-model'

    def __init__(self, *outputs):
        self.outputs = list(outputs)      # 부를 때마다 하나씩. 마지막 것은 계속 쓴다
        self.calls = []

    def complete(self, messages):
        self.calls.append(messages)
        output = self.outputs.pop(0) if len(self.outputs) > 1 else self.outputs[0]
        if isinstance(output, Exception):
            raise output
        return output


def post(client, **over):
    body = {'code': 'secret-code', 'subject': '한국사', 'type': 'fact', 'material': MATERIAL}
    body.update(over)
    return client.post('/api/generate', json=body)


def wait(client, response, timeout=20):
    """맡긴 작업이 끝날 때까지 기다려 결과를 돌려준다."""
    assert response.status_code == 202, (response.status_code, response.text)
    job = response.json()['job']
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        data = client.get(f'/api/jobs/{job}').json()
        if data['status'] == 'done':
            return data['result']
        time.sleep(0.02)
    raise AssertionError('작업이 끝나지 않음')


def course(client, **over):
    return wait(client, post(client, **over))


GOOD_OUTPUT = json.dumps({'notes': [{'title': '세종의 업적', 'points': [{'text': '세종은 1446년에 훈민정음을 반포하였다.', 'refs': [1]}]}],
                          'quizzes': [{'sentence_no': 1, 'answer': '1446'}, {'sentence_no': 1, 'answer': '장영실'}]},
                         ensure_ascii=False)


class VerifyTest(unittest.TestCase):
    def test_split(self):
        self.assertEqual(len(S), 3)

    def test_quiz_is_built_from_source(self):
        item, _ = verify.check_quiz(S, {'sentence_no': 1, 'answer': '훈민정음'})
        self.assertEqual(item['text'].replace('____', item['answer']), S[0])

    def test_particle_is_removed(self):
        item, _ = verify.check_quiz(S, {'sentence_no': 1, 'answer': '훈민정음을'})
        self.assertEqual(item['answer'], '훈민정음')

    def test_rejects(self):
        for item in [{'sentence_no': 1, 'answer': '집현전'}, {'sentence_no': 2, 'answer': '훈민정음'},
                     {'sentence_no': 9, 'answer': '세종'}, {'sentence_no': '1', 'answer': '세종'},
                     {'sentence_no': True, 'answer': '세종'}, {'sentence_no': 1, 'answer': '144'},
                     {'sentence_no': 1, 'answer': ''}]:
            self.assertIsNone(verify.check_quiz(S, item)[0], item)

    def test_headline_number(self):
        self.assertEqual(verify.check_headline(S, {'sentence_no': 1, 'headline': '훈민정음, 1443년 반포'})[1], '원문에 없는 숫자')

    def test_headline_new_name_is_rejected(self):
        self.assertEqual(verify.check_headline(S, {'sentence_no': 1, 'headline': '장영실, 훈민정음 반포'})[1], '근거 문장에 없는 이름이나 용어')

    def test_headline_mostly_new_words_is_rejected(self):
        value, reason = verify.check_headline(S, {'sentence_no': 2, 'headline': '농업 정책과 조세 제도의 기반'})
        self.assertIsNone(value, reason)

    def test_headline_few_new_words_pass_with_notice(self):
        value, reason = verify.check_headline(S, {'sentence_no': 2, 'headline': '측우기, 강우량 측정 기구'})
        self.assertIsNone(reason)
        self.assertIn('측정', value['extra'])

    def test_negation_flip_is_rejected(self):
        self.assertEqual(verify.check_headline(S, {'sentence_no': 2, 'headline': '측우기는 강우량을 재지 않는 기구'})[1], '긍정과 부정이 원문과 다름')

    def test_known_limit_swapped_roles_pass(self):
        # 알려진 한계: 주어와 목적어를 바꾼 문장은 낱말이 같아 걸러지지 않는다
        value, _ = verify.check_headline(S, {'sentence_no': 3, 'headline': '최윤덕, 세종을 보내 4군 개척'})
        self.assertIsNotNone(value)

    def test_kiwi_course_answers_come_from_sentences(self):
        result = verify.kiwi_course(S)
        self.assertEqual(len(result['quiz']), 3)
        for item in result['quiz']:
            self.assertEqual(item['text'].replace('____', item['answer']), item['sentence'])
            self.assertFalse(item['answer'].endswith(('을', '를', '은', '는')))

    def test_kiwi_prefers_new_answers(self):
        doc = ['한계효용은 추가 만족이다.', '한계효용이 크면 총효용은 증가한다.', '물은 한계효용이 작아서 가격이 낮다.']
        answers = [q['answer'] for q in verify.kiwi_course(doc)['quiz']]
        self.assertEqual(len(set(answers)), len(answers), answers)

    def test_heading_gets_no_question(self):
        result = verify.kiwi_course(['과학 기술의 발전', S[1]])
        self.assertEqual([q['sentence'] for q in result['quiz']], [S[1]])

    def test_strip_particles_keeps_plain_words(self):
        for word in ['훈민정음', '한계효용', '1446']:
            self.assertEqual(nlp.strip_particles(word), word)


class ParseTest(unittest.TestCase):
    def test_wrapped_json(self):
        text = '다음은 결과입니다.\n```json\n{"headlines": [], "quizzes": [{"sentence_no": 1, "answer": "세종"},]}\n```'
        self.assertEqual(generator.parse_json(text)['quizzes'][0]['answer'], '세종')

    def test_cut_off_output_keeps_finished_items(self):
        text = ('{"notes": [{"title": "가", "points": [{"text": "나", "refs": [1]}]}], '
                '"essays": [{"type": "explain", "question": "다", "items": [{"text": "라", "refs": [2]}]}], '
                '"quizzes": [{"sentence_no": 1, "answer": "마"}, {"sentence_no": 2, "ans')
        data = generator.parse_json(text)
        # 끝까지 쓰인 항목만 건지고, 안쪽의 정리 문장이나 채점 항목을 따로 세지 않는다
        self.assertEqual({key: len(value) for key, value in data.items()}, {'notes': 1, 'essays': 1, 'quizzes': 1})

    def test_no_json(self):
        for text in ['죄송합니다.', '', '{"a": 1}', '{{{{']:
            with self.assertRaises(ValueError, msg=text):
                generator.parse_json(text)

    def test_retry_changes_the_request(self):
        first = generator.build_messages(S, 'fact', '시험')
        again = generator.retry_messages(first, '이상한 답')
        self.assertEqual(len(again), len(first) + 2)
        self.assertEqual(again[-2], {'role': 'assistant', 'content': '이상한 답'})


class MeaningTest(unittest.TestCase):
    def test_development_set_stays_fixed(self):
        result = evalset.run(evalset.DEV_HEADLINES, evalset.DEV_ANSWERS)
        self.assertEqual((result['caught'], result['kept']), (result['bad'], result['good']))

    def test_heldout_does_not_get_worse(self):
        # 확인용 묶음은 규칙을 맞추는 데 쓰지 않는다. 여기서는 처음 잰 값보다 나빠지지 않았는지만 본다
        result = evalset.run(evalset.HELDOUT_HEADLINES, evalset.HELDOUT_ANSWERS)
        self.assertGreaterEqual(result['caught'], 17)
        self.assertGreaterEqual(result['kept'], 20)

    def test_action_noun_from_another_sentence_is_not_a_mix(self):
        doc = ['해당 과정은 세포질에서 일어나며 산소가 없어도 진행된다.', 'TCA 회로는 미토콘드리아의 기질에서 일어난다.']
        self.assertIsNone(meaning.check_words('TCA 회로는 미토콘드리아 기질에서 진행된다.', doc, 2)[0])
        # 사실을 나타내는 낱말(세포질)을 다른 문장에서 가져오면 여전히 거른다
        self.assertEqual(meaning.check_words('TCA 회로는 세포질에서 일어난다.', doc, 2)[0], '다른 문장의 낱말을 섞음')

    def test_opposite_direction_is_caught_even_when_both_words_appear(self):
        source = '한계효용이 0보다 크면 소비를 늘릴 때 총효용은 계속 증가한다.'
        self.assertTrue(meaning.reversed_direction('한계효용이 0보다 크면 소비를 늘릴 때 총효용은 감소한다.', source))
        self.assertFalse(meaning.reversed_direction('소비를 늘리면 총효용도 증가한다.', source))

    EN = ['Interaction design is about designing interactive products to support the way people communicate and interact in their everyday and working lives.',
          'A conceptual model is a high-level description of how a system is organized and operates.',
          'Affordance refers to an attribute of an object that allows people to know how to use it.',
          'The error rate does not increase when the sample size is larger.']

    def english(self, text, refs):
        value, reason = verify.check_point(self.EN, {'text': text, 'refs': refs})
        return None if not value.get('verbatim') else reason

    def test_english_paraphrase_passes_and_changes_are_caught(self):
        self.assertIsNone(self.english('Interaction design focuses on designing products that support how people communicate and interact in daily and work life.', [1]))
        self.assertIsNone(self.english('A conceptual model describes at a high level how a system is organized and how it works.', [2]))
        self.assertIsNone(self.english('An affordance is a property of an object that tells people how to use it.', [3]))
        for text, refs, reason in [
                ('Affordance was introduced by Donald Norman.', [3], '근거 문장에 없는 이름이나 용어'),
                ('A conceptual model is a low-level description of how a system is organized.', [2], '늘고 줄기 같은 방향이 원문과 반대'),
                ('The error rate increases when the sample size is larger.', [4], '긍정과 부정이 원문과 다름'),
                ('Affordance refers to a property of an object, described in 1988.', [3], '원문에 없는 숫자'),
                ('The error rate does not increase when the sample size is twice as large.', [4], '원문에 없는 수량 표현'),
                ('개념 모델은 시스템이 어떻게 구성되는지 높은 수준에서 설명한 것이다.', [2], '원문과 다른 언어')]:
            self.assertEqual(self.english(text, refs), reason, text)

    def test_english_sentences_still_make_blanks_and_korean_is_unchanged(self):
        self.assertEqual(verify.check_quiz(self.EN, {'sentence_no': 2, 'answer': 'conceptual model'})[1], None)
        self.assertFalse(meaning.is_english('한계효용은 추가 만족이다. utility 개념'))
        self.assertTrue(meaning.is_english(self.EN[0]))

    def test_english_title_and_question_are_checked_with_english_rules(self):
        notes, _ = verify.check_notes(self.EN, [{'title': 'Conceptual model and affordance', 'points': [point(self.EN[1], 2)]}], 3)
        self.assertEqual(notes[0]['title'], 'Conceptual model and affordance')
        notes, _ = verify.check_notes(self.EN, [{'title': 'Ideas from Donald Norman', 'points': [point(self.EN[1], 2)]}], 3)
        self.assertEqual(notes[0]['title'], '')
        items = [point(self.EN[1], 2), point(self.EN[2], 3)]
        essays, rejected = verify.check_essays(self.EN, [{'type': 'explain', 'question': 'Explain how a conceptual model describes a system.', 'items': items}], 3)
        self.assertEqual((len(essays), rejected), (1, []))
        essays, _ = verify.check_essays(self.EN, [{'type': 'explain', 'question': 'Explain what Norman said about affordance.', 'items': items}], 3)
        self.assertEqual(essays, [])

    def test_english_title_case_is_allowed_but_new_acronyms_are_not(self):
        for title, expected in [('Conceptual Model And System', 'Conceptual Model And System'), ('Interaction Design Basics', 'Interaction Design Basics'),
                                ('Principles of HCI', ''), ('Ideas From Donald Norman', '')]:
            notes, _ = verify.check_notes(self.EN, [{'title': title, 'points': [point(self.EN[1], 2)]}], 3)
            self.assertEqual(notes[0]['title'], expected, title)

    def test_english_answer_does_not_swallow_the_period(self):
        sentence = 'Interaction design is about designing products to support how people communicate.'
        answers = [q['answer'] for q in verify.kiwi_course([sentence])['quiz']]
        self.assertTrue(answers and not any(a.endswith('.') for a in answers), answers)

    def test_kiwi_blanks_skip_words_that_fill_the_whole_unit(self):
        doc = [f'추론은 {x}를 다룬다.' for x in ['전제', '결론', '타당성', '건전성', '귀납법', '연역법']]
        answers = [q['answer'] for q in verify.kiwi_course(doc)['quiz']]
        self.assertNotIn('추론', answers)
        self.assertTrue(answers)

    def test_quantities(self):
        self.assertEqual(meaning.quantities('표본을 4배 늘리면 절반'), {('4', '배'), ('절반', '')})
        self.assertIn(('2', '배'), meaning.quantities('두 배로 늘어난다'))

    def test_reference_sentence_brings_context(self):
        doc = ['한계효용은 점점 줄어든다.', '이 법칙은 수요곡선을 설명한다.', '물은 가격이 낮다.']
        self.assertIn('한계효용', meaning.context_of(doc, 2))
        self.assertNotIn('한계효용', meaning.context_of(doc, 3))


class TopUpTest(unittest.TestCase):
    def test_thin_ai_result_is_filled_with_kiwi_and_marked(self):
        result = verify.verify(S, {'headlines': [], 'quizzes': [{'sentence_no': 1, 'answer': '훈민정음'}]})
        filled, added = verify.top_up(result, S)
        self.assertEqual(added, {'headlines': 3, 'quiz': 2})
        self.assertEqual([q.get('by') for q in filled['quiz']], [None, 'kiwi', 'kiwi'])
        self.assertEqual(len({q['sentence'] for q in filled['quiz']}), 3)
        self.assertEqual([h['id'] for h in filled['headlines']], [0, 1, 2])


def point(text, *refs):
    return {'text': text, 'refs': list(refs)}


ESSAY = {'type': 'explain', 'question': '세종 때의 업적 두 가지를 설명하시오.',
         'items': [point('세종은 훈민정음을 반포하였다.', 1), point('세종은 4군과 6진을 개척하였다.', 3)]}


class ReviewPackTest(unittest.TestCase):
    def test_point_that_changes_the_source_is_replaced_by_the_source(self):
        for wrong in ['세종은 1443년에 훈민정음을 반포하였다.',     # 원문에 없는 숫자
                      '세종은 훈민정음을 반포하지 않았다.',          # 부정이 생김
                      '장영실이 훈민정음을 반포하였다.']:            # 근거에 없는 이름
            value, reason = verify.check_point(S, point(wrong, 1))
            self.assertEqual((value['text'], value['verbatim']), (S[0], True), wrong)
            self.assertTrue(reason, wrong)

    def test_point_may_combine_the_sentences_it_cites(self):
        text = '세종은 훈민정음을 반포하고 4군과 6진을 개척하였다.'
        value, reason = verify.check_point(S, point(text, 1, 3))
        self.assertEqual((value['text'], value['sources'], reason), (text, [S[0], S[2]], None))
        # 근거로 달지 않은 문장의 말을 섞으면 원문으로 바꾼다
        self.assertTrue(verify.check_point(S, point(text, 1))[0]['verbatim'])

    def test_point_without_a_real_source_is_dropped(self):
        for item in [point('세종은 훈민정음을 반포하였다.'), point('가', 9), point('가', True), {'text': '가'}, '가']:
            self.assertIsNone(verify.check_point(S, item)[0], item)

    def test_essay_keeps_checked_items(self):
        essays, rejected = verify.check_essays(S, [ESSAY], 3)
        self.assertEqual((len(essays), len(essays[0]['items']), rejected), (1, 2, []))
        self.assertEqual(essays[0]['items'][1]['sources'], [S[2]])

    def test_essay_is_dropped_when_it_cannot_be_graded(self):
        one_item = dict(ESSAY, items=ESSAY['items'][:1])
        all_wrong = dict(ESSAY, items=[point('장영실이 만들었다.', 1), point('이순신이 지켰다.', 3)])
        outside = dict(ESSAY, question='장영실이 만든 기구를 설명하시오.')
        for essay in [one_item, all_wrong, outside, dict(ESSAY, question='짧음'), 'x']:
            self.assertEqual(verify.check_essays(S, [essay], 3)[0], [], essay)

    def test_notes_drop_a_title_with_outside_names_but_keep_points(self):
        notes, _ = verify.check_notes(S, [{'title': '장영실의 업적', 'points': [point(S[0], 1), point(S[0], 1)]}], 3)
        self.assertEqual((notes[0]['title'], len(notes[0]['points'])), ('', 1))

    def test_one_sentence_gives_at_most_two_blanks(self):
        result = verify.verify(S, {'quizzes': [{'sentence_no': 3, 'answer': a} for a in ['최윤덕', '김종서', '4군', '6진']]})
        self.assertEqual(len(result['quiz']), verify.QUIZ_PER_SENTENCE)
        self.assertEqual(len(result['rejected']['quiz']), 2)

    def test_essays_count_toward_the_question_limits(self):
        sentences = verify.split_sentences(long_material(60))
        quizzes = [{'sentence_no': i + 1, 'answer': sentences[i].split('에')[0]} for i in range(30)]
        items = [point(sentences[0], 1), point(sentences[1], 2)]
        essays = [{'type': 'x', 'question': f'{i}번째 설명이 정리한 것은 무엇인지 쓰시오.', 'items': items} for i in range(3)]
        result = verify.verify(sentences, {'essays': essays, 'quizzes': quizzes})
        self.assertEqual((len(result['essays']), len(result['quiz'])), (3, 17))
        self.assertEqual(result['essays'][0]['type'], 'explain')
        few = verify.verify(sentences, {'essays': essays, 'quizzes': quizzes[:2]})
        filled, added = verify.top_up(few, sentences)
        self.assertEqual(len(filled['essays']) + len(filled['quiz']), verify.MIN_QUIZ)

    def test_enough_notes_need_no_extra_reading(self):
        notes = [{'title': '업적', 'points': [point(s, i + 1) for i, s in enumerate(S)]}]
        filled, added = verify.top_up(verify.verify(S, {'notes': notes}), S)
        self.assertEqual((filled['headlines'], added['headlines']), ([], 0))

    def test_only_replaced_sentences_do_not_count_as_ai_work(self):
        copied = json.dumps({'notes': [{'title': '가', 'points': [point('장영실이 만들었다.', 1)]}]}, ensure_ascii=False)
        result, reason, tried = server_app.run_model(Fake(copied), S, 'fact', '한국사')
        self.assertEqual((result, reason, tried), (None, 'nothing_passed', server_app.MAX_ATTEMPTS))

    def test_schema_asks_for_notes_essays_and_quizzes(self):
        self.assertEqual(list(providers.SCHEMA['properties']), list(generator.KEYS))


def load_analyzer():
    import importlib.util
    spec = importlib.util.spec_from_file_location('analyze_usage', 'tools/analyze_usage.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class AnalyzeUsageTest(unittest.TestCase):
    def setUp(self):
        self.a = load_analyzer()

    def rows(self, *items):
        return [dict(zip(['time', 'user', 'session', 'event', 'course', 'detail', 'device'], item)) for item in items]

    def test_korean_sheet_time_is_parsed(self):
        self.assertEqual(str(self.a.parse_time('2026. 12. 4 오전 10:53:49')), '2026-12-04 10:53:49')
        self.assertEqual(str(self.a.parse_time('2026. 12. 4 오후 12:05:00')), '2026-12-04 12:05:00')
        self.assertEqual(str(self.a.parse_time('2026. 12. 4 오전 12:05:00')), '2026-12-04 00:05:00')
        self.assertIsNone(self.a.parse_time('아무 글'))

    def test_counts_skip_test_users_and_respect_the_deadline(self):
        rows = self.rows(
            ('2026. 12. 4 오전 9:00:00', 'u-aaaaaa', 's', 'visit', '', '', 'mobile'),
            ('2026. 12. 4 오전 9:05:00', 'u-aaaaaa', 's', 'material_added', 'c1', '', 'mobile'),
            ('2026. 12. 5 오전 9:00:00', 'u-aaaaaa', 's', 'report_done', 'c1', '', 'mobile'),
            ('2026. 12. 4 오전 9:10:00', 'u-bbbbbb', 's', 'material_added', 'c2', '', 'mobile'),
            ('2026. 12. 20 오전 9:00:00', 'u-bbbbbb', 's', 'report_done', 'c2', '', 'mobile'),
            ('2026. 12. 4 오전 9:20:00', 'u-cccccc', 's', 'report_done', 'c3', '', 'mobile'),     # 등록 기록이 없는 완료는 세지 않는다
            ('2026. 12. 4 오전 9:30:00', 'test-dddd', 's', 'material_added', 'c4', '', 'mobile'),
            ('2026. 12. 4 오전 9:31:00', 'u-eeeeee', 's', 'report_preview', '', '', 'mobile'))   # 샘플 체험
        self.assertEqual({k: v for k, v in self.a.analyze(rows).items() if k in ('registered', 'done', 'visitors')},
                         {'registered': 2, 'done': 2, 'visitors': 1})
        within = self.a.analyze(rows, days=7)
        self.assertEqual((within['registered'], within['done'], within['test_rows']), (2, 1, 1))

    def test_exact_binomial_matches_known_values(self):
        self.assertAlmostEqual(self.a.exact_test(8, 10, 0.5), 0.0546875, places=7)           # P(X>=8 | n=10, p=0.5)
        self.assertAlmostEqual(self.a.exact_test(2, 10, 0.5, 'less'), 0.0546875, places=7)
        self.assertAlmostEqual(self.a.exact_test(8, 10, 0.5, 'two'), 0.109375, places=6)
        self.assertIsNone(self.a.exact_test(0, 0, 0.5))

    def test_clopper_pearson_known_interval(self):
        low, high = self.a.clopper_pearson(8, 10)
        self.assertAlmostEqual(low, 0.4439, places=3)       # 8/10의 95% 정확 신뢰구간 약 0.444 ~ 0.975
        self.assertAlmostEqual(high, 0.9748, places=3)
        self.assertEqual(self.a.clopper_pearson(0, 10)[0], 0.0)
        self.assertEqual(self.a.clopper_pearson(10, 10)[1], 1.0)

    def test_report_without_registrations_does_not_test(self):
        text = self.a.report(self.rows(('2026. 12. 4 오전 9:00:00', 'test-a', 's', 'visit', '', '', 'mobile')), 0.3, None, 'greater', 0.05)
        self.assertIn('아직 없어', text)


class NoiseTest(unittest.TestCase):
    NOISE = ['y = wx + b', 'L(θ) = −Σ y log ŷ', '∑ᵢ xᵢwᵢ', '2019 2020 2021 5.3 4.1', 'x i w j y k', '∂L/∂w = (ŷ − y) x', 'x = np.array([1, 2])',
             'Prof. Jihoon Kim, PhD', 'Professor Donald Smith', 'Department of Design, Yonsei University', 'IXD 201 Interaction Design', 'Spring 2026',
             'jihoon@yonsei.ac.kr', 'Lecture 3', 'Thank you!', '© 2026 All rights reserved', '교수 김지훈', '2026학년도 1학기', '연세대학교 디자인학과', 'Questions?', 'Agenda']
    KEEP = ['표본 크기를 4배로 늘리면 표준오차는 절반으로 줄어든다.', 'Prototypes can be low-fidelity, such as paper sketches.', '1) 정의 2) 성질',
            'Professor Norman proposed the concept of affordance.', 'The experiment at Stanford University showed a clear effect.', '이 대학교는 1948년에 세워졌다.',
            'Interaction design is about designing interactive products.', '한계효용 = 추가로 얻는 만족의 크기', '과학 기술의 발전',
            'Summary of the main findings shows a clear trend.', '95퍼센트 신뢰구간은 표본평균에서 표준오차의 약 1.96배를 더하고 빼서 구한다.']

    def test_formulas_and_front_matter_are_noise_but_sentences_are_kept(self):
        for line in self.NOISE:
            self.assertTrue(verify.is_noise(line), line)
        for line in self.KEEP:
            self.assertFalse(verify.is_noise(line), line)

    def test_split_sentences_skips_noise_lines(self):
        text = '\n'.join(['Interaction Design Basics', 'Prof. Jihoon Kim, PhD', 'jihoon@yonsei.ac.kr', 'IXD 201', 'y = wx + b', 'L(θ) = −Σ y log ŷ',
                          'Affordance refers to an attribute of an object that allows people to know how to use it.', 'Thank you'])
        self.assertEqual(verify.split_sentences(text), ['Interaction Design Basics',
                                                         'Affordance refers to an attribute of an object that allows people to know how to use it.'])

    def test_english_front_matter_does_not_become_blanks(self):
        doc = verify.split_sentences('Interaction Design\nProfessor Jihoon Kim\njihoon@yonsei.ac.kr\nIXD 201\n'
                                     'Affordance refers to an attribute of an object that allows people to know how to use it.')
        quiz = verify.kiwi_course(doc)['quiz']
        self.assertTrue(quiz)
        self.assertTrue(all('Kim' not in q['sentence'] and 'IXD' not in q['sentence'] for q in quiz), quiz)

    def test_prompt_tells_the_model_to_skip_front_matter(self):
        system = generator.build_messages(S, 'fact', '한국사')[0]['content']
        self.assertIn('머리말과 꼬리말은 정리와 문제에 쓰지 않는다', system)


class CompareTest(unittest.TestCase):
    def test_summary_counts_and_reasons(self):
        summary, rows = compare.run_model(Fake(GOOD_OUTPUT), [('한국사', 'fact', MATERIAL)])
        self.assertEqual((summary[0]['notes'], summary[0]['essays'], summary[0]['quiz'], summary[0]['rejected'],
                          summary[0]['sentences_asked']), (1, 0, 1, 1, '1/3'))
        self.assertIn('정답이 근거 문장에 없음', summary[0]['why_rejected'])
        self.assertEqual([(r['kind'], r['판정']) for r in rows], [('정리', ''), ('빈칸 문제', '')])


class ApiTest(unittest.TestCase):
    def client(self, backend=None, code='secret-code'):
        app = create_app(backend=backend, access_code=code, serve_web=False)
        self.addCleanup(app.state.worker.shutdown, wait=True)
        return TestClient(app)

    def test_health_without_model(self):
        data = self.client().get('/api/health').json()
        self.assertEqual((data['backend'], data['needs_code']), ('kiwi', True))

    def test_model_without_code_is_not_used(self):
        fake = Fake('{}')
        client = self.client(backend=fake, code=None)
        self.assertEqual(client.get('/api/health').json()['backend'], 'kiwi')
        self.assertEqual(course(client)['mode'], 'kiwi')
        self.assertEqual(fake.calls, [])

    def test_short_access_code_is_refused(self):
        with self.assertRaises(ValueError):
            create_app(access_code='1234', serve_web=False)

    def test_wrong_code_never_calls_model(self):
        fake = Fake('{}')
        self.assertEqual(post(self.client(backend=fake), code='x').status_code, 401)
        self.assertEqual(fake.calls, [])

    def test_code_guessing_is_locked(self):
        client = self.client()
        codes = [post(client, code=f'guess-{i}').status_code for i in range(server_app.FAIL_LIMIT + 3)]
        self.assertEqual(codes.count(401), server_app.FAIL_LIMIT)
        self.assertEqual(post(client).status_code, 429)     # 잠긴 동안에는 맞는 코드도 받지 않는다

    def test_bad_input(self):
        client = self.client()
        too_long = '가' * (server_app.MAX_MATERIAL + 1)
        for over in [{'material': '짧음'}, {'material': too_long}, {'type': 'x'}, {'type': ['fact']}, {'material': 5}]:
            self.assertEqual(post(client, **over).status_code, 400, str(over)[:60])

    def test_broken_bodies(self):
        client = self.client()
        for raw in [b'not json', b'[1,2]', b'\xff\xfe', b'[' * 5000]:
            self.assertEqual(client.post('/api/generate', content=raw).status_code, 400, raw[:20])

    def test_large_body_without_length_header_is_cut(self):
        def chunks():
            for _ in range(100):
                yield b'x' * 1000
        self.assertEqual(self.client().post('/api/generate', content=chunks()).status_code, 413)

    def test_ai_result_is_checked_and_filled(self):
        data = course(self.client(backend=Fake(GOOD_OUTPUT)))
        self.assertEqual((data['mode'], data['attempts']), ('ai', 1))
        self.assertEqual(len(data['rejected']['quiz']), 1)
        # 정리 문장이 3개보다 적어 원문 문장 읽을거리를 함께 채운다
        self.assertEqual(data['topped_up'], {'headlines': 3, 'quiz': 2})
        self.assertEqual(data['notes'][0]['points'][0]['sources'], [S[0]])

    def test_second_attempt_can_succeed(self):
        fake = Fake('JSON 아님', GOOD_OUTPUT)
        data = course(self.client(backend=fake))
        self.assertEqual((data['mode'], data['attempts'], len(fake.calls)), ('ai', 2, 2))
        self.assertEqual(fake.calls[1][-1]['content'], generator.RETRY_NOTE)

    def test_failures_fall_back_to_kiwi(self):
        for output, reason, calls in [('JSON 아님', 'bad_output', 2), (RuntimeError('boom'), 'model_error', 1),
                                      (json.dumps({'headlines': [], 'quizzes': []}), 'nothing_passed', 2)]:
            fake = Fake(output)
            data = course(self.client(backend=fake))
            self.assertEqual((data['mode'], data['fallback'], len(fake.calls)), ('kiwi', reason, calls))
            self.assertTrue(data['quiz'])

    def test_slow_model_returns_immediately_and_queue_is_limited(self):
        release = threading.Event()

        class Slow(Fake):
            def complete(self, messages):
                release.wait(10)
                return GOOD_OUTPUT

        client = self.client(backend=Slow(GOOD_OUTPUT))
        try:
            responses = [post(client) for _ in range(server_app.MAX_WAITING + 1)]
            self.assertEqual([r.status_code for r in responses], [202] * server_app.MAX_WAITING + [429])
            self.assertEqual(responses[-1].json()['error'], 'busy')
            last = client.get('/api/jobs/' + responses[-2].json()['job']).json()
            self.assertEqual((last['status'], last['ahead']), ('queued', server_app.MAX_WAITING - 1))
        finally:
            release.set()
        self.assertEqual(wait(client, responses[0])['mode'], 'ai')

    def test_web_files_are_always_rechecked(self):
        client = TestClient(create_app(serve_web=True))
        for path in ['/', '/app.js', '/sw.js']:
            response = client.get(path)
            self.assertEqual((response.status_code, response.headers.get('cache-control')), (200, 'no-cache'), path)

    def test_unknown_job(self):
        self.assertEqual(self.client().get('/api/jobs/nope').status_code, 404)

    def test_rate_limit(self):
        client = self.client()
        codes = []
        for _ in range(server_app.RATE_LIMIT + 2):
            response = post(client)
            codes.append(response.status_code)
            if response.status_code == 202:
                wait(client, response)
        self.assertEqual(codes.count(429), 2)

    def test_cors_preflight_allows_ngrok_header(self):
        response = self.client().options('/api/generate', headers={
            'Origin': 'https://example.netlify.app', 'Access-Control-Request-Method': 'POST',
            'Access-Control-Request-Headers': 'content-type,ngrok-skip-browser-warning'})
        self.assertEqual(response.status_code, 200)


def long_material(count=120):
    topics = ['측우기', '자격루', '혼천의', '앙부일구', '훈민정음', '집현전', '농사직설', '칠정산']
    return '\n'.join(f'{topics[i % len(topics)]}에 관한 {i}번째 설명은 조선 전기의 과학 기술과 제도를 정리한 문장이다.' for i in range(count))


class LongMaterialTest(unittest.TestCase):
    def test_limits_grow_with_length(self):
        self.assertEqual(verify.limits(S), (8, 20))
        self.assertEqual(verify.limits(verify.split_sentences(long_material(180))), (12, 20))

    def test_picks_come_from_the_whole_document_in_order(self):
        sentences = verify.split_sentences(long_material(120))
        picked = verify.spread_pick(sentences, 10)
        positions = [sentences.index(s) for s in picked]
        self.assertEqual(positions, sorted(positions))
        self.assertEqual([p // 12 for p in positions], list(range(10)))

    def test_kiwi_course_is_bounded_and_covers_the_end(self):
        sentences = verify.split_sentences(long_material(150))
        course_ = verify.kiwi_course(sentences)
        max_headlines, max_quiz = verify.limits(sentences)
        self.assertEqual(len(course_['headlines']), max_headlines)
        self.assertLessEqual(len(course_['quiz']), max_quiz)
        self.assertGreater(sentences.index(course_['headlines'][-1]['full']), 130)

    def test_prompt_states_the_limits_once(self):
        system = generator.build_messages(S, 'fact', '한국사')[0]['content']
        for wanted in ('3개까지의 묶음', '): 2개까지.', '정답을 20개까지', '핵심 개념이나 논증마다 하나', '명사나 명사구여야'):
            self.assertIn(wanted, system)
        self.assertNotIn('_limit', system)


class Reply:
    def __init__(self, status, content=None):
        self.status_code, self._content = status, content

    def json(self):
        return {'choices': [{'message': {'content': self._content}}]}


class ProviderTest(unittest.TestCase):
    MESSAGES = [{'role': 'system', 'content': '지시'}, {'role': 'user', 'content': '원문'}]

    def hf(self, *replies):
        sent = []
        queue = list(replies)

        def fake_post(url, json=None, headers=None, timeout=None):
            sent.append({'url': url, 'body': dict(json), 'headers': headers})
            return queue.pop(0)

        return providers.HFApiBackend('hf-test-value', post=fake_post), sent

    def test_hf_sends_token_in_header_only_and_strips_thinking(self):
        backend, sent = self.hf(Reply(200, '<think>생각</think>{"headlines": []}'))
        self.assertEqual(backend.complete(self.MESSAGES), '{"headlines": []}')
        self.assertEqual(sent[0]['url'], providers.HF_URL)
        self.assertEqual(sent[0]['headers']['Authorization'], 'Bearer hf-test-value')
        self.assertNotIn('hf-test-value', json.dumps(sent[0]['body']))

    def test_hf_retries_without_the_extra_option(self):
        backend, sent = self.hf(Reply(400), Reply(200, '{}'))
        self.assertEqual(backend.complete(self.MESSAGES), '{}')
        self.assertEqual(['chat_template_kwargs' in c['body'] for c in sent], [True, False])

    def test_hf_failure_raises_without_secret(self):
        for reply in [Reply(401), Reply(402), Reply(429), Reply(200, ''), Reply(200, None)]:
            backend, _ = self.hf(reply)
            with self.assertRaises(providers.ProviderError) as caught:
                backend.complete(self.MESSAGES)
            self.assertNotIn('hf-test-value', str(caught.exception))

    def gemini(self, *replies):
        sent = []
        queue = list(replies)

        def fake_post(url, json=None, headers=None, timeout=None):
            sent.append({'url': url, 'body': dict(json), 'headers': headers})
            return queue.pop(0)

        return providers.GeminiBackend('gm-test-value', post=fake_post), sent

    def test_gemini_request_shape_keeps_key_out_of_url_and_body(self):
        backend, sent = self.gemini(Reply(200, '{"headlines": []}'))
        self.assertEqual(backend.complete(self.MESSAGES), '{"headlines": []}')
        self.assertEqual(sent[0]['url'], providers.GEMINI_URL)
        self.assertEqual(sent[0]['headers']['Authorization'], 'Bearer gm-test-value')
        self.assertNotIn('gm-test-value', sent[0]['url'] + json.dumps(sent[0]['body']))
        body = sent[0]['body']
        self.assertEqual((body['model'], body['reasoning_effort']), ('gemini-3.5-flash-lite', 'low'))
        self.assertEqual(body['response_format']['json_schema']['schema'], providers.SCHEMA)
        self.assertNotIn('temperature', body)

    def test_gemini_retries_without_optional_settings(self):
        backend, sent = self.gemini(Reply(400), Reply(200, '{}'))
        self.assertEqual(backend.complete(self.MESSAGES), '{}')
        self.assertEqual([('response_format' in c['body'], 'reasoning_effort' in c['body']) for c in sent],
                         [(True, True), (False, False)])

    def test_gemini_failure_raises_without_secret(self):
        for reply in [Reply(401), Reply(403), Reply(429), Reply(500), Reply(200, ''), Reply(200, None)]:
            backend, _ = self.gemini(reply)
            with self.assertLogs('recourse', 'ERROR') if reply.status_code != 200 else contextlib.nullcontext() as logs:
                with self.assertRaises(providers.ProviderError) as caught:
                    backend.complete(self.MESSAGES)
            self.assertNotIn('gm-test-value', str(caught.exception) + str(getattr(logs, 'output', '')))

    def test_error_message_is_logged_without_the_key(self):
        class Failed:
            status_code = 400

            def __init__(self, body):
                self.body = body

            def json(self):
                if isinstance(self.body, Exception):
                    raise self.body
                return self.body

        # Gemini 호환 주소의 실제 오류 모양(2026-12-01에 가짜 키로 확인): 목록 안의 error.message
        real = [{'error': {'code': 400, 'message': 'Please pass a valid API key', 'status': 'INVALID_ARGUMENT'}}]
        backend = providers.GeminiBackend('gm-test-value', post=lambda *a, **k: Failed(real))
        with self.assertLogs('recourse', 'ERROR') as logs:
            with self.assertRaises(providers.ProviderError):
                backend.complete(self.MESSAGES)
        self.assertIn('Please pass a valid API key', logs.output[0])
        echoed = Failed({'error': 'bad token gm-test-value and hf_abcdefghijklmnop\n' + 'x' * 500})
        text = providers.error_message(echoed, 'gm-test-value')
        self.assertNotIn('gm-test-value', text)
        self.assertNotIn('hf_abcdefgh', text)
        self.assertLessEqual(len(text), 200)
        for broken in [Failed(ValueError()), Failed([]), Failed({}), Failed({'error': {}}), Failed('text')]:
            self.assertEqual(providers.error_message(broken, 'k'), '')

    def test_gemini_comes_first_when_its_key_is_present(self):
        env = {'HF_TOKEN': 'hf-test-value', 'GEMINI_API_KEY': 'gm-test-value'}
        self.assertEqual([b.service for b in providers.from_env(env)], ['Google', 'Hugging Face'])
        self.assertEqual(providers.from_env({'GEMINI_API_KEY': 'x', 'GEMINI_MODEL': 'gemini-3.8-flash'})[0].name, 'gemini-3.8-flash')
        swapped = providers.from_env(dict(env, LLM_ORDER='huggingface,gemini'))
        self.assertEqual([b.service for b in swapped], ['Hugging Face', 'Google'])

    def claude(self, model, stop='end_turn'):
        calls = []

        class Block:
            def __init__(self, type_, text=''):
                self.type, self.text = type_, text

        class Response:
            stop_reason = stop
            content = [Block('thinking'), Block('text', '{"headlines": [], "quizzes": []}')]

        class Messages:
            def __init__(self, name):
                self.name = name

            def create(self, **kwargs):
                calls.append((self.name, kwargs))
                return Response()

        class Client:
            messages = Messages('stable')
            beta = type('B', (), {'messages': Messages('beta')})()

        return providers.ClaudeBackend(model, 'low', client=Client()), calls

    def test_claude_request_shape(self):
        backend, calls = self.claude('claude-opus-5-5')
        self.assertEqual(backend.complete(self.MESSAGES), '{"headlines": [], "quizzes": []}')
        where, sent = calls[0]
        self.assertEqual((where, sent['model'], sent['system']), ('beta', 'claude-opus-5-5', '지시'))
        self.assertEqual([m['role'] for m in sent['messages']], ['user'])
        self.assertEqual((sent['betas'], sent['fallbacks']), ([providers.FALLBACK_BETA], 'default'))
        self.assertEqual(sent['output_config']['effort'], 'low')
        self.assertEqual(sent['output_config']['format']['schema'], providers.SCHEMA)
        for banned in ('temperature', 'top_p', 'thinking', 'tool_choice'):
            self.assertNotIn(banned, sent)

    def test_default_is_cheap_claude_then_free_gemini(self):
        self.assertEqual((providers.GEMINI_DEFAULT_MODEL, providers.CLAUDE_DEFAULT_MODEL), ('gemini-3.5-flash-lite', 'claude-haiku-5-5'))
        self.assertEqual(providers.DEFAULT_ORDER.split(','), ['claude', 'gemini', 'huggingface'])
        # Haiku는 서버 쪽 대체 모델 설정이 없고, 생각의 정도는 낮게, 표본 추출 설정은 보내지 않는다
        backend, calls = self.claude(providers.CLAUDE_DEFAULT_MODEL)
        backend.complete(self.MESSAGES)
        where, sent = calls[0]
        self.assertEqual((where, sent['model'], sent['output_config']['effort']), ('stable', 'claude-haiku-5-5', 'low'))
        for banned in ('temperature', 'top_p', 'thinking', 'fallbacks', 'betas'):
            self.assertNotIn(banned, sent)

    def test_claude_model_without_server_fallback_uses_plain_call(self):
        backend, calls = self.claude('claude-haiku-5-5')
        backend.complete(self.MESSAGES)
        self.assertEqual(calls[0][0], 'stable')
        self.assertNotIn('fallbacks', calls[0][1])

    def test_claude_refusal_raises(self):
        backend, _ = self.claude(providers.CLAUDE_DEFAULT_MODEL, stop='refusal')
        with self.assertRaises(providers.ProviderError):
            backend.complete(self.MESSAGES)

    def test_keys_and_order_come_from_environment(self):
        self.assertEqual(providers.from_env({}), [])
        env = {'HF_TOKEN': 'hf-test-value', 'ANTHROPIC_API_KEY': 'test-value'}
        original = providers.ClaudeBackend.__init__

        def without_sdk(self, model=providers.CLAUDE_DEFAULT_MODEL, effort='low', client=None):
            original(self, model, effort, client=object())

        providers.ClaudeBackend.__init__ = without_sdk
        try:
            self.assertEqual([b.service for b in providers.from_env(env)], ['Anthropic', 'Hugging Face'])
            full = providers.from_env(dict(env, GEMINI_API_KEY='gm-test-value'))
            self.assertEqual([b.service for b in full], ['Anthropic', 'Google', 'Hugging Face'])
            gemini_first = providers.from_env(dict(env, GEMINI_API_KEY='gm-test-value', LLM_ORDER='gemini,claude'))
            self.assertEqual([b.service for b in gemini_first], ['Google', 'Anthropic'])
            swapped = providers.from_env(dict(env, LLM_ORDER='huggingface, claude'))
            self.assertEqual([b.service for b in swapped], ['Hugging Face', 'Anthropic'])
            self.assertEqual(swapped[1].name, 'claude-haiku-5-5')
        finally:
            providers.ClaudeBackend.__init__ = original


class Named(Fake):
    def __init__(self, name, service, *outputs):
        super().__init__(*outputs)
        self.name, self.service = name, service


class DeployTest(unittest.TestCase):
    """접근 코드 없이, 요청 한 번에 결과를 돌려주는 배포 방식"""

    def client(self, backends, **options):
        options.setdefault('open_access', True)
        options.setdefault('serverless', True)
        app = create_app(backend=backends, serve_web=False, **options)
        self.addCleanup(app.state.worker.shutdown, wait=True)
        return TestClient(app)

    def send(self, client, headers=None, **over):
        body = {'subject': '한국사', 'type': 'fact', 'material': MATERIAL}
        body.update(over)
        return client.post('/api/generate', json=body, headers=headers or {})

    def test_result_comes_back_in_one_request_without_a_code(self):
        client = self.client([Named('hf-model', 'Hugging Face', GOOD_OUTPUT)])
        health = client.get('/api/health').json()
        self.assertEqual((health['backend'], health['needs_code'], health['services']), ('ai', False, ['Hugging Face']))
        response = self.send(client)
        self.assertEqual((response.status_code, response.json()['mode'], response.json()['model']), (200, 'ai', 'hf-model'))

    def test_second_provider_is_used_when_the_first_fails(self):
        first = Named('hf-model', 'Hugging Face', providers.ProviderError('http_402'))
        second = Named('claude-model', 'Anthropic', GOOD_OUTPUT)
        data = self.send(self.client([first, second])).json()
        self.assertEqual((data['mode'], data['model'], data['attempts']), ('ai', 'claude-model', 2))

    def test_all_providers_failing_still_makes_a_course(self):
        broken = [Named(n, n, RuntimeError('x')) for n in ('a', 'b')]
        data = self.send(self.client(broken)).json()
        self.assertEqual((data['mode'], data['fallback']), ('kiwi', 'model_error'))
        self.assertTrue(data['quiz'])

    def test_no_time_left_skips_the_second_provider(self):
        class Slow(Named):
            def complete(self, messages):
                time.sleep(0.05)
                raise RuntimeError('slow')

        second = Named('b', 'B', GOOD_OUTPUT)
        result = server_app.build_course([Slow('a', 'A', ''), second], S, 'fact', '한국사', time_budget=0.01)
        self.assertEqual((result['mode'], len(second.calls)), ('kiwi', 0))

    def test_daily_limit_switches_to_kiwi_without_calling_ai(self):
        fake = Named('m', 'S', GOOD_OUTPUT)
        client = self.client([fake], daily_per_client=1)
        self.assertEqual(self.send(client).json()['mode'], 'ai')
        data = self.send(client).json()
        self.assertEqual((data['mode'], data['fallback'], len(fake.calls)), ('kiwi', 'quota', 1))

    def test_one_client_cannot_send_many_at_once(self):
        client = self.client([Named('m', 'S', GOOD_OUTPUT)])
        codes = [self.send(client).status_code for _ in range(server_app.OPEN_PER_MINUTE + 1)]
        self.assertEqual(codes, [200] * server_app.OPEN_PER_MINUTE + [429])

    def test_forwarded_address_is_trusted_only_behind_the_platform(self):
        def codes(trust):
            client = self.client([Named('m', 'S', GOOD_OUTPUT)], trust_proxy=trust)
            return [self.send(client, headers={'x-real-ip': f'10.0.0.{i}'}).status_code
                    for i in range(server_app.OPEN_PER_MINUTE + 1)]

        self.assertEqual(codes(True)[-1], 200)
        self.assertEqual(codes(False)[-1], 429)

    def test_other_websites_are_refused(self):
        fake = Named('m', 'S', GOOD_OUTPUT)
        client = self.client([fake])
        response = self.send(client, headers={'Origin': 'https://other.example'})
        self.assertEqual((response.status_code, response.json()['error'], len(fake.calls)), (403, 'bad_origin', 0))
        self.assertEqual(self.send(client, headers={'Origin': 'http://testserver'}).status_code, 200)
        preflight = client.options('/api/generate', headers={'Origin': 'https://other.example', 'Access-Control-Request-Method': 'POST'})
        self.assertNotIn('access-control-allow-origin', preflight.headers)

    def test_environment_settings(self):
        app = server_app.create_app_from_env({'VERCEL': '1', 'OPEN_ACCESS': '1'})
        client = TestClient(app)
        self.assertEqual(client.get('/api/health').json()['backend'], 'kiwi')
        self.assertEqual(self.send(client).status_code, 200)
        self.assertIn('리코스', client.get('/').text)
        self.assertEqual(client.get('/app.js').status_code, 404)      # 화면 파일은 Vercel이 내보낸다


if __name__ == '__main__':
    unittest.main()
