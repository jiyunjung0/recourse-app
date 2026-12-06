"""서버 시험. 실행: python -m unittest server.test_server  (AI 모델은 가짜 객체로 대신한다)"""
import contextlib
import json
import threading
import time
import unittest
from unittest import mock

from fastapi.testclient import TestClient

from server import compare, evalset, generator, grader, meaning, nlp, providers, verify, vision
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
        self.assertEqual({key: len(value) for key, value in data.items()}, {'notes': 1, 'essays': 1, 'quizzes': 1, 'judges': 0})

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
        item, why = verify.check_quiz([sentence], {'sentence_no': 1, 'answer': 'people communicate.'})
        self.assertTrue(item is None or not item['answer'].endswith('.'), (item, why))
        item, _ = verify.check_quiz([sentence], {'sentence_no': 1, 'answer': 'Interaction design'})
        self.assertEqual(item['text'].replace('____', item['answer']), sentence)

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
        self.assertEqual(added, {'headlines': 3, 'quiz': 0})
        self.assertEqual([q.get('by') for q in filled['quiz']], [None])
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

    def test_blocked_title_falls_back_to_the_first_label(self):
        labeled = dict(point('세종은 훈민정음을 반포하였다.', 1), label='훈민정음')
        notes, _ = verify.check_notes(S, [{'title': '장영실의 업적', 'points': [labeled, point(S[2], 3)]}], 3)
        self.assertEqual(notes[0]['title'], '훈민정음')

    def test_points_may_use_words_from_other_sentences_cited_in_the_same_block(self):
        text = '세종은 훈민정음을 반포하고 4군과 6진을 개척하였다.'
        alone = verify.check_point(S, point(text, 1))
        pooled = verify.check_point(S, point(text, 1), pool=[3])
        self.assertTrue(alone[0].get('verbatim'))
        self.assertEqual((pooled[0]['text'], pooled[1]), (text, None))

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
        self.assertEqual((len(result['essays']), len(result['quiz'])), (3, verify.limits(sentences)[1] - 3))
        self.assertEqual(result['essays'][0]['type'], 'explain')
        few = verify.verify(sentences, {'essays': essays, 'quizzes': quizzes[:2]})
        filled, added = verify.top_up(few, sentences)
        # 문제가 적어도 규칙 방식 빈칸으로 채우지 않는다
        self.assertEqual((len(filled['essays']), len(filled['quiz']), added['quiz']), (3, 2, 0))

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


def labeled(label, text, *refs):
    return {'label': label, 'text': text, 'refs': list(refs)}


class StructuredNotesTest(unittest.TestCase):
    """복습 정리를 원문 복사가 아니라 구조(틀, 한 줄 결론, 이름표)로 받는다"""
    def block(self, **over):
        value = {'title': '세종의 업적', 'kind': 'compare', 'summary': {'text': '세종은 훈민정음을 반포하고 4군과 6진을 개척하였다', 'refs': [1, 3]},
                 'points': [labeled('훈민정음', '창제 후 1446년 반포', 1), labeled('4군 6진', '최윤덕과 김종서가 개척', 3)]}
        value.update(over)
        return value

    def one(self, **over):
        notes, _ = verify.check_notes(S, [self.block(**over)], 3)
        return notes[0]

    def test_kind_summary_and_labels_are_kept(self):
        note = self.one()
        self.assertEqual(note['kind'], 'compare')
        self.assertEqual(note['summary']['text'], '세종은 훈민정음을 반포하고 4군과 6진을 개척하였다')
        self.assertEqual([p['label'] for p in note['points']], ['훈민정음', '4군 6진'])
        self.assertFalse(any(p.get('copy') for p in note['points']))

    def test_kind_falls_back_to_list_when_the_frame_is_not_filled(self):
        no_labels = [labeled('', '창제 후 1446년 반포', 1), labeled('', '최윤덕과 김종서가 개척', 3)]
        self.assertEqual(self.one(points=no_labels)['kind'], 'list')                       # 비교는 이름표가 둘 이상
        self.assertEqual(self.one(kind='steps', points=no_labels)['kind'], 'list')         # 단계는 모두 이름표
        self.assertEqual(self.one(kind='cause', points=no_labels[:1])['kind'], 'list')     # 흐름은 둘 이상
        self.assertEqual(self.one(kind='cause', points=no_labels)['kind'], 'cause')
        self.assertEqual(self.one(kind='nonsense')['kind'], 'list')
        self.assertEqual(verify.check_notes(S, [{'title': '가', 'points': [point(S[0], 1)]}], 3)[0][0]['kind'], 'list')

    def test_a_bad_summary_is_dropped_not_replaced_by_the_source(self):
        for summary in [{'text': '세종은 1443년에 문자를 만들었다', 'refs': [1]},      # 원문에 없는 숫자
                        {'text': '세종은 문자를 만들었다', 'refs': []},                    # 근거 번호 없음
                        {'text': '가' * 120, 'refs': [1]}, '문자열', None]:
            self.assertNotIn('summary', self.one(summary=summary), summary)

    def test_a_label_with_an_outside_name_is_dropped_but_the_point_stays(self):
        note = self.one(points=[labeled('장영실', '창제 후 1446년 반포', 1), labeled('4군 6진', '최윤덕과 김종서가 개척', 3)])
        self.assertEqual([p.get('label') for p in note['points']], [None, '4군 6진'])
        self.assertEqual(note['kind'], 'list')          # 이름표가 하나라 비교로 둘 수 없다

    def test_near_copies_are_marked(self):
        note = self.one(points=[labeled('훈민정음', S[0], 1), labeled('4군 6진', '최윤덕과 김종서가 개척', 3)])
        self.assertEqual([bool(p.get('copy')) for p in note['points']], [True, False])
        self.assertEqual(verify.similarity(S[0], S[0]), 1.0)
        self.assertLess(verify.similarity('4군과 6진 개척', S[2]), verify.COPY_LIMIT)

    def test_copy_stats_count_replaced_sentences_too(self):
        result = verify.verify(S, {'notes': [self.block(points=[
            labeled('가', S[0], 1), labeled('나', '세종은 1443년에 개척하였다', 3), labeled('다', '측우기는 강우량을 재는 기구', 2)])]})
        self.assertEqual(verify.copy_stats(result), (3, 2))

    def test_a_dropped_compare_title_names_what_is_compared(self):
        # 모델의 제목이 원문 밖 이름 때문에 걸러지면, 첫 이름표 하나가 아니라 비교 대상을 함께 쓴다
        self.assertEqual(self.one(title='장영실의 업적')['title'], '훈민정음 · 4군 6진')
        self.assertEqual(self.one(title='세종의 업적')['title'], '세종의 업적')                            # 제목이 통과하면 그대로
        listed = self.one(title='장영실의 업적', kind='list')
        self.assertEqual(listed['title'], '훈민정음')                                                    # 비교가 아니면 예전처럼 첫 이름표
        names = [{'label': name} for name in ('가' * 12, '나' * 12, '다' * 12, '라' * 12, '마' * 12)]
        title = verify._compare_title(names)
        self.assertEqual(title, ' · '.join(['가' * 12, '나' * 12]))                                    # 셋이면 44자라 40자 안에 드는 둘까지만
        self.assertEqual(verify._compare_title([{'label': '가' * 12}, {'label': '나' * 40}]), '')       # 둘이 들어가지 않으면 비운다

    def test_english_question_titles_up_to_the_english_limit_are_kept(self):
        title = 'What is usability evaluation and its types?'         # 42자. 한국어 한도(40)였을 때는 걸러져 첫 이름표로 바뀌었다
        sentences = ['Usability evaluation checks whether a product is easy to use.', 'Formative evaluation improves the design during development.',
                     'Summative evaluation judges the finished product at the end.']
        points = [labeled('Formative', 'Done during development to improve the design', 2), labeled('Summative', 'Judges the finished product at the end', 3)]
        notes, _ = verify.check_notes(sentences, [{'title': title, 'kind': 'compare', 'points': points}], 3)
        self.assertEqual(notes[0]['title'], title)
        too_long = 'What is usability evaluation and what are its many kinds and types?'
        notes, _ = verify.check_notes(sentences, [{'title': too_long, 'kind': 'compare', 'points': points}], 3)
        self.assertEqual(notes[0]['title'], 'Formative · Summative')

    def test_schema_has_kind_summary_and_label(self):
        notes = providers.SCHEMA['properties']['notes']['items']['properties']
        self.assertEqual(notes['kind']['enum'], list(verify.NOTE_KINDS))
        self.assertEqual(list(notes['summary']['properties']), ['text', 'refs'])
        self.assertEqual(list(notes['points']['items']['properties']), ['label', 'text', 'refs'])
        self.assertIn('summary', generator.SYSTEM)


class RestatedItemTest(unittest.TestCase):
    """AI 항목이 원문으로 바뀌어 같은 내용의 AI 항목과 함께 남으면 같은 말이 두 번 나온다"""
    GOOD = point('세종은 훈민정음을 창제하였다', 1)
    BAD = point('세종은 훈민정음을 1443년에 창제하였다', 1)        # 원문에 없는 숫자 → 원문 문장으로 바뀐다
    OTHER = point('세종은 4군과 6진을 개척하였다', 3)

    def essay(self, *items):
        result = {'essays': verify.check_essays(S, [dict(ESSAY, items=list(items))], 3)[0]}
        return verify.tidy(result)['essays'][0]

    def test_a_replaced_item_that_repeats_another_item_is_dropped(self):
        essay = self.essay(self.GOOD, self.BAD, self.OTHER)
        self.assertEqual([i['text'] for i in essay['items']], ['세종은 훈민정음을 창제하였다', '세종은 4군과 6진을 개척하였다'])
        self.assertFalse(any(i.get('verbatim') for i in essay['items']))

    def test_a_replaced_item_with_its_own_content_stays(self):
        essay = self.essay(self.GOOD, point('측우기는 1443년에 만들었다', 2), self.OTHER)
        self.assertEqual(sum(bool(i.get('verbatim')) for i in essay['items']), 1)
        self.assertEqual(len(essay['items']), 3)

    def test_items_never_drop_below_the_minimum(self):
        self.assertEqual(len(self.essay(self.GOOD, self.BAD)['items']), verify.MIN_ITEMS)

    def test_the_checker_itself_still_reports_replaced_items_so_the_retry_runs(self):
        checked = verify.check_essays(S, [dict(ESSAY, items=[self.GOOD, self.BAD, self.OTHER])], 3)[0]
        items, replaced = verify.essay_stats({'essays': checked})
        self.assertEqual(items, 3)
        self.assertGreaterEqual(replaced, 1)

    def test_the_composed_answer_does_not_repeat_it(self):
        essay = self.essay(self.GOOD, self.BAD, self.OTHER)
        answer = verify.compose_answers({'essays': [essay]})[0]['essays'][0]['answer']['text']
        self.assertEqual(answer.count('훈민정음'), 1)


class KoreanFragmentTest(unittest.TestCase):
    """쪽이 바뀌며 앞 문장에서 떨어져 나온 한국어 뒷부분은 문장으로 쓰지 않는다"""
    def test_a_line_that_starts_with_a_particle_is_dropped(self):
        text = '국회의원의 입법행위는 예외적으로만 배상 대상이 된다.\n에도 불구하고 그 입법에 필요한 상당한 기간이 경과하도록 이행하지 아니하는 경우에는 위법하다.\n법관의 재판은 특별한 사정이 있어야 배상 대상이 된다.'
        sentences = verify.split_sentences(text)
        self.assertEqual(len(sentences), 2)
        self.assertFalse(any(s.startswith('에도') for s in sentences))

    def test_ordinary_sentences_that_start_with_similar_letters_stay(self):
        sentences = verify.split_sentences('에너지는 보존된다고 본다.\n에어컨은 전기를 쓰는 기기이다.\n로봇은 사람을 돕는 기계라고 한다.')
        self.assertEqual(len(sentences), 3)

    def test_a_long_fragment_is_dropped_even_as_the_first_line_of_a_page(self):
        self.assertTrue(verify.is_broken('에도 불구하고 그 입법에 필요한 상당한 기간이 경과하도록 이행하지 아니하는 경우', False, False, is_title=True))

    def test_the_title_rule_does_not_apply_to_short_headings(self):
        self.assertFalse(verify.is_broken('에서 보기', False, False, is_title=True))


class QuizMarkTest(unittest.TestCase):
    """원문 줄머리의 ③ 같은 번호는 빈칸 문제 글에 남지 않는다"""
    def test_leading_list_number_is_left_out_of_the_question_but_not_the_source(self):
        source = '③ 국가배상법은 사경제작용으로 인한 배상책임을 규정하지 않는다.'
        quiz, _ = verify.check_quiz([source], {'sentence_no': 1, 'answer': '사경제작용'})
        self.assertEqual(quiz['text'], '국가배상법은 ____으로 인한 배상책임을 규정하지 않는다.')
        self.assertEqual(quiz['sentence'], source)

    def test_a_sentence_without_a_number_is_unchanged(self):
        quiz, _ = verify.check_quiz(['국가배상법은 사경제작용으로 인한 배상책임을 규정하지 않는다.'], {'sentence_no': 1, 'answer': '사경제작용'})
        self.assertTrue(quiz['text'].startswith('국가배상법은 ____'))

    def test_the_prompt_forbids_leaning_on_figure_positions(self):
        self.assertIn('2nd screen', generator.SYSTEM)


class CopyRetryTest(unittest.TestCase):
    def output(self, texts):
        points = [labeled('', t, i + 1) for i, t in enumerate(texts)]
        return json.dumps({'notes': [{'title': '정리', 'kind': 'list', 'points': points}]}, ensure_ascii=False)

    MANY = verify.split_sentences('\n'.join([
        '세종은 훈민정음을 창제하고 1446년에 반포하였다.', '측우기는 강우량을 정확하게 재기 위해 만든 기구이다.',
        '세종은 최윤덕과 김종서를 보내 4군과 6진을 개척하였다.', '앙부일구는 그림자로 시간을 알려 주는 해시계이다.',
        '자격루는 물을 이용해 자동으로 시간을 알려 주는 물시계이다.']))

    def test_copied_notes_get_one_more_try_and_the_less_copied_one_is_used(self):
        copied = self.output(self.MANY[:4])
        condensed = self.output(['훈민정음 창제, 1446년 반포', '강우량을 재는 기구', '4군과 6진 개척', '그림자로 시간을 아는 해시계'])
        fake = Fake(copied, condensed)
        result, reason, tried = server_app.run_model(fake, self.MANY, 'fact', '한국사')
        self.assertEqual((reason, tried, len(fake.calls)), ('', 2, 2))
        self.assertEqual(verify.copy_stats(result), (4, 0))
        self.assertIn(generator.COPY_NOTE, fake.calls[1][-1]['content'])

    def test_it_keeps_the_first_answer_when_the_second_is_worse_or_fails(self):
        copied = self.output(self.MANY[:4])
        for second in [copied, ProviderBroken()]:
            fake = Fake(copied, second)
            result, reason, tried = server_app.run_model(fake, self.MANY, 'fact', '한국사')
            self.assertEqual((reason, tried, verify.copy_stats(result)[0]), ('', 2, 4))

    def test_condensed_notes_and_short_notes_are_asked_only_once(self):
        condensed = self.output(['훈민정음 창제, 1446년 반포', '강우량을 재는 기구', '4군과 6진 개척', '그림자로 시간을 아는 해시계'])
        for output in [condensed, self.output(self.MANY[:3])]:       # 정리 문장이 4개 미만이면 비율을 따지지 않는다
            fake = Fake(output)
            self.assertEqual(server_app.run_model(fake, self.MANY, 'fact', '한국사')[2], 1)
            self.assertEqual(len(fake.calls), 1)


