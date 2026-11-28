"""Deterministic document integrity checks; not an LLM behavior evaluation."""
import hashlib
import json
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]
BUNDLE = ROOT / 'ko/adaptive-sdd'
PROCESS = BUNDLE / 'workflow/process'


def historical_paths(text):
    # Compare against the original contract hashes after the explicit storage-path rename.
    # Only this exact path prefix is normalized; policy text remains byte-sensitive.
    return text.replace("W/../project", "S/.adaptive-sdd/project")


PROFILE_ROW = "| 프로젝트가 고른 리뷰 방식 확인 | [리뷰 방식](#large-설계-리뷰-방식) |\n"
PROFILE_SENTENCE = (" 단, 프로젝트가 `review.blind_reviewer_selection: optional`을 고른 경우에는 "
                    "위 [리뷰 방식](#large-설계-리뷰-방식)의 자동 선택 조건을 적용한다.")


def without_profile_additions(text):
    """preview.5 only added the review-profile section, one index row and one sentence to
    design-review.md. Removing exactly those must reproduce the earlier guard bytes, so the
    existing guard text is proven unchanged rather than re-pinned."""
    for fragment in (PROFILE_ROW, PROFILE_SENTENCE, "\n\n## Large 설계 리뷰 방식\n"):
        assert text.count(fragment) == 1, fragment
    start = text.index("\n\n## Large 설계 리뷰 방식\n")
    end = text.index("\n\n## Large 설계 단계", start)
    text = text[:start] + text[end:]
    return text.replace(PROFILE_ROW, "", 1).replace(PROFILE_SENTENCE, "", 1)


# preview.6 restated the closing step tracker-neutrally; the GitHub syntax moved to the adapter.
CLOSING_REFERENCE = ("PR에 이 Issue의 closing reference(`Closes #{issue-number}`, 선언한 작업 관리 방식의 표기)를 넣는다.",
                     "PR 본문에 `Closes #{issue-number}`를 넣는다.")


def without_domain_map_branch(text):
    # Historical hashes cover the default procedure. Exclude exactly the reviewed addition.
    paragraphs = text.split('\n\n')
    matches = [i for i, paragraph in enumerate(paragraphs)
               if hashlib.sha256(paragraph.encode()).hexdigest() == '389977e05ca79941f2f617c03800b7c82b43922551d644faa93f84da9f9c46e9']
    assert len(matches) == 1
    del paragraphs[matches[0]]
    return '\n\n'.join(paragraphs)


def without_closing_reference_wording(text):
    """Reverting exactly the preview.6 closing-reference sentence must reproduce the pinned guard."""
    new, old = CLOSING_REFERENCE
    assert text.count(new) == 1, new
    return text.replace(new, old, 1)


# M already requires this stop-and-ask behavior. Account for only the reviewed
# clarification; preserve the historical digest for all other verification rules.
HUMAN_JUDGMENT_CLARIFICATION = (
    'M `core.md`의 `사람 판단` 1에 따라 그 판단에 의존하는 작업을 멈추고 묻는다. '
    '의존하지 않는 작업은 계속할 수 있으며, 물을 수 없는 실행 환경이면 그 작업을 멈춘 채 질문을 미결로 기록한다.',
    '그 판단에 의존하는 진행은 기존 gate를 따른다.',
)


def without_human_judgment_clarification(text):
    new, old = HUMAN_JUDGMENT_CLARIFICATION
    assert text.count(new) == 1, new
    assert old not in text, old
    return text.replace(new, old, 1)


def without_review_profile_dispatch(text):
    """1.0 corrects only the Large design-review cell to honor existing profile modes.
    Reverse that exact correction for the historical guard digest; keep every other byte pinned.
    """
    new = 'AS-IS/PLAN 각각의 필수 리뷰는 P의 Execution Profile과 Design review 모드를 따른다(기본: Review A + 사람이 선택한 Review B)'
    old = 'AS-IS/PLAN 각각 Review A Contract Review + Human-selected Review B Blind Audit 필요'
    assert text.count(new) == 1, new
    assert old not in text, old
    return text.replace(new, old, 1)


def normalize(text):
    text = historical_paths(text)
    # Ignore relocated link destinations, not the contract text.
    text = re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', text)
    for before, after in {
        '위 `### 일반 자동 격상`': '일반 자동 격상',
        '위 `기존 Epic 전환`': '기존 Epic 전환',
        '`README.md`·`01-as-is.md` → AS-IS required review': '`01-as-is.md` → AS-IS required review',
        CLOSING_REFERENCE[0]: CLOSING_REFERENCE[1],
    }.items():
        text = text.replace(before, after)
    return ' '.join(text.split())


def sections(text):
    return {s.splitlines()[0][3:]: s for s in re.split(r'(?=^## )', text, flags=re.M)[1:]}


class SelectiveReadingTests(unittest.TestCase):
    def test_condensed_list_preserves_unique_conditions(self):
        import copy
        sample = json.loads((ROOT / 'tests/fixtures/sdd-artifact-sample.json').read_text(encoding='utf-8'))['condensation']
        def consumed(after):
            plan = after['RES-1']
            return set(plan['additional']).union(*(set(after[ref]) for ref in plan['references']))
        required = set(sample['required'])
        self.assertEqual(set().union(*map(set, sample['before'].values())), required)
        self.assertEqual(consumed(sample['after']), required)
        # An unchanged AC does not protect conditions unique to the removed list.
        for unique in sample['after']['RES-1']['additional']:
            broken = copy.deepcopy(sample['after'])
            broken['RES-1']['additional'].remove(unique)
            self.assertEqual(broken['AC-1'], sample['before']['AC-1'])
            self.assertEqual(required - consumed(broken), {unique})

    def test_role_inputs_and_existing_guards(self):
        sample = json.loads((ROOT / 'tests/fixtures/sdd-artifact-sample.json').read_text(encoding='utf-8'))
        for path, digest in sample['unchanged_guards'].items():
            text = (BUNDLE / path).read_text(encoding="utf-8")
            if path == 'workflow/process/design-review.md':
                # Remove only the added paragraphs before comparing every legacy guard byte.
                for opening in ('Review A, Review B 또는 단일 독립 검토자가', '해당 영역을 정하는 결정과', '중단·복구 지점에서'):
                    pattern = r'\n' + re.escape(opening) + r'[^\n]+\n'
                    text, count = re.subn(pattern, '', text)
                    self.assertEqual(count, 1)
                text = without_profile_additions(text)
            if path == 'workflow/process/verification.md':
                text = without_review_profile_dispatch(without_human_judgment_clarification(text))
            if path == 'workflow/process/sdd/completion.md':
                text = without_domain_map_branch(text)
                text = without_closing_reference_wording(text)
            self.assertEqual(hashlib.sha256(historical_paths(text).encode("utf-8")).hexdigest(), digest)
        packet = (BUNDLE / 'workflow/skills/_shared/execution-packets.md').read_text(encoding='utf-8')
        self.assertEqual(hashlib.sha256(packet.split('### Blind Audit Packet', 1)[1].encode()).hexdigest(), sample['blind_packet_sha256'])
        skill = (BUNDLE / 'workflow/skills/implementing-issues/SKILL.md').read_text(encoding='utf-8').split('## Inputs', 1)[1].split('\n## ', 1)[0]
        for text in (skill, packet.split('### 구현 진입의 문맥·최신성 확인', 1)[1].split('## Result Packet', 1)[0]):
            for term in ('Medium', 'IMPLEMENT', 'README', '기준 revision', 'Blind Audit'):
                self.assertIn(term, text)

    def test_epic_measurement_includes_skill_prerequisites(self):
        from measure_sdd_reading import SCENARIOS
        skill = (BUNDLE / 'workflow/skills/managing-issues/SKILL.md').read_text(encoding='utf-8')
        inputs = skill.split('## Inputs', 1)[1].split('\n## ', 1)[0]
        required = set(re.findall(r'W/process/(sdd/[\w-]+\.md)', inputs))
        selected = set(SCENARIOS['Epic management'][0])
        self.assertTrue(required)
        self.assertFalse(required - selected, f'Missing mandatory inputs: {required - selected}')

    def test_synthetic_split_keeps_each_fact_once(self):
        sample = json.loads((ROOT / 'tests/fixtures/sdd-artifact-sample.json').read_text(encoding='utf-8'))
        self.assertEqual(set(sample['before']), set(sample['after']))
        for side in ('before', 'after'):
            corpus = ''.join(sample[side].values())
            for fact in sample['facts'].values():
                self.assertEqual(corpus.count(fact), 1)
        self.assertNotIn(sample['facts']['agent_evidence'], sample['after']['README.md'])
        self.assertNotIn(sample['facts']['human_as_is'], sample['after']['01-as-is.md'])

    def test_every_original_workflow_section_preserved_once(self):
        mapping = json.loads((ROOT / 'tests/fixtures/sdd-section-map.json').read_text(encoding='utf-8'))
        all_sections = []
        for owner, names in mapping['workflow'].items():
            current = sections((PROCESS / f'sdd/{owner}.md').read_text(encoding='utf-8'))
            self.assertEqual(set(current), set(names))
            for name in names:
                all_sections.append(name)
                section = current[name]
                if owner == 'completion' and name == 'business 문서 갱신':
                    section = without_domain_map_branch(section)
                digest = hashlib.sha256(normalize(section).encode()).hexdigest()
                self.assertEqual(digest, mapping['section_sha256'][name], name)
        self.assertEqual(len(all_sections), len(set(all_sections)))

    def test_skills_bypass_workflow_index(self):
        for name in ('implementing-issues', 'finishing-issues', 'managing-issues'):
            text = (BUNDLE / f'workflow/skills/{name}/SKILL.md').read_text(encoding='utf-8')
            self.assertNotIn('`W/process/sdd-workflow.md`', text)
            self.assertIn('W/process/sdd/issue.md', text)
            for path in re.findall(r'W/(process/sdd/[\w-]+\.md)', text):
                self.assertTrue((BUNDLE / 'workflow' / path).is_file())

    def test_new_rules_and_templates_are_pinned(self):
        manifest = json.loads((BUNDLE / 'MANIFEST.json').read_text(encoding='utf-8'))['files']
        paths = list((PROCESS / 'sdd').glob('*.md')) + list((BUNDLE / 'templates/sdd').glob('*.tmpl'))
        self.assertEqual(len(paths), 13)
        for path in paths:
            self.assertEqual(manifest[path.relative_to(BUNDLE).as_posix()], hashlib.sha256(path.read_bytes()).hexdigest())

    def test_as_is_review_keeps_both_readers_in_same_target(self):
        review = (PROCESS / 'design-review.md').read_text(encoding='utf-8')
        self.assertIn('AS-IS는 `README.md`와 `01-as-is.md`', review)
        self.assertIn('Review B — Blind Audit', review)
        layout = (PROCESS / 'sdd-artifacts.md').read_text(encoding='utf-8')
        self.assertIn('진행 중 작업은 재작성하지 않는다', layout)
        self.assertIn('별도 `evidence.md`는 필수가 아니며', layout)
        self.assertNotIn('PLAN 작성 뒤에는', layout)
        self.assertIn('README 최초 작성 때 PLAN 위치', layout)
        template = (BUNDLE / 'templates/sdd/README.md.tmpl').read_text(encoding='utf-8')
        self.assertIn('PLAN 예정 경로: `02-to-be.md`', template)


if __name__ == '__main__':
    unittest.main()