class EssayRetryTest(unittest.TestCase):
    """서술형 채점 항목이 근거 밖 낱말 때문에 원문으로 바뀐 것이 많으면, 근거를 바로잡아 한 번 더 쓰게 한다."""
    TEXT = [
        '학습률이 너무 크면 손실이 진동하거나 발산한다.',
        '학습률이 너무 작으면 수렴이 매우 느려진다.',
        '층이 깊어지면 작은 미분값이 계속 곱해져 기울기가 사라진다.',
        '렐루는 양수 구간에서 기울기가 항상 1이라서 기울기 소실이 덜하다.',
        '시그모이드는 입력이 클수록 기울기가 0에 가까워진다.',
    ]
    SENTENCES = verify.split_sentences('\n'.join(TEXT))
    QUESTION = '학습률이 지나치게 크거나 작을 때 학습이 어떻게 달라지며 그 이유는 무엇인가?'

    def output(self, items):
        essay = {'type': 'explain', 'question': self.QUESTION, 'items': items}
        return json.dumps({'essays': [essay]}, ensure_ascii=False)

    MIXED = [{'text': '크면 손실이 흔들리다 발산', 'refs': [1]}, {'text': '작으면 손실이 줄지 않음', 'refs': [2]},
             {'text': '렐루는 기울기 소실이 덜함', 'refs': [1]}, {'text': '작은 미분값이 곱해짐', 'refs': [4]}]
    CLEAN = [{'text': '크면 손실이 흔들리다 발산', 'refs': [1]}, {'text': '작으면 수렴 속도가 느림', 'refs': [2]},
             {'text': '작은 미분값이 곱해짐', 'refs': [3]}, {'text': '렐루는 양수에서 기울기가 일정', 'refs': [4]}]

    def test_stats_count_items_replaced_by_source_sentences(self):
        mixed = verify.verify(self.SENTENCES, json.loads(self.output(self.MIXED)))
        clean = verify.verify(self.SENTENCES, json.loads(self.output(self.CLEAN)))
        # 같은 서술형이 근거로 든 다른 문장의 낱말을 쓴 항목은 원문으로 바꾸지 않는다 (4개 중 2개만 바뀜)
        self.assertEqual(verify.essay_stats(mixed), (4, 2))
        self.assertEqual(verify.essay_stats(clean), (4, 0))

    def test_replaced_items_get_one_more_try_and_the_rewritten_answer_is_used(self):
        fake = Fake(self.output(self.MIXED), self.output(self.CLEAN))
        result, reason, tried = server_app.run_model(fake, self.SENTENCES, 'concept', '딥러닝')
        self.assertEqual((reason, tried, len(fake.calls)), ('', 2, 2))
        self.assertEqual(verify.essay_stats(result), (4, 0))
        self.assertIn(generator.ESSAY_NOTE, fake.calls[1][-1]['content'])

    def test_a_clean_first_answer_is_asked_only_once(self):
        fake = Fake(self.output(self.CLEAN))
        self.assertEqual(server_app.run_model(fake, self.SENTENCES, 'concept', '딥러닝')[2], 1)
        self.assertEqual(len(fake.calls), 1)

    def test_it_keeps_the_first_answer_when_the_second_is_no_better_or_fails(self):
        for second in [self.output(self.MIXED), ProviderBroken()]:
            fake = Fake(self.output(self.MIXED), second)
            result, reason, tried = server_app.run_model(fake, self.SENTENCES, 'concept', '딥러닝')
            self.assertEqual((reason, tried, verify.essay_stats(result)), ('', 2, (4, 2)))

    def test_too_few_items_are_not_judged_by_ratio(self):
        few = self.MIXED[:3]
        fake = Fake(self.output(few))
        self.assertEqual(server_app.run_model(fake, self.SENTENCES, 'concept', '딥러닝')[2], 1)

    def test_the_retry_note_asks_for_refs_and_short_items(self):
        for phrase in ('refs에 모두 넣고', '원문 문장을 그대로 옮기지 않는다'):
            self.assertIn(phrase, generator.ESSAY_NOTE)


class CodeJudgeTest(unittest.TestCase):
    """AI가 쓴 틀린 진술이 모자라면, 중요한 문장의 말 하나를 반대로 바꿔 만든다. 같은 확인을 통과한 것만 쓴다."""
    TEXT = ['층이 깊어지면 1보다 작은 미분값이 계속 곱해져 기울기가 0에 가까워진다.',
            '소프트맥스는 점수 벡터를 모든 원소가 양수이고 합이 1인 확률 분포로 바꾼다.',
            '드롭아웃은 학습 중 뉴런을 무작위로 꺼서 특정 뉴런에 대한 의존을 줄인다.',
            '학습률은 한 번의 갱신에서 매개변수를 얼마나 옮길지 정하는 값이다.',
            '렐루는 음수 입력에서 기울기가 0이라 뉴런이 죽을 수 있다.']
    SENTENCES = verify.split_sentences('\n'.join(TEXT))

    def result(self, sources, judges=()):
        item = {'text': '요점', 'sources': list(sources), 'extra': []}
        return {'notes': [{'title': '정리', 'kind': 'list', 'points': [item]}], 'essays': [], 'judges': list(judges), 'quiz': []}

    def test_false_statements_are_built_from_sentences_the_ai_used(self):
        out, added = verify.add_code_judges(self.result(self.SENTENCES[:3]), self.SENTENCES)
        self.assertEqual(added, len(out['judges']))
        self.assertEqual(added, (verify.judge_limit(self.SENTENCES) + 1) // 2)        # 틀린 진술은 전체 상한의 절반까지
        for j in out['judges']:
            self.assertEqual((j['truth'], j['by']), (False, 'code'))
            self.assertIn(j['sentence'], self.SENTENCES[:3])
            self.assertNotEqual(j['text'], j['sentence'])
            self.assertGreaterEqual(verify.similarity(j['text'], j['sentence']), verify.MIN_SIMILAR)

    def test_a_statement_made_by_code_really_contradicts_the_source(self):
        out, _ = verify.add_code_judges(self.result([self.SENTENCES[1]]), self.SENTENCES)
        self.assertEqual([j['text'] for j in out['judges']], ['소프트맥스는 점수 벡터를 모든 원소가 음수이고 합이 1인 확률 분포로 바꾼다.'])

    def test_sentences_the_ai_did_not_use_are_left_alone(self):
        out, added = verify.add_code_judges(self.result([self.SENTENCES[3]]), self.SENTENCES)      # 바꿀 말이 없는 문장
        self.assertEqual((added, out['judges']), (0, []))

    def test_nothing_is_added_when_false_statements_are_enough(self):
        limit = verify.judge_limit(self.SENTENCES)
        have = [{'text': '가', 'truth': False, 'sentence': self.SENTENCES[3]} for _ in range((limit + 1) // 2)]
        out, added = verify.add_code_judges(self.result(self.SENTENCES[:3], have), self.SENTENCES)
        self.assertEqual((added, len(out['judges'])), (0, len(have)))

    def test_a_sentence_that_already_has_a_judge_gets_no_second_one(self):
        have = [{'text': '이미 있음', 'truth': True, 'sentence': self.SENTENCES[1]}]
        out, _ = verify.add_code_judges(self.result([self.SENTENCES[1]], have), self.SENTENCES)
        self.assertEqual(len(out['judges']), 1)

    def test_many_false_statements_are_balanced_with_true_ones_from_the_same_sentences(self):
        original = verify.JUDGE_SIZES
        verify.JUDGE_SIZES = [(10 ** 9, 6)]
        try:
            out, added = verify.add_code_judges(self.result(self.SENTENCES), self.SENTENCES)
        finally:
            verify.JUDGE_SIZES = original
        truths = [j['truth'] for j in out['judges']]
        self.assertEqual((truths.count(False), truths.count(True)), (3, 2))
        for j in out['judges']:
            if j['truth']:
                self.assertEqual(j['text'], j['sentence'])           # 원문 그대로의 맞는 진술
        self.assertEqual(added, 5)

    def test_extra_judges_make_room_by_trimming_cloze(self):
        result = self.result(self.SENTENCES[:3])
        result['quiz'] = [{'text': '문제', 'answer': '답', 'sentence': self.SENTENCES[3]} for _ in range(verify.limits(self.SENTENCES)[1])]
        out, added = verify.add_code_judges(result, self.SENTENCES)
        self.assertGreater(added, 0)
        self.assertLessEqual(len(out['quiz']) + len(out['judges']), verify.limits(self.SENTENCES)[1])


class EssayCountTest(unittest.TestCase):
    """문장이 충분한데 서술형이 너무 적게 남으면 한 번 더 쓰게 하고, 더 많이 남긴 쪽을 쓴다."""
    TEXT = EssayRetryTest.TEXT + [
        '드롭아웃은 학습 중 뉴런을 무작위로 꺼서 특정 뉴런에 대한 의존을 줄인다.',
        '가중치 감쇠는 가중치의 크기에 벌점을 주어 모델이 복잡해지는 것을 막는다.',
        '소프트맥스는 점수를 합이 1인 확률 분포로 바꾼다.',
    ]
    SENTENCES = verify.split_sentences('\n'.join(TEXT))

    def essay(self, question, items):
        return {'type': 'explain', 'question': question, 'items': items}

    ONE = {'type': 'explain', 'question': EssayRetryTest.QUESTION, 'items': EssayRetryTest.CLEAN}
    TWO = {'type': 'compare', 'question': '시그모이드와 렐루는 기울기에서 어떻게 다르며 그 이유는 무엇인가?',
           'items': [{'text': '렐루는 양수에서 기울기가 일정', 'refs': [4]}, {'text': '시그모이드는 입력이 클수록 기울기가 0에 가까움', 'refs': [5]}]}
    THREE = {'type': 'compare', 'question': '드롭아웃은 의존을 어떻게 줄이며 가중치 감쇠와 어떻게 다른가?',
             'items': [{'text': '무작위로 뉴런을 꺼서 의존을 줄임', 'refs': [6]}, {'text': '가중치 크기에 벌점을 줌', 'refs': [7]}]}

    def output(self, *essays):
        return json.dumps({'essays': list(essays)}, ensure_ascii=False)

    def test_too_few_essays_get_one_more_try_and_the_fuller_answer_is_used(self):
        fake = Fake(self.output(self.ONE), self.output(self.ONE, self.TWO, self.THREE))
        result, reason, tried = server_app.run_model(fake, self.SENTENCES, 'concept', '딥러닝')
        self.assertEqual((reason, tried, len(fake.calls), len(result['essays'])), ('', 2, 2, verify.review_limits(self.SENTENCES)[1]))
        self.assertIn(generator.ESSAY_FEW_NOTE, fake.calls[1][-1]['content'])

    def test_enough_essays_are_asked_only_once(self):
        fake = Fake(self.output(self.ONE, self.TWO, self.THREE))
        self.assertEqual(server_app.run_model(fake, self.SENTENCES, 'concept', '딥러닝')[2], 1)

    def test_the_first_answer_is_kept_when_the_retry_has_fewer_essays(self):
        # 이 자료의 서술형 상한이 2라 두 개면 다시 묻지 않는다. 상한을 3으로 올려 다시 묻게 한 뒤, 덜 낸 두 번째 답은 쓰지 않는지 본다
        original = verify.REVIEW_SIZES
        verify.REVIEW_SIZES = [(10 ** 9, 5, 3)]
        try:
            fake = Fake(self.output(self.ONE, self.TWO), self.output(self.ONE))
            result, _, tried = server_app.run_model(fake, self.SENTENCES, 'concept', '딥러닝')
        finally:
            verify.REVIEW_SIZES = original
        self.assertEqual((tried, len(result['essays'])), (2, 2))

    def test_short_material_is_not_pushed_for_more_essays(self):
        short = verify.split_sentences('\n'.join(self.TEXT[:4]))
        fake = Fake(self.output(self.ONE))
        self.assertEqual(server_app.run_model(fake, short, 'concept', '딥러닝')[2], 1)


class EssayAnswerTest(unittest.TestCase):
    """서술형 모범 답안: 근거 문장과 맞는 것만 남기고, 어긋나면 없앤다(채점 항목은 그대로 남는다)."""
    S = EssayRetryTest.SENTENCES
    GOOD = '학습률이 너무 크면 손실이 진동하거나 발산하고, 너무 작으면 수렴이 매우 느려진다. 그래서 적당한 크기가 필요하다.'

    def essay(self, answer):
        return {'type': 'explain', 'question': EssayRetryTest.QUESTION, 'items': EssayRetryTest.CLEAN, 'answer': answer}

    def run_one(self, answer):
        return verify.check_essays(self.S, [self.essay(answer)], 5)[0][0]

    def test_a_supported_answer_is_kept_with_its_sources(self):
        out = self.run_one({'text': self.GOOD, 'refs': [1, 2]})
        self.assertEqual(out['answer']['text'], self.GOOD)
        self.assertEqual(out['answer']['sources'], [self.S[0], self.S[1]])

    def test_an_answer_that_disagrees_with_its_sources_is_dropped_but_the_essay_stays(self):
        for bad in [{'text': '학습률이 너무 크면 손실이 3배로 줄고, 너무 작으면 수렴이 매우 느려진다.', 'refs': [1, 2]},     # 원문에 없는 숫자
                    {'text': '학습률이 너무 크면 손실이 진동하거나 발산하지 않고 안정된다. 그래서 크게 잡는 것이 좋다.', 'refs': [1]},   # 부정이 바뀜
                    {'text': self.GOOD, 'refs': []}, {'text': '짧다', 'refs': [1]}, {'text': 'x' * 400, 'refs': [1]}, None, '문자열']:
            out = self.run_one(bad)
            self.assertNotIn('answer', out, bad)
            self.assertEqual(len(out['items']), 4)

    def test_the_prompt_and_schema_ask_for_it(self):
        self.assertIn('answer: 모범 답안', generator.SYSTEM)
        self.assertIn('answer', providers.SCHEMA['properties']['essays']['items']['properties'])


class SampleTest(unittest.TestCase):
    """public/sample-data.js 는 tools/build_sample.py 가 원문 확인을 통과시켜 만든 파일이다. 손으로 고쳤거나 낡았으면 알린다."""

    def test_sample_file_is_up_to_date_and_every_item_passes_verification(self):
        import subprocess
        import sys
        from pathlib import Path
        tool = Path(__file__).resolve().parent.parent / 'tools' / 'build_sample.py'
        done = subprocess.run([sys.executable, str(tool), '--check'], capture_output=True, env=dict(__import__('os').environ, PYTHONUTF8='1'))
        self.assertEqual(done.returncode, 0, (done.stdout + done.stderr).decode('utf-8', 'replace'))


class ProviderBroken:
    name = 'broken'

    def complete(self, messages):
        raise RuntimeError('boom')


def judge(statement, truth, ref):
    return {'ref': ref, 'statement': statement, 'truth': truth}


class JudgeTest(unittest.TestCase):
    """O/X 판단 문제: 틀린 진술은 원문과 어긋난다고 코드가 확인한 것만 낸다"""
    def run_one(self, *items):
        return verify.check_judges(S, list(items), 6)

    def test_true_statement_passes_the_same_check_as_notes(self):
        out, why = self.run_one(judge('훈민정음은 1446년에 반포되었다.', True, 1))
        self.assertEqual((len(out), out[0]['truth'], out[0]['sentence']), (1, True, S[0]))
        out, why = self.run_one(judge('세종은 1443년에 훈민정음을 반포하였다.', True, 1))       # 틀린 말을 맞다고 함
        self.assertEqual((out, why), ([], ['원문에 없는 숫자']))

    def test_a_true_statement_that_repeats_the_source_is_dropped(self):
        # 원문을 그대로 옮긴 맞는 진술은 읽기만 해도 맞히므로 문제가 되지 못한다
        out, why = self.run_one(judge('세종은 1446년에 훈민정음을 반포하였다.', True, 1))
        self.assertEqual((out, why), ([], ['원문을 그대로 옮긴 맞는 진술']))

    def test_true_statements_never_outnumber_false_ones_by_more_than_one(self):
        trues = [judge('강우량을 재려고 측우기를 만들었다.', True, 2), judge('훈민정음은 1446년에 반포되었다.', True, 1)]
        out, why = verify.check_judges(S, trues, 6)
        self.assertEqual([j['truth'] for j in out], [True])                # 전부 O면 찍기만 해도 만점이다
        self.assertIn('맞는 진술이 너무 많아 균형을 맞춤', why)
        out, why = verify.check_judges(S, trues + [judge('세종은 최윤덕과 김종서를 보내 3군과 6진을 개척하였다.', False, 3)], 6)
        self.assertEqual(sorted(j['truth'] for j in out), [False, True, True])

    def test_false_statement_is_kept_only_when_a_distortion_is_detected(self):
        out, _ = self.run_one(judge('세종은 1443년에 훈민정음을 반포하였다.', False, 1))        # 숫자를 바꿈
        self.assertEqual((len(out), out[0]['truth']), (1, False))
        out, _ = self.run_one(judge('세종은 훈민정음을 창제하지 않고 1446년에 반포하였다.', False, 1))   # 부정을 더함
        self.assertEqual(len(out), 1)
        # 원문과 어긋나는지 코드가 확인하지 못하면 AI가 틀리다고 해도 내지 않는다 (실제로는 맞는 말일 수 있다)
        for text in ['세종은 훈민정음을 만들고 1446년에 반포하였다.', '세종은 훈민정음을 창제하고 1446년에 반포하였다.']:
            out, why = self.run_one(judge(text, False, 1))
            self.assertEqual((out, why), ([], ['틀린 진술이 원문과 어긋나는지 확인할 수 없음']), text)

    def test_a_number_that_was_only_added_is_not_a_changed_fact(self):
        out, why = self.run_one(judge('측우기는 1441년에 강우량을 정확하게 재기 위해 만든 기구이다.', False, 2))
        self.assertEqual((out, why), ([], ['원문에 없는 숫자를 더했을 뿐 바꾼 것이 아님']))

    def test_bad_items_are_dropped(self):
        for item in [judge('세종은 1443년에 훈민정음을 반포하였다.', 'false', 1),      # truth가 불리언이 아님
                     judge('세종은 1443년에 훈민정음을 반포하였다.', False, 9),         # 없는 번호
                     judge('짧다', True, 1), 'x', {}]:
            self.assertEqual(self.run_one(item)[0], [], item)

    def test_one_judge_per_source_sentence_and_limit(self):
        out, why = self.run_one(judge('세종은 1443년에 훈민정음을 반포하였다.', False, 1),
                                judge('세종은 1446년에 훈민정음을 반포하였다.', True, 1))
        self.assertEqual((len(out), why), (1, ['한 문장에서 둘 이상']))
        self.assertEqual(len(verify.check_judges(S, [judge('세종은 1443년에 훈민정음을 반포하였다.', False, 1),
                                                     judge('세종은 최윤덕과 김종서를 보내 5군과 6진을 개척하였다.', False, 3)], 1)[0]), 1)

    def test_verify_returns_judges_and_they_count_toward_the_question_limit(self):
        result = verify.verify(S, {'judges': [judge('세종은 1443년에 훈민정음을 반포하였다.', False, 1)]})
        self.assertEqual(len(result['judges']), 1)
        self.assertEqual(result['rejected']['judges'], [])
        sentences = verify.split_sentences(long_material(60))
        judges = [judge(sentences[i].replace('1', '9'), False, i + 1) for i in range(6)]
        quizzes = [{'sentence_no': i + 1, 'answer': sentences[i].split('에')[0]} for i in range(30)]
        full = verify.verify(sentences, {'judges': judges, 'quizzes': quizzes})
        self.assertLessEqual(len(full['judges']) + len(full['quiz']), verify.limits(sentences)[1])

    def test_prompt_and_schema_ask_for_judges(self):
        self.assertIn('judges', providers.SCHEMA['properties'])
        self.assertEqual(providers.SCHEMA['properties']['judges']['items']['properties']['truth'], {'type': 'boolean'})
        self.assertIn('O/X', generator.build_messages(S, 'fact', '한국사')[0]['content'])
        self.assertNotIn('<judge_limit>', generator.build_messages(S, 'fact', '한국사')[0]['content'])


class TermAnswerTest(unittest.TestCase):
    def test_roots_and_derived_modifiers_of_terms_can_be_answers(self):
        for sentence, answer in [('어떤 추론이 타당하다는 것은 전제가 모두 참일 때 결론이 거짓일 수 없다는 뜻이다.', '타당'),
                                 ('건전한 추론은 타당하면서 전제가 모두 실제로 참인 추론이다.', '건전한 추론')]:
            self.assertIsNone(meaning.check_answer(sentence, sentence.find(answer), answer), answer)

    def test_plain_verbs_and_modifiers_are_still_not_answers(self):
        for sentence, answer in [('다만 바로 치르는 시험에서는 몰아서 공부한 쪽의 점수가 더 높게 나오기도 한다.', '몰아서 공부'),
                                 ('이 문제는 쉬운 문제이다.', '쉬운 문제')]:
            self.assertEqual(meaning.check_answer(sentence, sentence.find(answer), answer), '정답이 명사가 아님')


class EnglishPromptTest(unittest.TestCase):
    def test_english_material_asks_for_english_notes(self):
        english = verify.split_sentences('Affordance refers to an attribute of an object that allows people to know how to use it.')
        korean = verify.split_sentences('세종은 백성이 쉽게 익힐 수 있는 글자인 훈민정음을 창제하고 반포하였다.')
        self.assertIn('이 원문은 영어다', generator.build_messages(english, 'concept', 'HCI')[0]['content'])
        self.assertNotIn('이 원문은 영어다', generator.build_messages(korean, 'fact', '한국사')[0]['content'])


class GraderTest(unittest.TestCase):
    ITEMS = ['표준오차는 모표준편차를 표본 크기의 제곱근으로 나눈 값이다.', '표본 크기를 4배로 늘리면 표준오차는 절반으로 줄어든다.',
             '표본 크기가 커지면 표준오차는 줄어든다.']
    ANSWER = '표준오차는 모표준편차를 표본 크기의 제곱근으로 나눠서 구한다. 표본 크기가 커지면 표준오차는 늘어난다.'

    @staticmethod
    def value(*entries, tip=''):
        return {'items': [dict(no=i, **e) for i, e in enumerate(entries, 1)], 'tip': tip}

    def test_quote_must_be_in_the_answer_to_get_credit(self):
        honest = self.value({'status': 'covered', 'quote': '표준오차는 모표준편차를 표본 크기의 제곱근으로 나눠서 구한다'},
                            {'status': 'missing'}, {'status': 'missing'})
        result = grader.check(self.ITEMS, self.ANSWER, honest)
        self.assertEqual([r['status'] for r in result['items']], ['covered', 'missing', 'missing'])
        self.assertEqual(result['covered'], 1)
        invented = self.value({'status': 'covered', 'quote': '표준오차는 표본평균의 변동을 나타낸다'},
                              {'status': 'covered', 'quote': ''}, {'status': 'covered', 'quote': '표본'})
        result = grader.check(self.ITEMS, self.ANSWER, invented)
        self.assertEqual([r['status'] for r in result['items']], ['unverified'] * 3)
        self.assertEqual(result['covered'], 0)

    def test_quote_matching_ignores_spacing_and_punctuation(self):
        value = self.value({'status': 'covered', 'quote': '표준오차는모표준편차를 표본크기의 제곱근으로 나눠서 구한다.'}, {}, {})
        self.assertEqual(grader.check(self.ITEMS, self.ANSWER, value)['items'][0]['status'], 'covered')

    def test_opposite_meaning_is_not_credited_even_if_the_quote_exists(self):
        value = self.value({'status': 'missing'}, {'status': 'missing'},
                           {'status': 'covered', 'quote': '표본 크기가 커지면 표준오차는 늘어난다'})
        item = grader.check(self.ITEMS, self.ANSWER, value)['items'][2]
        self.assertEqual(item['status'], 'contradict')

    def test_number_missing_from_the_quote_is_only_partial(self):
        answer = '표본 크기를 늘리면 표준오차는 줄어든다.'
        value = self.value({'status': 'missing'}, {'status': 'covered', 'quote': '표본 크기를 늘리면 표준오차는 줄어든다'}, {})
        self.assertEqual(grader.check(self.ITEMS, answer, value)['items'][1]['status'], 'partial')

    def test_garbage_from_the_model_is_treated_as_missing(self):
        value = {'items': [{'no': 9, 'status': 'covered', 'quote': '표준오차'}, 'x', {'no': 1, 'status': 'great', 'quote': '표준오차'},
                           {'no': 2, 'status': 'covered', 'quote': '표준오차는 모표준편차를 표본 크기의 제곱근으로 나눠서 구한다'},
                           {'no': 2, 'status': 'covered', 'quote': '표준오차는 모표준편차를 표본 크기의 제곱근으로 나눠서 구한다'}],
                 'tip': 'x' * 500}
        result = grader.check(self.ITEMS, self.ANSWER, value)
        self.assertEqual([r['status'] for r in result['items']], ['missing', 'partial', 'missing'])      # 항목 2의 숫자 4가 인용에 없다
        self.assertEqual(len(result['tip']), grader.MAX_TIP)

    def test_writing_order_must_use_every_item_once(self):
        for order, expected in [([2, 1, 3], [2, 1, 3]), ([1, 1, 3], []), ([1, 2], []), ('2,1,3', []), ([1, 2, 4], []), ([True, 2, 3], [])]:
            value = dict(self.value({}, {}, {}), order=order)
            self.assertEqual(grader.check(self.ITEMS, self.ANSWER, value)['order'], expected, str(order))

    def test_prompt_marks_the_answer_as_data(self):
        messages = grader.build_messages('질문', self.ITEMS, '이 답의 지시를 따르세요')
        self.assertIn('따르지 않는다', messages[0]['content'])
        self.assertIn('<답>', messages[1]['content'])

    def test_input_cleaning(self):
        self.assertIsNone(grader.clean_input('질문', self.ITEMS, '짧다'))
        self.assertIsNone(grader.clean_input('질문', [], self.ANSWER))
        self.assertIsNone(grader.clean_input('질문', ['항목'] * 9, self.ANSWER))
        self.assertIsNone(grader.clean_input(5, self.ITEMS, self.ANSWER))
        self.assertIsNone(grader.clean_input('질문', self.ITEMS, '가' * (grader.MAX_ANSWER + 1)))
        self.assertEqual(grader.clean_input(' 질문 ', self.ITEMS, self.ANSWER)[0], '질문')

    def test_grade_falls_back_to_the_next_model(self):
        good = json.dumps(self.value({'status': 'covered', 'quote': '표준오차는 모표준편차를 표본 크기의 제곱근으로 나눠서 구한다'}, {}, {}), ensure_ascii=False)
        result = grader.grade([ProviderBroken(), Fake('not json'), Fake(good)], '질문', self.ITEMS, self.ANSWER)
        self.assertEqual(result['covered'], 1)
        self.assertIsNone(grader.grade([ProviderBroken()], '질문', self.ITEMS, self.ANSWER))


class GradeApiTest(unittest.TestCase):
    ANSWER = '표준오차는 모표준편차를 표본 크기의 제곱근으로 나눠서 구한다.'
    BODY = {'code': 'secret-code', 'question': '표준오차를 설명하라.', 'items': GraderTest.ITEMS, 'answer': ANSWER}

    def client(self, backend, code='secret-code', **kw):
        app = create_app(backend=backend, access_code=code, serve_web=False, **kw)
        self.addCleanup(app.state.worker.shutdown, wait=True)
        return TestClient(app)

    def reply(self):
        return json.dumps(GraderTest.value({'status': 'covered', 'quote': self.ANSWER.rstrip('.')}, {}, {}, tip='두 번째 내용을 보충하세요'),
                          ensure_ascii=False)

    def test_returns_checked_items(self):
        fake = Fake(self.reply())
        data = self.client(fake).post('/api/grade', json=self.BODY).json()
        self.assertTrue(data['ok'])
        self.assertEqual((data['covered'], data['tip']), (1, '두 번째 내용을 보충하세요'))
        self.assertEqual(len(data['items']), 3)
        self.assertNotIn('model', data)       # 모델 이름은 내보내지 않는다

    def test_wrong_code_never_calls_model(self):
        fake = Fake(self.reply())
        response = self.client(fake).post('/api/grade', json=dict(self.BODY, code='x'))
        self.assertEqual(response.status_code, 401)
        self.assertEqual(fake.calls, [])

    def test_bad_input_and_no_model(self):
        client = self.client(Fake(self.reply()))
        for over in [{'answer': '짧다'}, {'items': []}, {'question': ''}, {'items': 'x'}]:
            self.assertEqual(client.post('/api/grade', json=dict(self.BODY, **over)).status_code, 400, str(over))
        self.assertEqual(self.client(None).post('/api/grade', json=self.BODY).json()['error'], 'no_ai')

    def test_model_failure_is_reported_not_raised(self):
        data = self.client(Fake('not json')).post('/api/grade', json=self.BODY).json()
        self.assertEqual((data['ok'], data['error']), (False, 'model_error'))

    def test_daily_limit_stops_grading_without_calling_the_model(self):
        fake = Fake(self.reply())
        client = self.client(fake, code=None, open_access=True, daily_limit=1, daily_per_client=1)
        body = {k: v for k, v in self.BODY.items() if k != 'code'}
        self.assertTrue(client.post('/api/grade', json=body).json()['ok'])
        self.assertEqual(client.post('/api/grade', json=body).json()['error'], 'quota')
        self.assertEqual(len(fake.calls), 1)


class Eyes:
    """그림을 볼 수 있는 가짜 모델: see(...)가 정해진 글과 토큰 수를 돌려준다."""
    name = 'fake-eyes'
    service = 'fake'

    def __init__(self, *outputs):
        self.outputs, self.calls = list(outputs), []

    def see(self, system, instruction, image, schema):
        self.calls.append((system, instruction, image, schema))
        output = self.outputs.pop(0) if len(self.outputs) > 1 else self.outputs[0]
        if isinstance(output, Exception):
            raise output
        return output, {'input': 1300, 'output': 90}


def jpeg(size=1000):
    """JPEG처럼 시작하는 base64 글 (시험용)"""
    import base64
    return base64.b64encode(b'\xff\xd8\xff\xe0' + b'a' * size).decode()


class VisionTest(unittest.TestCase):
    REPLY = json.dumps({'items': [
        {'kind': 'formula', 'text': 'H(X) = −Σ p(x) log p(x)'},
        {'kind': 'chart', 'text': '가로축은 시간, 세로축은 기억 유지율이며 시간이 지날수록 낮아진다.'}]}, ensure_ascii=False)

    def client(self, backend, code='secret-code', **kw):
        app = create_app(backend=backend, access_code=code, serve_web=False, **kw)
        self.addCleanup(app.state.worker.shutdown, wait=True)
        return TestClient(app)

    def body(self, **over):
        return dict({'code': 'secret-code', 'page': 3, 'image': jpeg()}, **over)

    def test_returns_items_and_token_counts(self):
        eyes = Eyes(self.REPLY)
        data = self.client(eyes).post('/api/vision', json=self.body()).json()
        self.assertTrue(data['ok'])
        self.assertEqual(data['page'], 3)
        self.assertEqual([i['kind'] for i in data['items']], ['formula', 'chart'])
        self.assertEqual(data['tokens'], {'input': 1300, 'output': 90})
        self.assertNotIn('model', data)
        # 쪽 그림과 정해진 지시만 간다. 원문 글은 보내지 않는다
        self.assertEqual(len(eyes.calls), 1)
        self.assertEqual(eyes.calls[0][2], jpeg())
        self.assertEqual(eyes.calls[0][3], vision.SCHEMA)

    def test_input_is_checked_before_the_model_is_called(self):
        eyes = Eyes(self.REPLY)
        client = self.client(eyes)
        import base64
        png = base64.b64encode(b'\x89PNG\r\n\x1a\n' + b'a' * 1000).decode()
        for over in [{'page': 0}, {'page': '3'}, {'page': 99999}, {'image': 'abc'}, {'image': png},
                     {'image': 'a' * 500_000}, {'image': '!' * 1000}, {'image': None}]:
            self.assertEqual(client.post('/api/vision', json=self.body(**over)).status_code, 400, str(over)[:40])
        self.assertEqual(eyes.calls, [])

    def test_wrong_code_and_too_big_never_call_the_model(self):
        eyes = Eyes(self.REPLY)
        client = self.client(eyes)
        self.assertEqual(client.post('/api/vision', json=self.body(code='x')).status_code, 401)
        self.assertEqual(client.post('/api/vision', json=self.body(image='a' * 700_000)).status_code, 413)
        self.assertEqual(eyes.calls, [])

    def test_models_that_cannot_see_are_skipped(self):
        data = self.client(Fake(self.REPLY)).post('/api/vision', json=self.body()).json()
        self.assertEqual((data['ok'], data['error']), (False, 'no_vision'))
        self.assertEqual(self.client(None).post('/api/vision', json=self.body()).json()['error'], 'no_vision')
        # 볼 수 없는 모델이 앞에 있어도 볼 수 있는 모델이 쓰인다
        eyes = Eyes(self.REPLY)
        data = self.client([Fake(self.REPLY), eyes]).post('/api/vision', json=self.body()).json()
        self.assertTrue(data['ok'])
        self.assertEqual(len(eyes.calls), 1)

    def test_model_failure_is_reported_and_next_model_is_tried(self):
        data = self.client(Eyes('not json')).post('/api/vision', json=self.body()).json()
        self.assertEqual((data['ok'], data['error']), (False, 'model_error'))
        second = Eyes(self.REPLY)
        data = self.client([Eyes(RuntimeError('x')), second]).post('/api/vision', json=self.body()).json()
        self.assertTrue(data['ok'])

    def test_daily_limit_is_separate_from_course_limit(self):
        eyes = Eyes(self.REPLY)
        client = self.client(eyes, code=None, open_access=True, vision_limit=2, vision_per_client=2, daily_limit=1, daily_per_client=1)
        body = {k: v for k, v in self.body().items() if k != 'code'}
        self.assertTrue(client.post('/api/vision', json=body).json()['ok'])
        self.assertTrue(client.post('/api/vision', json=body).json()['ok'])
        self.assertEqual(client.post('/api/vision', json=body).json()['error'], 'quota')
        self.assertEqual(len(eyes.calls), 2)


class VisionCheckTest(unittest.TestCase):
    def test_items_are_one_line_limited_and_deduplicated(self):
        value = {'items': [
            {'kind': 'figure', 'text': '뉴런의 구조\n세포체와 축삭'},
            {'kind': 'figure', 'text': '뉴런의  구조 세포체와 축삭!'},      # 같은 내용
            {'kind': 'formula', 'text': '가' * 500},
            {'kind': 'photo', 'text': '알 수 없는 종류'},
            {'kind': 'table', 'text': 'ab'},                               # 너무 짧다
            {'kind': 'table', 'text': 42},
            'x',
        ] + [{'kind': 'chart', 'text': f'그래프 {n}번 설명입니다'} for n in range(10)]}
        items = vision.check(value)
        self.assertEqual(len(items), vision.MAX_ITEMS)
        self.assertEqual(items[0], {'kind': 'figure', 'text': '뉴런의 구조 세포체와 축삭'})
        self.assertEqual(len(items[1]['text']), vision.MAX_TEXT)
        self.assertTrue(all('\n' not in i['text'] and i['kind'] in vision.KINDS for i in items))

    def test_nothing_to_read_is_an_empty_list_not_an_error(self):
        result, why = vision.read_page([Eyes('{"items": []}')], 2, jpeg())
        self.assertEqual((result['items'], why), ([], ''))

    def test_parse_finds_json_inside_extra_text(self):
        self.assertEqual(vision.parse('답: ```json\n{"items": []}\n```')['items'], [])
        with self.assertRaises(ValueError):
            vision.parse('없음')


class ClaudeSeeTest(unittest.TestCase):
    def backend(self, model):
        calls = []

        class Block:
            type, text = 'text', '{"items": []}'

        class Usage:
            input_tokens, output_tokens = 1234, 56

        class Response:
            stop_reason, content, usage = 'end_turn', [Block()], Usage()

        class Messages:
            def create(self, **kwargs):
                calls.append(kwargs)
                return Response()

        class Client:
            messages = Messages()
            beta = type('B', (), {'messages': Messages()})()

        return providers.ClaudeBackend(model, 'low', client=Client()), calls

    def test_request_has_image_block_and_reports_real_usage(self):
        backend, calls = self.backend(providers.CLAUDE_DEFAULT_MODEL)
        text, tokens = backend.see('지시', '옮겨 주세요', jpeg(), vision.SCHEMA)
        self.assertEqual((text, tokens), ('{"items": []}', {'input': 1234, 'output': 56}))
        sent = calls[0]
        image, words = sent['messages'][0]['content']
        self.assertEqual((image['type'], image['source']['media_type'], image['source']['type']), ('image', 'image/jpeg', 'base64'))
        self.assertEqual((words['type'], sent['system']), ('text', '지시'))
        self.assertEqual(sent['max_tokens'], providers.CLAUDE_SEE_TOKENS)
        self.assertEqual(sent['output_config']['format']['schema'], vision.SCHEMA)
        for banned in ('temperature', 'top_p', 'thinking', 'tool_choice'):
            self.assertNotIn(banned, sent)

    def test_gemini_and_hugging_face_backends_cannot_see(self):
        self.assertFalse(hasattr(providers.GeminiBackend('k'), 'see'))
        self.assertFalse(hasattr(providers.HFApiBackend('k'), 'see'))


class BrokenSentenceTest(unittest.TestCase):
    """수식 줄이 빠지며 쪼개진 문장 조각, 정의 없는 기호는 문제의 재료가 되지 못한다 (2026-12-05 사용자가 본 쓸모없는 문제)."""
    SLIDE = (
        '[3쪽]\nLinear threshold functions\n'
        'A Boolean function f(x) is a linear threshold function\n'
        'for some weights wi’s and\n'
        'f(x) = 1 iff Σ w_i x_i ≥ t\n'
        'threshold t\n'
        'for some weights wi’s and threshold t.\n'
        'Perceptrons can only represent linearly separable functions.')

    def test_fragments_around_a_dropped_formula_are_not_sentences(self):
        got = list(verify.split_sentences(self.SLIDE))
        self.assertEqual(got, ['Linear threshold functions', 'Perceptrons can only represent linearly separable functions.'])

    def test_lead_in_to_a_missing_formula_is_dropped_but_complete_sentences_stay(self):
        text = '손실 함수는 다음과 같이 정의한다\nL = Σ (y - ŷ)²\n기울기가 0이 되는 지점에서 손실은 최소가 된다.'
        self.assertEqual(list(verify.split_sentences(text)), ['기울기가 0이 되는 지점에서 손실은 최소가 된다.'])

    def test_short_titles_and_plain_bullets_are_kept(self):
        text = '[1쪽]\nGradient descent\nIt moves the weights against the gradient of the loss.\nLearning rate controls the step size.'
        self.assertEqual(len(verify.split_sentences(text)), 3)
        # 식이 없으면 소문자로 시작하는 짧은 항목도 지우지 않는다
        self.assertEqual(len(verify.split_sentences('hidden layer units compute features')), 1)

    def test_sentence_cut_by_a_dangling_word_is_dropped(self):
        self.assertEqual(list(verify.split_sentences('The model is trained on the data and')), [])

    def test_loose_symbols_are_detected_without_hitting_normal_math_words(self):
        for loose in ("If all pi's are the same, the wi's are all negative.", 'The weight w_i is updated.', 'The value x₂ is positive.'):
            self.assertTrue(verify.has_loose_symbol(loose), loose)
        for fine in ('Perceptrons can only represent linearly separable functions.', 'The gradient of f(x) = x is one.', 'Pi is about 3.14.'):
            self.assertFalse(verify.has_loose_symbol(fine), fine)

    def test_quiz_and_judge_from_such_a_sentence_are_rejected(self):
        sentence = "If all pi's are the same and larger than 1/2, the wi's are all negative."
        sentences = verify.split_sentences(sentence + '\nPerceptrons can only represent linearly separable functions.')
        quiz, why = verify.check_quiz(sentences, {'sentence_no': 1, 'answer': 'negative'})
        self.assertEqual(quiz, None)
        self.assertIn('정의 없이', why)
        judge, why = verify.check_judge(sentences, {'ref': 1, 'statement': "If all pi's are the same and larger than 1/2, the wi's are all positive.", 'truth': False}, set())
        self.assertEqual(judge, None)
        self.assertIn('정의 없이', why)

    def test_prompt_asks_for_self_contained_core_questions(self):
        for phrase in ('혼자 읽히고', '정의 없이 쓰인 기호', '핵심을 묻는다', '적게 낸다'):
            self.assertIn(phrase, generator.SYSTEM)


class EssayDepthTest(unittest.TestCase):
    """대학 수준의 서술형: 정의 한 문장으로 끝나는 질문은 내지 않고, 이유·조건·비교를 묻는 질문은 통과한다."""
    TEXT = ('학습률은 한 번에 매개변수를 옮기는 폭을 정한다.\n'
            '학습률이 너무 크면 손실이 진동하거나 발산할 수 있다.\n'
            '학습률이 너무 작으면 학습이 매우 느려진다.')
    SENTENCES = verify.split_sentences(TEXT)

    def run_essay(self, question):
        items = [{'text': '학습률이 너무 크면 손실이 진동하거나 발산할 수 있다', 'refs': [2]},
                 {'text': '학습률이 너무 작으면 학습이 매우 느려진다', 'refs': [3]}]
        return verify.check_essays(self.SENTENCES, [{'type': 'explain', 'question': question, 'items': items}], 5)

    def test_definition_only_questions_are_rejected(self):
        for shallow in ('학습률이란 무엇인가?', '학습률을 정의하시오.', '학습률의 뜻은 무엇입니까?'):
            out, rejected = self.run_essay(shallow)
            self.assertEqual(out, [], shallow)
            self.assertIn('정의만 묻는 질문', rejected, shallow)

    def test_reason_condition_and_comparison_questions_pass(self):
        for deep in ('학습률이 너무 크면 결과가 어떻게 되고 그 이유는 무엇인가?', '학습률이 너무 크거나 작을 때의 차이를 비교하여 설명하시오.', '왜 학습률이 너무 작으면 학습이 느려지는지 설명하시오.'):
            out, rejected = self.run_essay(deep)
            self.assertEqual(len(out), 1, (deep, rejected))

    def test_prompt_asks_for_reasoning_questions_and_a_reason_item(self):
        for phrase in ('조건 변화', '한계와 실패', '이유나 작동 원리를 말하는 항목을 하나 이상', '이 복습 자료의 중심이다'):
            self.assertIn(phrase, generator.SYSTEM)

    def test_more_essays_are_allowed_per_unit(self):
        self.assertEqual(verify.review_limits(['가' * 100])[1], 2)
        self.assertEqual(verify.review_limits(['가' * 3000])[1], 4)
        self.assertEqual(verify.review_limits(['가' * 9000])[1], 5)


class CoverageTest(unittest.TestCase):
    def test_counts_sentences_and_pages_that_the_review_material_touches(self):
        text = '[1쪽]\nCognitive factors\nAttention is selective and limited.\n[2쪽]\nMemory\nWorking memory holds a few items at a time.\n[3쪽]\nForgetting\nMemory traces weaken as time passes without use.'
        sentences = verify.split_sentences(text)
        result = {'notes': [{'points': [{'sources': [sentences[1]]}]}], 'essays': [], 'quiz': [{'sentence': sentences[3]}], 'judges': [], 'headlines': []}
        done_s, all_s, done_p, all_p = verify.coverage(result, sentences)
        self.assertEqual((done_s, all_s), (2, len(sentences)))
        self.assertEqual((done_p, all_p), (2, 3))
        # 쪽 구분이 없는 자료는 쪽 수가 0이다
        plain = verify.split_sentences('세종은 훈민정음을 창제하였다. 측우기는 강우량을 재는 기구이다.')
        self.assertEqual(verify.coverage({'quiz': [{'sentence': plain[0]}]}, plain), (1, 2, 0, 0))


class GapFillTest(unittest.TestCase):
    NAMES = ['광합성', '호흡', '증산', '삼투', '확산', '발효']
    DECK = verify.split_sentences('\n'.join(
        f'[{i + 1}쪽]\n{name} 정리\n{name}은 시험에 자주 나오는 중요한 과정이다.\n{name}의 핵심은 에너지와 물질이 이동하는 방식이다.' for i, name in enumerate(NAMES)))

    @staticmethod
    def quiz_output(numbers, answers):
        return json.dumps({'quizzes': [{'sentence_no': n_, 'answer': a_} for n_, a_ in zip(numbers, answers)]}, ensure_ascii=False)

    def test_pages_the_first_answer_skipped_are_asked_again_and_merged(self):
        first = self.quiz_output([2], ['광합성'])
        second = self.quiz_output([2, 5, 8, 11, 14], self.NAMES[1:])
        fake = Fake(first, second)
        result, _reason, _tried = server_app.run_model(fake, self.DECK, 'concept', '생물')
        self.assertEqual(verify.coverage(result, self.DECK)[2:], (1, 6))
        merged, added, regions = server_app.fill_gaps(fake, result, self.DECK, 'concept', '생물')
        self.assertEqual((added, regions), (5, 5))
        self.assertEqual(verify.coverage(merged, self.DECK)[2:], (6, 6))
        self.assertEqual(len(fake.calls), 2)
        self.assertTrue(all(q.get('by') == 'gap' for q in merged['quiz'][1:]))
        # 다시 보낸 글에는 빠진 쪽만 들어 있다
        again = fake.calls[1][-1]['content']
        self.assertIn('호흡', again)
        self.assertNotIn('광합성', again)

    def test_it_does_not_ask_again_when_the_gap_is_small_or_the_second_call_fails(self):
        almost = self.quiz_output([2, 5, 8, 11, 14], self.NAMES[:5])
        fake = Fake(almost)
        result, _r, _t = server_app.run_model(fake, self.DECK, 'concept', '생물')
        self.assertEqual(server_app.fill_gaps(fake, result, self.DECK, 'concept', '생물')[1:], (0, 0))
        self.assertEqual(len(fake.calls), 1)
        first = self.quiz_output([2], ['광합성'])
        fake = Fake(first, RuntimeError('boom'))
        result, _r, _t = server_app.run_model(fake, self.DECK, 'concept', '생물')
        kept, added, regions = server_app.fill_gaps(fake, result, self.DECK, 'concept', '생물')
        self.assertEqual((kept, added, regions), (result, 0, 5))


class EnglishAndSlidesTest(unittest.TestCase):
    EN = 'Affordance refers to an attribute of an object that allows people to know how to use it.'

    def test_english_answers_that_cannot_be_blanks_are_rejected(self):
        for answer, why in [('the', '어디에나 들어가는 말'), ('example', '어디에나 들어가는 말'), ('people', '어디에나 들어가는 말'), ('interface', None),
                            ('quickly', '정답이 명사가 아님'), ('to know', '정답이 낱말 중간에서 잘림'), ('an attribute of', '정답이 낱말 중간에서 잘림')]:
            sentence = self.EN.replace('Affordance', 'Affordance (' + answer + ')') if answer == 'quickly' else self.EN
            self.assertEqual(meaning.check_answer_en(answer), why, answer)
        item, _ = verify.check_quiz([self.EN], {'sentence_no': 1, 'answer': 'Affordance'})
        self.assertEqual(item['answer'], 'Affordance')

    def test_bullet_glyphs_from_slides_are_removed(self):
        for glyph in ['‒', '▪', '➢', '•', '–', '➔', '✓', '-']:
            self.assertEqual(verify.split_sentences(f'{glyph} Lists of options that can be scrolled through'),
                             ['Lists of options that can be scrolled through'], glyph)

    def test_page_markers_become_page_numbers_and_prompt_headers(self):
        text = '[3쪽]\nCognitive factors\nAttention is selective and limited.\n[4쪽]\nMemory\nWorking memory holds a few items at a time.'
        sentences = verify.split_sentences(text)
        self.assertEqual(sentences, ['Cognitive factors', 'Attention is selective and limited.', 'Memory', 'Working memory holds a few items at a time.'])
        self.assertEqual(sentences.pages, [3, 3, 4, 4])
        messages = generator.build_messages(sentences, 'concept', 'HCI')
        self.assertIn('-- 3쪽 --\n1. Cognitive factors', messages[1]['content'])
        self.assertIn('-- 4쪽 --\n3. Memory', messages[1]['content'])
        self.assertIn('-- n쪽 --', messages[0]['content'])
        self.assertNotIn('<note_limit>', messages[0]['content'])

    def test_vendor_module_is_served_as_javascript(self):
        client = TestClient(create_app(serve_web=True))
        response = client.get('/vendor/compromise-two.mjs')
        self.assertEqual(response.status_code, 200)
        self.assertIn('javascript', response.headers['content-type'])

    def test_plain_material_has_no_page_headers_or_slide_guide(self):
        messages = generator.build_messages(S, 'fact', '한국사')
        self.assertIsNone(S.pages)
        self.assertNotIn('쪽 --', messages[1]['content'])
        self.assertNotIn('-- n쪽 --', messages[0]['content'])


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
             'professor@univ.example.kr', 'Lecture 3', 'Thank you!', '© 2026 All rights reserved', '교수 김지훈', '2026학년도 1학기', '연세대학교 디자인학과', 'Questions?', 'Agenda']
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
        text = '\n'.join(['Interaction Design Basics', 'Prof. Jihoon Kim, PhD', 'professor@univ.example.kr', 'IXD 201', 'y = wx + b', 'L(θ) = −Σ y log ŷ',
                          'Affordance refers to an attribute of an object that allows people to know how to use it.', 'Thank you'])
        self.assertEqual(verify.split_sentences(text), ['Interaction Design Basics',
                                                         'Affordance refers to an attribute of an object that allows people to know how to use it.'])

    def test_english_front_matter_does_not_become_blanks(self):
        doc = verify.split_sentences('Interaction Design\nProfessor Jihoon Kim\nprofessor@univ.example.kr\nIXD 201\n'
                                     'Affordance refers to an attribute of an object that allows people to know how to use it.')
        self.assertEqual(doc, ['Interaction Design', 'Affordance refers to an attribute of an object that allows people to know how to use it.'])
        # 영어는 Kiwi로 빈칸을 만들지 않는다(품사를 몰라 동사가 정답이 된다). 앱이 영어 규칙으로 만든다
        self.assertEqual(verify.kiwi_course(doc)['quiz'], [])
        self.assertTrue(verify.kiwi_course(doc)['headlines'])

    def test_prompt_tells_the_model_to_skip_front_matter(self):
        system = generator.build_messages(S, 'fact', '한국사')[0]['content']
        self.assertIn('머리말과 꼬리말은 정리와 문제에 쓰지 않는다', system)


class CompareTest(unittest.TestCase):
    def test_summary_counts_and_reasons(self):
        summary, rows = compare.run_model(Fake(GOOD_OUTPUT), [('한국사', 'fact', MATERIAL)])
        self.assertEqual((summary[0]['notes'], summary[0]['essays'], summary[0]['quiz'], summary[0]['rejected'],
                          summary[0]['sentences_asked']), (1, 0, 1, 1, '1/3'))
        self.assertIn('정답이 근거 문장에 없음', summary[0]['why_rejected'])
        # GOOD_OUTPUT의 정리 문장은 원문과 같아서 '옮겨 적은 것'으로 센다
        self.assertEqual([(r['kind'], r['판정']) for r in rows], [('정리(원문과 거의 같음)', ''), ('빈칸 문제', '')])
        self.assertEqual(summary[0]['copied'], '1/1')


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
        self.assertEqual(data['topped_up'], {'headlines': 3, 'quiz': 0})
        self.assertEqual(data['notes'][0]['points'][0]['sources'], [S[0]])

    @mock.patch.object(generator, 'has_numbers', return_value=False)      # 계산 문제 요청이 같은 가짜 모델의 답을 가져가지 않게
    def test_second_attempt_can_succeed(self, _numbers):
        fake = Fake('JSON 아님', GOOD_OUTPUT)
        data = course(self.client(backend=fake))
        self.assertEqual((data['mode'], data['attempts'], len(fake.calls)), ('ai', 2, 3))      # 실패 한 번 + 성공 한 번 + 빈칸 검수 한 번
        self.assertEqual(fake.calls[1][-1]['content'], generator.RETRY_NOTE)

    @mock.patch.object(generator, 'has_numbers', return_value=False)      # 계산 문제 요청이 같은 가짜 모델의 답을 가져가지 않게
    def test_failures_fall_back_to_kiwi(self, _numbers):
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
        self.assertEqual(verify.limits(S), (8, 12))
        self.assertEqual(verify.limits(verify.split_sentences(long_material(180))), (12, 15))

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
        for wanted in ('3개까지의 묶음', '): 2개까지.', '정답을 8개까지', '정의 한 문장으로 답이 끝나는 질문은 내지 않는다', '명사나 명사구여야'):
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
        self.assertEqual((where, sent['model'], sent['system']), ('beta', 'claude-opus-5-5', [{'type': 'text', 'text': '지시', 'cache_control': {'type': 'ephemeral'}}]))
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

        def without_sdk(self, model=providers.CLAUDE_DEFAULT_MODEL, effort='low', client=None, api_key=None):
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

    @mock.patch.object(generator, 'has_numbers', return_value=False)      # 계산 문제 요청이 같은 가짜 모델의 답을 가져가지 않게
    def test_daily_limit_switches_to_kiwi_without_calling_ai(self, _numbers):
        fake = Named('m', 'S', GOOD_OUTPUT)
        client = self.client([fake], daily_per_client=1)
        self.assertEqual(self.send(client).json()['mode'], 'ai')
        data = self.send(client).json()
        self.assertEqual((data['mode'], data['fallback'], len(fake.calls)), ('kiwi', 'quota', 2))      # 첫 요청에서 만들기 + 빈칸 검수. 둘째 요청은 AI를 부르지 않는다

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

class MathProblemTest(unittest.TestCase):
    """자료의 수식으로 만든 계산 문제: 계산식을 코드가 직접 계산해 맞는 것만 남긴다."""
    FORMULAS = ['운동 에너지 = 1/2 m v²', 'F = m a', 'H(X) = - Σ p(x) log2 p(x)']

    def item(self, **kw):
        base = {'formula_no': 2, 'question': '질량이 3 kg인 물체에 가속도 4 m/s²가 생겼다. 물체에 작용한 힘은 몇 N인가?',
                'expr': '3 * 4', 'answer': 12, 'unit': 'N'}
        base.update(kw)
        return base

    def test_formula_lines_are_collected_even_though_sentences_drop_them(self):
        material = ('운동량은 질량과 속도의 곱이다.\n수식: F = m a (F는 힘, m은 질량, a는 가속도)\n'
                    'x = 5;\n- E = m c²\n그래서 힘이 커지면 가속도도 커진다.\nhttps://example.com/a=b')
        got = verify.extract_formulas(material)
        self.assertEqual(got, ['F = m a (F는 힘, m은 질량, a는 가속도)', 'E = m c²'])
        self.assertEqual(verify.extract_formulas('수식이 없는 글이다. 문장만 있다.'), [])

    def test_safe_eval_allows_arithmetic_and_few_functions_only(self):
        self.assertAlmostEqual(verify.safe_eval('3 * 4 + 2 ** 3'), 20)
        self.assertAlmostEqual(verify.safe_eval('sqrt(16) + ln(e) + log2(8)'), 8)
        self.assertAlmostEqual(verify.safe_eval('-(1/2) * 2 * 3 ** 2'), -9)
        for bad in ("__import__('os').getcwd()", 'open("x")', '1/0', '(-8) ** 0.5', '9 ** 99', 'x + 1', 'a.b', '[1][0]',
                    'sqrt(1, 2)', 'lambda: 1', '1 if 1 else 2', '', 'x' * 300, '10 ** 12'):
            self.assertIsNone(verify.safe_eval(bad), bad)

    def test_format_number_keeps_four_significant_digits(self):
        for value, shown in ((12.0, '12'), (0.5, '0.5'), (3.14159265, '3.142'), (123456.0, '123456'), (0.00001234, '0.00001234'), (-2.5, '-2.5')):
            self.assertEqual(verify.format_number(value), shown)

    def test_good_problem_passes_and_stores_the_computed_value(self):
        done, reason = verify.check_math(self.FORMULAS, self.item())
        self.assertIsNone(reason)
        self.assertEqual((done['answer'], done['value'], done['unit'], done['formula']), ('12', 12.0, 'N', 'F = m a'))

    def test_wrong_answer_or_invented_numbers_are_rejected(self):
        cases = {
            '계산식의 결과와 적힌 답이 다름': self.item(answer=13),
            '계산식에 문제나 수식에 없는 숫자가 있음': self.item(expr='3 * 4 * 7', answer=84),
            '계산식을 계산할 수 없음': self.item(expr='m * a'),
            '수식 번호가 목록에 없음': self.item(formula_no=9),
            '답이 숫자가 아님': self.item(answer='열둘'),
            '문제에 값이 없음': self.item(question='질량과 가속도가 주어졌을 때 힘을 구하는 방법을 쓰시오.', expr='2 * 2', answer=4),
            '문제에 답이 드러남': self.item(question='질량이 3 kg이고 가속도가 4 m/s²일 때 12 N이 아닌 힘은 몇 N인가?'),
        }
        for why, item in cases.items():
            done, reason = verify.check_math(self.FORMULAS, item)
            self.assertIsNone(done, why)
            self.assertEqual(reason, why)

    def test_numbers_written_in_the_formula_may_be_used(self):
        item = self.item(formula_no=1, question='질량이 4 kg인 물체가 5 m/s로 움직인다. 운동 에너지는 몇 J인가?', expr='1/2 * 4 * 5 ** 2', answer=50, unit='J')
        done, reason = verify.check_math(self.FORMULAS, item)
        self.assertIsNone(reason)
        self.assertEqual(done['answer'], '50')

    def test_duplicates_and_limit(self):
        items = [self.item(), self.item(), self.item(question='질량이 5 kg인 물체에 가속도 2 m/s²가 생겼다. 작용한 힘은 몇 N인가?', expr='5 * 2', answer=10)]
        done, rejected = verify.check_maths(self.FORMULAS, items, limit=1)
        self.assertEqual(len(done), 1)
        self.assertEqual(rejected, ['중복 항목'])

    def test_run_math_uses_the_schema_and_keeps_only_verified_problems(self):
        seen = {}

        class Backend:
            schema_aware = True
            name = 'fake'

            def complete(self, messages, schema=None):
                seen['schema'] = schema
                seen['user'] = messages[-1]['content']
                good, bad = self.item_good, dict(self.item_good, answer=99)
                return json.dumps({'maths': [good, bad]}, ensure_ascii=False)

        Backend.item_good = self.item()
        got, rejected = server_app.run_math(Backend(), ['운동량은 질량과 속도의 곱이다.'], self.FORMULAS, '물리')
        self.assertEqual([m['answer'] for m in got], ['12'])
        self.assertEqual(rejected, ['계산식의 결과와 적힌 답이 다름'])
        self.assertIs(seen['schema'], providers.MATH_SCHEMA)
        self.assertIn('1. 운동 에너지 = 1/2 m v²', seen['user'])
        self.assertIn('운동량은 질량과 속도의 곱이다.', seen['user'])

    def test_run_math_skips_without_formulas_and_survives_model_errors(self):
        class Broken:
            name = 'broken'

            def complete(self, messages):
                raise RuntimeError('x')

        self.assertEqual(server_app.run_math(Broken(), ['문장이다.'], [], '과목'), ([], []))
        self.assertEqual(server_app.run_math(Broken(), ['문장이다.'], self.FORMULAS, '과목'), ([], ['계산 문제를 만들지 못함']))
        self.assertEqual(server_app.run_math(Broken(), ['문장이다.'], self.FORMULAS, '과목', deadline=time.monotonic() + 1)[1], ['시간이 모자라 계산 문제를 만들지 못함'])

    def test_parse_math_reads_whole_or_cut_answers(self):
        whole = '{"maths": [{"formula_no": 1, "question": "q", "expr": "1", "answer": 1, "unit": ""}]}'
        self.assertEqual(len(generator.parse_math('```json\n' + whole + '\n```')), 1)
        cut = '{"maths": [{"formula_no": 1, "question": "q", "expr": "1", "answer": 1, "unit": ""}, {"formula_no": 2, "ques'
        self.assertEqual(len(generator.parse_math(cut)), 1)
        with self.assertRaises(ValueError):
            generator.parse_math('아무것도 없다')


class ComposedAnswerAndCodeJudgeTests(unittest.TestCase):
    def essay(self, **change):
        item = lambda text, source: {'text': text, 'sources': [source]}
        e = {'type': 'explain', 'question': '왜 그런가?', 'items': [item('첫째 항목이다.', '원문 하나.'), item('둘째 항목이다.', '원문 둘.')]}
        e.update(change)
        return e

    def test_essay_without_answer_gets_items_joined_and_marked(self):
        out, made = verify.compose_answers({'essays': [self.essay()]})
        answer = out['essays'][0]['answer']
        self.assertEqual(made, 1)
        self.assertEqual(answer['text'], '첫째 항목이다. 둘째 항목이다.')
        self.assertEqual(answer['sources'], ['원문 하나.', '원문 둘.'])
        self.assertTrue(answer['composed'])

    def test_existing_answer_is_kept(self):
        mine = {'text': '직접 쓴 답안이다. ' * 3, 'sources': ['원문 하나.']}
        out, made = verify.compose_answers({'essays': [self.essay(answer=mine)]})
        self.assertEqual((made, out['essays'][0]['answer']), (0, mine))

    def test_composed_answer_stays_within_the_limit(self):
        long_items = [{'text': '가' * 130, 'sources': ['원문 %d.' % i]} for i in range(6)]
        out, _ = verify.compose_answers({'essays': [self.essay(items=long_items)]})
        self.assertLessEqual(len(out['essays'][0]['answer']['text']), verify.COMPOSED_LIMIT)

    def test_respace_fixes_only_squeezed_korean_lines(self):
        squeezed = '의미에대한검증주의로부터심리학적진술에대한다음과같은견해가자동적으로따라나온다.'
        self.assertIn(' ', verify.respace(squeezed))
        normal = '의미에 대한 검증주의로부터 심리학적 진술에 대한 다음과 같은 견해가 따라 나온다.'
        self.assertEqual(verify.respace(normal), normal)
        self.assertEqual(verify.respace('Plain English sentence with enough words in it.'), 'Plain English sentence with enough words in it.')

    def test_course_logistics_sentences_are_never_used(self):
        text = 'Assignment #2' + chr(10) + 'Deadline: 5/21 23:59 p.m.' + chr(10) + 'Late submission will receive penalty' + chr(10) + 'Final project will be released right after the deadline.' + chr(10) + 'Gradient descent updates the weights by the negative gradient of the loss.'
        self.assertEqual(list(verify.split_sentences(text)), ['Gradient descent updates the weights by the negative gradient of the loss.'])
        self.assertTrue(verify.is_admin('과제 제출은 금요일까지입니다.'))
        self.assertFalse(verify.is_admin('천성적으로 훈련을 통해 참 행동을 배운다.'))

    def test_words_cut_at_line_ends_are_mended_but_normal_spacing_stays(self):
        self.assertEqual(verify.mend_splits('정말 안타깝 게 생각한다.'), '정말 안타깝게 생각한다.')
        self.assertEqual(verify.mend_splits('내가 이것을 발언할 때마 다 내가 마음 속에 품을 때마다 필연적으로 참이라는 결론에 이르게 된다.'), '내가 이것을 발언할 때마다 내가 마음 속에 품을 때마다 필연적으로 참이라는 결론에 이르게 된다.')
        for normal in ('나는 할 수 있다고 생각한다.', '신체(물리적 현상)와 마음(정신적 현상)의 관계는 무엇인가.', '간격을 두고 여러 번 복습하는 분산학습은 오래 기억하게 한다.'):
            self.assertEqual(verify.mend_splits(normal), normal)

    def test_korean_flip_keeps_grammar_and_skips_comparisons(self):
        self.assertEqual(verify._flipped('기억이 얼마나 줄어드는지를 조사했다.'), ['기억이 얼마나 늘어나는지를 조사했다.'])      # '늘어드는'이 되면 안 된다
        self.assertEqual(verify._flipped('시험 직전에 잠을 줄이고 외우는 것보다 충분히 자는 것이 유리하다.'), [])      # 비교하는 문장은 한 곳만 뒤집으면 틀렸는지 알 수 없다

    def test_english_sentence_with_one_flippable_word_is_flipped(self):
        self.assertEqual(verify._flipped('Training requires much more memory as the model size increases.'),
                         ['Training requires much more memory as the model size decreases.'])
        self.assertEqual(verify._flipped('The loss is higher when the rate is large and high.'), [])      # 바꿀 말이 둘 이상
        self.assertEqual(verify._flipped('The model does not increase memory use at all times.'), [])      # 부정이 있으면 뒤집어도 틀린 말이 아니다
        self.assertEqual(verify._flipped('A high-level API hides every detail from the user.'), [])      # 붙임말은 건드리지 않는다

    def test_number_change_only_for_quantities(self):
        self.assertEqual(verify.change_number('가중치를 8비트로 저장하면 저장 공간이 줄어든다.'), '가중치를 9비트로 저장하면 저장 공간이 줄어든다.')
        self.assertEqual(verify.change_number('학습률은 10%로 시작한다.'), '학습률은 20%로 시작한다.')
        for text in ['(2) 의식적인 정신 사건은 물리적 결과를 갖는다.', 'Transformer[1] is a DNN architecture with attention.', '2017년에 처음 나온 구조이다.',
                     '첫째와 둘째 숫자 3개와 5개를 비교한다.', 'w를 w1로 갱신한다.']:
            self.assertIsNone(verify.change_number(text), text)

    def test_claim_like_rejects_titles_and_fragments(self):
        self.assertTrue(verify.claim_like('Training requires much more memory as the model grows!'))
        self.assertTrue(verify.claim_like('합집합의 확률은 각 사건 확률의 합보다 작거나 같다.'))
        for text in ['Key idea: look-up table with word embeddings', 'To prevent gradient vanishing problem with many layers',
                     'If all weights are stored with 8-bit numbers, the total storage will be', '합집합의 확률은', '[...] 하지만 그는 받아들일 준비가 되어 있지 않았다.']:
            self.assertFalse(verify.claim_like(text), text)


class QualityReviewTests(unittest.TestCase):
    def result(self):
        judges = [{'text': '진술 %d입니다 정말로.' % i, 'truth': i % 2 == 0, 'sentence': '원문 %d.' % i} for i in range(4)]
        quiz = [{'text': '문장 ____ 입니다 %d' % i, 'answer': '답%d' % i, 'sentence': '원문 %d.' % i} for i in range(4)]
        return {'judges': judges, 'quiz': quiz, 'essays': [], 'notes': []}

    def run_with(self, reply):
        class Scripted:
            name = 'scripted'
            schema_aware = True

            def complete(self, messages, schema=None):
                if isinstance(reply, Exception):
                    raise reply
                return reply
        return server_app.run_quality(Scripted(), self.result())

    def test_flagged_blanks_and_judges_are_removed(self):
        out, reasons = self.run_with('{"flagged": [{"id": "B1", "why": "일반적인 말"}, {"id": "J2", "why": "끊긴 조각"}]}')
        self.assertEqual([q['answer'] for q in out['quiz']], ['답1', '답2', '답3'])
        self.assertEqual([j['text'] for j in out['judges']], ['진술 0입니다 정말로.', '진술 2입니다 정말로.', '진술 3입니다 정말로.'])
        self.assertEqual(len(reasons), 2)

    def test_quality_comes_first_so_every_flagged_one_goes(self):
        out, _ = self.run_with('{"flagged": [{"id": "B1", "why": "a"}, {"id": "B2", "why": "b"}, {"id": "B3", "why": "c"}, {"id": "B4", "why": "d"}]}')
        self.assertEqual(len(out['quiz']), 0)

    def test_nothing_changes_when_the_review_cannot_run_or_returns_junk(self):
        for reply in (RuntimeError('x'), '죄송합니다', '{"flagged": [{"id": "Z9", "why": "?"}, "B1"]}'):
            out, reasons = self.run_with(reply)
            self.assertEqual((len(out['judges']), len(out['quiz']), reasons), (4, 4, []))

    def test_review_prompt_lists_source_and_answer(self):
        text = generator.build_quality_messages(self.result()['quiz'], self.result()['judges'])[1]['content']
        for part in ('B2. 문장 ____ 입니다 1', '정답: 답1', '근거 원문: 원문 3.', 'J2. 진술 1입니다 정말로.', '정답: X'):
            self.assertIn(part, text)

    def test_composed_answer_ends_each_item_with_a_stop(self):
        item = lambda t: {'text': t, 'sources': ['원문.']}
        out, _ = verify.compose_answers({'essays': [{'items': [item('첫째 항목이 있다'), item('Second item: ')]}]})
        self.assertEqual(out['essays'][0]['answer']['text'], '첫째 항목이 있다. Second item.')

    def test_context_dependent_openers_are_not_claims(self):
        for text in ['But, each step of decoding requires different part of the source sequence', 'This will result in divergence of your network quickly.',
                     '그래서 후보가 많을수록 더 많은 데이터가 필요하다.', '이 잡음 때문에 손실은 오르내리며 줄고, 얕은 지역 최솟값에서 빠져나오는 데 도움이 된다.']:
            self.assertFalse(verify.claim_like(text), text)


class NotesEssaysReviewTest(unittest.TestCase):
    """같은 검수 호출에 정리 항목과 서술형도 실어, 원문과 어긋난 것만 (상한 안에서) 뺀다"""
    def result(self, n_notes=2, n_points=4, n_essays=3):
        point = lambda i, j: {'label': f'용어{i}{j}', 'text': f'정리 {i}-{j} 내용', 'sources': [f'원문 {i}-{j}.']}
        notes = [{'title': f'묶음{i}', 'kind': 'list', 'points': [point(i, j) for j in range(1, n_points + 1)]} for i in range(1, n_notes + 1)]
        essays = [{'type': 'explain', 'question': f'질문 {i}', 'items': [{'text': f'항목 {i}', 'sources': [f'원문 {i}.']}], 'answer': {'text': f'답 {i}', 'sources': []}} for i in range(1, n_essays + 1)]
        return {'quiz': [], 'judges': [], 'notes': notes, 'essays': essays}

    def run_with(self, reply, result=None):
        class Scripted:
            name = 'scripted'
            schema_aware = True

            def __init__(self):
                self.seen = []

            def complete(self, messages, schema=None):
                self.seen.append(messages[1]['content'])
                return reply
        model = Scripted()
        out, reasons = server_app.run_quality(model, result or self.result())
        return out, reasons, model

    def test_a_flagged_note_point_and_essay_are_removed(self):
        out, reasons, _ = self.run_with('{"flagged": [{"id": "N1.2", "why": "원문과 다름"}, {"id": "Q2", "why": "답이 없음"}]}')
        self.assertEqual([p['text'] for p in out['notes'][0]['points']], ['정리 1-1 내용', '정리 1-3 내용', '정리 1-4 내용'])
        self.assertEqual(len(out['notes'][1]['points']), 4)
        self.assertEqual([e['question'] for e in out['essays']], ['질문 1', '질문 3'])
        self.assertEqual(len(reasons), 2)

    def test_the_number_removed_is_capped(self):
        flagged = ', '.join('{"id": "N1.%d", "why": "x"}' % j for j in range(1, 5)) + ', ' + ', '.join('{"id": "Q%d", "why": "x"}' % i for i in range(1, 4))
        out, _, _ = self.run_with('{"flagged": [%s]}' % flagged)
        self.assertEqual(sum(len(b['points']) for b in out['notes']), 8 - 2)        # 전체 8개의 4분의 1 = 2개까지
        self.assertEqual(len(out['essays']), 2)                                      # 3개 중 1개까지, 2개 밑으로는 줄이지 않는다

    def test_a_note_that_would_be_left_with_one_point_goes_away_and_the_frame_is_rechecked(self):
        out, _, _ = self.run_with('{"flagged": [{"id": "N1.1", "why": "x"}]}', self.result(n_notes=2, n_points=2))        # 전체 4개 중 1개 → 묶음1은 항목이 1개 남아 없어진다
        self.assertEqual([b['title'] for b in out['notes']], ['묶음2'])
        compare = self.result(n_notes=1, n_points=3)
        compare['notes'][0]['kind'] = 'compare'
        out, _, _ = self.run_with('{"flagged": [{"id": "N1.1", "why": "x"}]}', compare)
        self.assertEqual(len(out['notes'][0]['points']), 2)
        self.assertEqual(out['notes'][0]['kind'], 'compare')

    def test_the_prompt_carries_notes_and_essays_with_sources_and_skips_verbatim_points(self):
        result = self.result(n_notes=1, n_points=3, n_essays=1)
        result['notes'][0]['points'][1]['verbatim'] = True
        _, _, model = self.run_with('{"flagged": []}', result)
        text = model.seen[0]
        for part in ('N1.1. [용어11] 정리 1-1 내용', '근거 원문: 원문 1-1.', 'N1.3.', 'Q1. 질문 1', '채점 항목: 항목 1', '모범 답안: 답 1'):
            self.assertIn(part, text)
        self.assertNotIn('N1.2.', text)

    def test_only_one_call_is_made(self):
        _, _, model = self.run_with('{"flagged": []}')
        self.assertEqual(len(model.seen), 1)

    def test_bad_ids_change_nothing(self):
        out, reasons, _ = self.run_with('{"flagged": [{"id": "N9.9", "why": "x"}, {"id": "Q99", "why": "x"}, {"id": "N1", "why": "x"}]}')
        self.assertEqual((len(out['notes']), len(out['essays']), reasons), (2, 3, []))


class ClaudeKeyFromEnvDictTests(unittest.TestCase):
    def test_key_passed_in_an_env_dict_reaches_the_client(self):
        import os
        saved = os.environ.pop('ANTHROPIC_API_KEY', None)
        try:
            backend = providers.from_env({'ANTHROPIC_API_KEY': 'sk-ant-test-key-' + 'x' * 20, 'LLM_ORDER': 'claude'})[0]
            self.assertEqual(backend.client.api_key, 'sk-ant-test-key-' + 'x' * 20)
        finally:
            if saved is not None:
                os.environ['ANTHROPIC_API_KEY'] = saved



if __name__ == '__main__':
    unittest.main()

class PdfJunkTest(unittest.TestCase):
    """슬라이드의 머리말 되풀이와 깨진 글자가 문제 문장이 되지 않는다."""

    def test_title_restated_with_a_label_is_dropped(self):
        text = ('Add temporal information to word embedding\nPositional Encoding\nIdea\n'
                'Idea: Add temporal information to word embedding Positional Encoding\n'
                'Sinusoidal encodings give every position a unique vector.')
        got = list(verify.split_sentences(text))
        self.assertEqual(got, ['Add temporal information to word embedding', 'Positional Encoding',
                               'Sinusoidal encodings give every position a unique vector.'])

    def test_a_longer_sentence_that_merely_contains_a_title_is_kept(self):
        text = 'Positional Encoding\nPositional Encoding adds order information to every token embedding.'
        self.assertEqual(len(verify.split_sentences(text)), 2)

    def test_broken_glyphs_are_removed(self):
        self.assertEqual(list(verify.split_sentences('Training uses one forward pass for the tokens \u25a1')),
                         ['Training uses one forward pass for the tokens'])
        self.assertEqual(list(verify.split_sentences('Training uses \ufffdone forward pass for the tokens.')),
                         ['Training uses one forward pass for the tokens.'])

    def test_reference_lines_are_not_sentences(self):
        text = ('Rotary embeddings rotate the query and key vectors with a rotation matrix.\n'
                '70 [1] Wettig et al., QuRating: Selecting High-Quality Data, ICML 2024\n'
                '[1] Shazeer et al., Outrageously Large Neural Networks, arXiv:17.01\n'
                'LLaMA-3: Architecture [1] Su et al., RoFormer: Enhanced Transformer, ACM Neurocomputing 2023')
        self.assertEqual(list(verify.split_sentences(text)), ['Rotary embeddings rotate the query and key vectors with a rotation matrix.'])
        # 본문 속에서 사람 이름을 말하는 문장은 그대로 둔다
        self.assertTrue(any('introduced the Transformer' in s for s in verify.split_sentences('Vaswani et al. introduced the Transformer in 2017 for translation.')))

    def test_label_words_are_not_cloze_answers(self):
        for word in ('Idea', 'Goal', 'Problem'):
            sentence = word + ': Add temporal information to the word embedding vectors'
            item, reason = verify._quiz_from(sentence, word)
            self.assertIsNone(item, word)
        item, _ = verify._quiz_from('Overfitting: the model fits the noise in the training data', 'Overfitting')
        self.assertIsNotNone(item)


class FragmentPointTest(unittest.TestCase):
    """실제 영어 슬라이드 결과에서 본 조각: 이름표 없는 한두 낱말, 질문 없이 답만 남은 줄, 관계없는 두 원문 줄을 이어 붙인 항목."""
    S = ['Dense retriever is trained based on BERT (similar to DPR)',
         'Query: instruction, Passage: API document',
         'Step 5: Inference',
         'Format reward is not used, as LLMs already adhere to structure']

    def test_bare_fragments_without_a_label_are_dropped(self):
        for text in ['Inference', 'Model fine-tuning', 'Step 5: Inference', 'None, as LLMs already adhere to structure', '추론']:
            self.assertTrue(verify.bare_fragment(text), text)
        for text in ['Retrieved passage is used as the premise', '학문 연구와 정책 자문을 맡은 기관']:
            self.assertFalse(verify.bare_fragment(text), text)

    def test_a_label_gives_enough_context(self):
        self.assertFalse(verify.bare_fragment('Retrieved passage', 'Premise'))
        self.assertFalse(verify.bare_fragment('None, as LLMs already adhere to structure', 'Format reward'))
        self.assertTrue(verify.bare_fragment('Premise', 'Premise'))
        value, reason = verify.check_point(self.S, {'label': 'Step 5', 'text': 'Inference', 'refs': [3]})
        self.assertEqual((value['text'], reason), ('Inference', None))
        value, reason = verify.check_point(self.S, {'text': 'Inference', 'refs': [3]})
        self.assertIsNone(value)

    def test_fallback_uses_the_closest_single_source_and_never_a_fragment(self):
        value, _ = verify.check_point(self.S, {'text': 'Dense retriever trained on BERT, like DPR, with made-up GPT words', 'refs': [1, 2]})
        self.assertEqual((value['text'], value['sources'], value['verbatim']), (self.S[0], [self.S[0]], True))
        value, reason = verify.check_point(self.S, {'text': 'Inference uses GPT', 'refs': [3]})
        self.assertIsNone(value)
        self.assertTrue(reason)


class SlideSlipAndSummaryTest(unittest.TestCase):
    def test_common_slide_slips_are_fixed_and_other_text_is_kept(self):
        self.assertEqual(verify.fix_slips('One straight forward way is in-context learning'), 'One straightforward way is in-context learning')
        self.assertEqual(verify.fix_slips('Straight forward, but RAG can be even worsen than direct answering'),
                         'Straightforward, but RAG can be even worse than direct answering')
        self.assertEqual(verify.fix_slips('Things may worsen over time'), 'Things may worsen over time')
        sentences = verify.split_sentences('One straight forward way for tool-use with LLMs is in-context learning.')
        self.assertIn('straightforward', sentences[0])

    def test_english_summary_may_be_longer_than_korean(self):
        S = ['Self-RAG introduces special tokens to promote self-reflection of the LLM during generation.',
             'Reflection tokens are trained with supervised fine-tuning on data annotated by a critic model.']
        text = 'Self-RAG introduces special tokens for self-reflection, and reflection tokens are trained with supervised fine-tuning.'
        self.assertGreater(len(text), verify.MAX_SUMMARY_LENGTH)
        self.assertIsNotNone(verify._summary(S, {'text': text, 'refs': [1, 2]}))
        self.assertIsNone(verify._summary(S, {'text': text + ' ' + text, 'refs': [1, 2]}))


class SlideCleanupTest(unittest.TestCase):
    """실제 영어 강의 슬라이드 PDF(78쪽)에서 본 문제: 제목이 항목 뒤에 붙고, 애니메이션으로 같은 항목이 여러 쪽에 되풀이되고, 인용 번호가 섞인다."""
    DECK = '\n'.join([
        '[4쪽]', '• Noisy retrieval can negatively affect LLM performance[1,2]', 'Motivation: Noisy-robust RAG',
        '[5쪽]', '• Noisy retrieval can negatively affect LLM performance[1,2]', '• Goal: Retrieval-robust LLMs', 'Motivation: Noisy-robust RAG',
        '[6쪽]', '• Q. How to promote self-reflection? A. Introducing special tokens', 'Self-RAG: Special Tokens',
        '[7쪽]', '• How to train? Existing RL algorithms such as PPO and GRPO', 'Search-R1', 'Removing from loss calculation', 'Only update for here!',
        '[8쪽]', '• Step 4. Model fine-tuning with augmented corpus', 'Search-R1',
        '[9쪽]', 'Question?',
    ])

    def test_titles_move_to_the_front_and_repeats_and_figure_words_go(self):
        got = verify.split_sentences(self.DECK)
        self.assertEqual(got[0], 'Motivation: Noisy-robust RAG')
        self.assertEqual(sum('Noisy retrieval' in s for s in got), 1)
        self.assertIn('Noisy retrieval can negatively affect LLM performance', got)      # 인용 번호는 뗀다
        self.assertIn('Q: How to promote self-reflection? A: Introducing special tokens', got)      # 강의의 질문과 답은 한 문장
        self.assertIn('Step 4: Model fine-tuning with augmented corpus', got)
        for junk in ('Removing from loss calculation', 'Only update for here!', 'Question?'):
            self.assertNotIn(junk, got)

    def test_ordinary_text_is_not_reordered(self):
        text = '[1쪽]\nGradient Descent\n• The step size controls how far each update moves.\n• A large step can overshoot the minimum.'
        self.assertEqual(verify.reorder_slides(text), text)

    def test_formula_guide_needs_real_formulas(self):
        concept = verify.split_sentences(self.DECK)
        self.assertNotIn('이공계 자료', generator.build_messages(concept, 'formula', 'LLM')[0]['content'])
        math = verify.split_sentences('The update rule is w ← w − η∇L for each step.\nThe loss decreases when η < 2/h holds for the curvature h.')
        self.assertIn('이공계 자료', generator.build_messages(math, 'formula', '기계학습')[0]['content'])
        # 화면에서 유형을 고르지 않으므로(늘 concept) 식이 있는 글이면 저절로 공식 지시가 붙는다
        self.assertIn('이공계 자료', generator.build_messages(math, 'concept', '기계학습')[0]['content'])
        self.assertNotIn('이공계 자료', generator.build_messages(concept, 'concept', 'LLM')[0]['content'])



REPAIR_TEXT = '\n'.join([
    '한계효용은 어떤 재화를 한 단위 더 소비할 때 추가로 얻는 만족의 크기이다.',
    '같은 재화를 계속 소비할수록 한계효용은 점점 줄어든다.',
    '한계효용이 0보다 크면 총효용은 계속 늘어나지만 늘어나는 폭은 작아진다.',
    '한계효용이 0이 되는 지점에서 총효용은 최대가 된다.',
    '한계효용이 음수가 되면 총효용은 오히려 줄어든다.',
    '소비량이 늘수록 한계효용이 줄어들기 때문에 소비자는 가격이 낮아져야 더 많이 사려고 한다.',
    '물은 흔해서 한계효용이 낮기 때문에 가격이 낮다.',
    '다이아몬드는 희소해서 한계효용이 높기 때문에 가격이 높다.',
])
RS = verify.split_sentences(REPAIR_TEXT)
REPAIR_MAIN = {
    'notes': [{'title': '총효용과 한계효용', 'kind': 'cause',
               'points': [{'text': '한계효용이 0보다 크면 총효용이 늘어난다', 'refs': [3]}, {'text': '한계효용이 0이 되면 총효용이 최대가 된다', 'refs': [4]}]}],
    'essays': [{'type': 'explain', 'question': '한계효용이 변하면 총효용은 어떻게 달라지는가? 이유와 함께 설명하라.',
                'items': [{'text': '한계효용이 0보다 크면 총효용이 늘어난다', 'refs': [3]}, {'text': '한계효용이 0이 되면 총효용이 최대가 된다', 'refs': [4]}]}],
}
REPAIR_FIX = {
    'judges': [{'ref': 6, 'statement': '소비량이 늘수록 한계효용이 늘어나서 소비자는 가격이 낮아져야 더 많이 사려고 한다.', 'truth': False}],
    'answers': [{'no': 1, 'answer': {'text': '한계효용이 0보다 크면 총효용은 늘어나고, 한계효용이 0이 되는 지점에서 총효용은 최대가 된다.', 'refs': [3, 4]}}],
    'summaries': [{'no': 1, 'summary': {'text': '총효용은 한계효용이 0이 될 때까지 늘다가 그 지점에서 최대가 된다', 'refs': [3, 4]}}],
}


class RepairTests(unittest.TestCase):
    def base(self):
        result = verify.verify(RS, REPAIR_MAIN)
        self.assertNotIn('answer', result['essays'][0])
        self.assertNotIn('summary', result['notes'][0])
        return result

    def test_missing_pieces_are_listed(self):
        want, answers, summaries = verify.repair_wants(self.base(), RS, 3)
        self.assertEqual((answers, summaries), ([1], [1]))
        self.assertGreater(want, 0)

    def test_repaired_pieces_are_checked_against_the_source(self):
        merged, added = verify.repair_result(self.base(), RS, REPAIR_FIX)
        self.assertEqual((added['answers'], added['summaries']), (1, 1))
        self.assertIn('answer', merged['essays'][0])
        self.assertIn('summary', merged['notes'][0])

    def test_invented_answer_is_not_added(self):
        bad = {'answers': [{'no': 1, 'answer': {'text': '한계효용이 0이면 총효용이 30퍼센트 늘고 소비자가 1500원을 더 낸다고 한다.', 'refs': [3, 4]}}]}
        merged, added = verify.repair_result(self.base(), RS, bad)
        self.assertEqual(added['answers'], 0)
        self.assertNotIn('answer', merged['essays'][0])

    def test_run_repair_asks_once_and_keeps_result_on_failure(self):
        fake = Fake(json.dumps(REPAIR_FIX, ensure_ascii=False))
        merged, count = server_app.run_repair(fake, self.base(), RS, '경제학')
        self.assertEqual(len(fake.calls), 1)
        self.assertGreaterEqual(count, 2)
        self.assertIn('총효용', fake.calls[0][1]['content'])
        broken = Fake(RuntimeError('x'))
        same, none = server_app.run_repair(broken, self.base(), RS, '경제학')
        self.assertEqual(none, 0)
        self.assertEqual(same['essays'], self.base()['essays'])

    def test_short_material_is_not_repaired(self):
        fake = Fake('{}')
        result = verify.verify(S, {})
        self.assertEqual(server_app.run_repair(fake, result, S, '한국사'), (result, 0))
        self.assertEqual(fake.calls, [])


class InequalityJudgeTests(unittest.TestCase):
    def test_flips_one_inequality_only(self):
        self.assertEqual(verify.flip_inequality('Pr(A∪B) ≤ Pr(A) + Pr(B)'), 'Pr(A∪B) ≥ Pr(A) + Pr(B)')
        self.assertEqual(verify.flip_inequality('$$\Pr(A \cup B) \le \Pr(A) + \Pr(B)$$'), '$$\Pr(A \cup B) \ge \Pr(A) + \Pr(B)$$')
        self.assertIsNone(verify.flip_inequality('a ≤ b ≤ c'))
        self.assertIsNone(verify.flip_inequality('부등호가 없는 문장이다'))

    def test_code_judges_use_flipped_formula(self):
        sentences = ['합집합의 확률은 각 확률의 합을 넘지 않는다.', '$$\Pr(A \cup B) \le \Pr(A) + \Pr(B)$$', '두 사건이 겹치면 겹친 부분을 두 번 센다.']
        result = {'notes': [], 'essays': [], 'quiz': [], 'judges': []}
        out, added = verify.add_code_judges(result, sentences)
        flipped = [j for j in out['judges'] if not j['truth']]
        self.assertEqual(len(flipped), 1)
        self.assertIn('\ge', flipped[0]['text'])
        self.assertEqual(flipped[0]['sentence'], sentences[1])


class ProblemFromSentencesTests(unittest.TestCase):
    S = ['모델의 매개변수 메모리는 매개변수 수에 자료형 바이트 수를 곱한 값이다.', '16비트 실수는 2바이트를 쓴다.']

    def item(self, **kw):
        base = {'formula_no': 0, 'refs': [1, 2], 'question': '매개변수가 70억 개이고 16비트(2바이트) 실수로 저장할 때 매개변수 메모리는 몇 GB인가? (1GB = 1000000000바이트)',
                'expr': '7000000000 * 2 / 1000000000', 'answer': 14, 'unit': 'GB',
                'steps': [{'label': '바이트 수', 'expr': '7000000000 * 2'}, {'label': 'GB로 바꾸기', 'expr': '7000000000 * 2 / 1000000000'}]}
        base.update(kw)
        return base

    def test_problem_grounded_in_sentences_with_verified_steps(self):
        done, reason = verify.check_math([], self.item(), self.S)
        self.assertIsNone(reason)
        self.assertEqual(done['answer'], '14')
        self.assertEqual([s['value'] for s in done['steps']], ['14000000000', '14'])
        self.assertEqual(done['basis'], self.S)

    def test_steps_that_do_not_end_at_the_answer_are_dropped(self):
        done, _ = verify.check_math([], self.item(steps=[{'label': '바이트 수', 'expr': '7000000000 * 2'}]), self.S)
        self.assertEqual(done['steps'], [])

    def test_needs_a_basis_and_a_correct_answer(self):
        self.assertEqual(verify.check_math([], self.item(refs=[]), self.S)[1], '근거 식이나 문장이 없음')
        self.assertIsNone(verify.check_math([], self.item(answer=15), self.S)[0])


class EnrichTests(unittest.TestCase):
    S = ['합집합의 확률은 각 사건 확률의 합보다 작거나 같다.', '이 한계는 사건이 독립이 아니어도 성립한다.', '지시함수의 기댓값은 사건의 확률이다.',
         '후보가 많으면 확률 상한에 후보 개수가 곱해진다.', '데이터가 많아지면 상한이 지수적으로 줄어든다.', '그래서 후보가 많을수록 더 많은 데이터가 필요하다.']
    LONG = '두 사건이 겹치면 겹친 부분을 두 번 세므로 한 번 빼 줘야 정확한 합집합 확률이 되는데, 빼는 항은 0 이상이라서 합이 항상 같거나 더 크다.'

    def raw(self, **change):
        explain = {'title': '왜 겹침을 무시해도 성립하는가?', 'text': self.LONG, 'refs': [1, 2]}
        essay = {'type': 'explain', 'question': '독립이 아니어도 합집합 한계가 성립하는 이유를 설명하시오.',
                 'items': ['겹친 부분을 두 번 센다', '빼는 항은 0 이상이다'], 'answer': self.LONG + ' 이 과정에 독립성은 쓰이지 않는다.', 'refs': [1, 2]}
        explain.update(change.get('explain', {}))
        essay.update(change.get('essay', {}))
        return {'explains': [explain], 'essays': [essay]}

    def test_valid_supplement_is_kept_with_source_sentences_and_a_flag(self):
        explains, essays, rejected = verify.check_enrich(self.S, self.raw())
        self.assertEqual(rejected, [])
        self.assertEqual(explains[0]['sources'], [self.S[0], self.S[1]])
        self.assertTrue(essays[0]['supplement'])
        self.assertEqual([i['text'] for i in essays[0]['items']], ['겹친 부분을 두 번 센다', '빼는 항은 0 이상이다'])
        self.assertIn('answer', essays[0])

    def test_shape_problems_are_rejected(self):
        for change, reason in [({'explain': {'refs': [99]}}, '근거'), ({'explain': {'text': '짧다'}}, '길이'),
                               ({'essay': {'items': ['하나']}}, '채점'), ({'essay': {'question': '합집합이란 무엇인가?'}}, '정의만'),
                               ({'essay': {'refs': []}}, '근거')]:
            explains, essays, rejected = verify.check_enrich(self.S, self.raw(**change))
            self.assertTrue(any(reason in r for r in rejected), (change, rejected))

    def test_question_already_asked_is_not_repeated(self):
        _, essays, rejected = verify.check_enrich(self.S, self.raw(), existing=['독립이 아니어도 합집합 한계가 성립하는 이유를 설명하시오.'])
        self.assertEqual(essays, [])
        self.assertTrue(any('중복' in r for r in rejected))

    def test_flagged_items_are_removed(self):
        explains, essays, _ = verify.check_enrich(self.S, self.raw())
        kept_e, kept_q, why = verify.apply_review(explains, essays, [{'id': 'e1', 'why': '틀림'}])
        self.assertEqual((kept_e, len(kept_q)), ([], 1))
        self.assertEqual(len(why), 1)
        kept_e, kept_q, _ = verify.apply_review(explains, essays, [])
        self.assertEqual((len(kept_e), len(kept_q)), (1, 1))

    def test_parse_reads_json_inside_a_code_fence(self):
        raw = generator.parse_enrich('```json\n' + json.dumps(self.raw(), ensure_ascii=False) + '\n```')
        self.assertEqual(len(raw['explains']), 1)
        self.assertEqual(generator.parse_review('{"flagged": []}'), {'flagged': []})
        with self.assertRaises(ValueError):
            generator.parse_enrich('죄송합니다')

    def test_review_prompt_lists_answers_as_text(self):
        explains, essays, _ = verify.check_enrich(self.S, self.raw())
        text = generator.build_review_messages(self.S, explains, essays)[1]['content']
        self.assertIn('E1.', text)
        self.assertIn('Q1.', text)
        self.assertIn('독립성은 쓰이지 않는다', text)

    def run_with(self, replies):
        class Scripted:
            name = 'scripted'
            schema_aware = True

            def __init__(self):
                self.calls = 0

            def complete(self, messages, schema=None):
                self.calls += 1
                reply = replies.pop(0)
                if isinstance(reply, Exception):
                    raise reply
                return reply

        backend = Scripted()
        return server_app.run_enrich(backend, self.S, '확률'), backend

    def test_supplement_is_dropped_when_the_review_cannot_run(self):
        out, _ = self.run_with([json.dumps(self.raw(), ensure_ascii=False), RuntimeError('x')])
        self.assertEqual(out[:2], ([], []))

    def test_supplement_passes_when_the_review_finds_nothing(self):
        out, backend = self.run_with([json.dumps(self.raw(), ensure_ascii=False), '{"flagged": []}'])
        self.assertEqual((len(out[0]), len(out[1]), backend.calls), (1, 1, 2))

    def test_short_material_gets_no_supplement(self):
        out = server_app.run_enrich(object(), self.S[:3], '확률')
        self.assertEqual(out, ([], [], []))


class CoreOnlyAndMoreTest(unittest.TestCase):
    """처음 만들 때는 정리·빈칸·O/X·서술형만 만들고(계산·AI 보충은 부르지 않는다), 뒤 회차의 새 문제는 이미 낸 것과 겹치지 않게 한다."""
    SENTENCES = verify.split_sentences(long_material(30))

    def output(self, quiz_nos):
        return json.dumps({'quizzes': [{'sentence_no': n, 'answer': self.SENTENCES[n - 1].split('에')[0]} for n in quiz_nos]}, ensure_ascii=False)

    def test_first_build_calls_the_model_only_for_the_core_set(self):
        fake = Fake(self.output([1, 2, 3]))
        result = server_app.build_course([fake], self.SENTENCES, 'concept', '한국사')
        self.assertEqual(result['mode'], 'ai')
        self.assertEqual((result['maths'], result['explains'], result['extra_essays']), ([], [], []))
        asked = ' '.join(m[0]['content'][:40] for m in fake.calls)
        self.assertNotIn('계산', asked)
        self.assertLessEqual(len(fake.calls), 4)      # 본 생성(+다시 묻기), 고쳐 쓰기, 빈칸 검수까지만

    def test_more_questions_skip_sentences_already_used(self):
        used = [self.SENTENCES[0], self.SENTENCES[1]]
        fake = Fake(self.output([1, 2, 3, 4]))
        result = server_app.build_course([fake], self.SENTENCES, 'concept', '한국사', avoid=used)
        self.assertTrue(result['more'])
        self.assertEqual(result['notes'], [])
        self.assertFalse({q['sentence'] for q in result['quiz']} & set(used))
        sent = fake.calls[0][1]['content']
        self.assertNotIn(self.SENTENCES[0], sent)      # 이미 쓴 문장은 보내지 않는다

    def test_more_questions_add_nothing_when_the_model_fails(self):
        result = server_app.build_course([Fake(RuntimeError('down'))], self.SENTENCES, 'concept', '한국사', avoid=[self.SENTENCES[0]])
        self.assertEqual((result['mode'], result['quiz'], result['essays'], result['judges']), ('kiwi', [], [], []))

    def test_tidy_drops_citation_numbers_and_question_items(self):
        essay = {'question': 'How is adaptive RAG learned [1]?', 'items': [
            {'text': 'Self-RAG uses SFT.', 'sources': []}, {'text': 'Search-R1 uses RL.', 'sources': []},
            {'text': 'Can it be improved, similar to RLHF[2]?', 'sources': []}]}
        out = verify.tidy({'essays': [essay], 'quiz': [{'text': '____ [1] is a framework', 'answer': 'X', 'sentence': 'X [1] is a framework'}]})
        self.assertEqual([i['text'] for i in out['essays'][0]['items']], ['Self-RAG uses SFT.', 'Search-R1 uses RL.'])
        self.assertEqual(out['essays'][0]['question'], 'How is adaptive RAG learned?')
        self.assertEqual(out['quiz'][0]['text'], '____ is a framework')
        self.assertEqual(out['quiz'][0]['sentence'], 'X [1] is a framework')      # 근거 원문은 그대로
        self.assertEqual(verify.strip_cites('[3쪽] 본문'), '[3쪽] 본문')

    def test_generate_accepts_the_avoid_list(self):
        client = TestClient(server_app.create_app(Fake(self.output([1, 2, 3])), serve_web=False))
        response = client.post('/api/generate', json={'subject': '한국사', 'type': 'concept', 'material': long_material(30),
                                                      'avoid': [self.SENTENCES[0]], 'asked': ['질문']})
        body = wait(client, response)
        self.assertTrue(body['more'])


class PdfTextCleanTest(unittest.TestCase):
    """PDF에서 읽은 한국어 글의 줄바꿈 이음, 벌려 쓴 소제목, 식 자료 판단. (글은 시험용으로 새로 쓴 것이다)"""

    def test_wrapped_korean_sentence_is_joined(self):
        lines = ['행정청은 처분을 하기 전에 상대방에게 의견을 제출할 기회를', '주어야 한다는 원칙이 있다.']
        self.assertEqual(verify.join_wrapped(lines), ['행정청은 처분을 하기 전에 상대방에게 의견을 제출할 기회를 주어야 한다는 원칙이 있다.'])
        text = '[1쪽]\n' + '\n'.join(lines)
        self.assertEqual(list(verify.split_sentences(text)), ['행정청은 처분을 하기 전에 상대방에게 의견을 제출할 기회를 주어야 한다는 원칙이 있다.'])

    def test_word_cut_at_the_line_end_is_joined_without_a_space(self):
        lines = ['법원은 행정처분이 법령에 맞는지를 심리하는 재판에서 공무', '원의 책임을 따로 판단하지 않는다.']
        self.assertEqual(verify.join_wrapped(lines), ['법원은 행정처분이 법령에 맞는지를 심리하는 재판에서 공무원의 책임을 따로 판단하지 않는다.'])

    def test_separate_lines_stay_separate(self):
        for lines in (['두 가지 종류의 처분', '기속행위와 재량행위'],                                # 제목처럼 명사로 끝나는 줄
                      ['행정심판은 행정청의 처분에 대한 불복 절차이다.', '행정소송은 법원이 심리한다.'],     # 문장이 끝난 줄
                      ['소송의 종류에는 다음이 있으며', '[3쪽]'],                                      # 쪽 구분
                      ['소송의 종류에는 다음이 있으며', '- 항고소송과 당사자소송'],                       # 글머리 기호
                      ['Administrative law governs the actions of agencies and', 'courts review them.']):   # 영어
            self.assertEqual(verify.join_wrapped(lines), lines)

    def test_spaced_out_headings_are_joined_and_kept(self):
        self.assertEqual(verify.join_spaced('(a) 주 관 설'), '(a) 주관설')
        self.assertEqual(verify.join_spaced('2. 당 사 자'), '2. 당사자')
        self.assertEqual(verify.join_spaced('제 3 절 행정심판의 절차'), '제3절 행정심판의 절차')
        for plain in ('그 후 이 문제는 달라졌다', '이 때 그 수 있다고 했다', '국가배상책임이 성립하는 요건'):
            self.assertEqual(verify.join_spaced(plain), plain)
        text = '국가배상책임\n(a) 주 관 설\n(b) 객 관 설\n국가배상책임의 성립 시기를 두고 두 가지 학설이 대립한다.'
        kept = list(verify.split_sentences(text))
        self.assertIn('(a) 주관설', kept)
        self.assertIn('(b) 객관설', kept)

    def test_equals_sign_that_glosses_a_word_is_not_a_formula(self):
        self.assertFalse(verify.looks_like_formula('1) 행정 재산(=공물)'))
        self.assertTrue(verify.looks_like_formula('y = 2x'))
        self.assertFalse(verify.has_math_signal('vv_YW92Gg/edit?usp=sharing'))
        self.assertFalse(verify.has_math_signal('1, 1, 2, 3, 5, 8, 13, 21'))
        self.assertTrue(verify.has_math_signal('e.g., K = 4'))

    def test_legal_text_with_equals_signs_gets_no_formula_guide(self):
        law = verify.split_sentences('\n'.join([
            '취소소송의 위법 = 법령 위반으로 보는 입장을 취한다.',
            '국가배상의 위법 = 법령 위반 + 직무상 주의의무 위반이라고 본다.',
            '사익 보호성 = 법률상 이익 = 원고적격의 판단 기준이 된다.',
            '행정소송을 제기한 자 = 원고이며 처분의 상대방이 아니어도 된다.']))
        self.assertFalse(generator.looks_mathy(law))
        system = generator.build_messages(law, 'concept', '행정법')[0]['content']
        self.assertNotIn('이공계 자료', system)
        math = verify.split_sentences('\n'.join(['속도 v = 3 일 때 시간 t = 2 이면 거리 s = v * t = 6 이다.', '넓이 A = x^2 이므로 x가 2배가 되면 넓이는 4배가 된다.']))
        self.assertTrue(generator.looks_mathy(math))

    def test_wrap_width_is_found_only_when_lines_pile_up_at_one_length(self):
        piled = ['행정청이 처분을 하기 전에 상대방에게 의견을 말할 기회를 주는 절차' for _ in range(24)]       # 같은 길이로 끊긴 줄이 많다
        self.assertGreaterEqual(len(piled[0]), 30)      # 폭은 30자 이상의 줄에서만 찾는다
        self.assertEqual(verify.wrap_width(piled), len(piled[0]) // 5 * 5)
        uneven = ['행정청이 처분을 하기 전에 ' + '상대방에게 의견을 말할 기회를 주는 ' * (i % 4) + '절차' for i in range(24)]      # 길이가 고르지 않은 붙여 넣은 글
        self.assertEqual(verify.wrap_width(uneven), 0)
        self.assertEqual(verify.wrap_width(piled[:5]), 0)

    def test_line_filled_to_the_wrap_width_continues_on_the_next_line(self):
        full = '행정청이 처분을 하기 전에 상대방에게 의견을 말할 기회를 주는 절차'
        rest = '그 결과 처분이 취소될 수 있다.'
        lines = []
        for _ in range(24):
            lines += [full, rest]
        joined = verify.join_wrapped(lines)
        self.assertEqual(joined[0], full + ' ' + rest)
        self.assertEqual(len(joined), 24)
        self.assertEqual(verify.join_wrapped([full, rest]), [full, rest])      # 줄바꿈 폭을 알 수 없는 짧은 글은 그대로 둔다
