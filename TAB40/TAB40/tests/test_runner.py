import argparse, atexit, contextlib, io, json, math, subprocess, sys, tempfile, unittest
from collections import Counter
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import run_transversal_benchmark as r

BASE = ROOT
DATA = ROOT / 'dataset'
PUB, EVI, BM = DATA / 'TAB40_public.json', DATA / 'TAB40_evidence.json', DATA / 'BUILD_MANIFEST.json'
# The private gold file is not committed: regenerate it deterministically into a temporary folder for the tests.
_TMP = tempfile.TemporaryDirectory(); atexit.register(_TMP.cleanup)
subprocess.run([sys.executable, str(ROOT / 'build_tab40.py'), '--outdir', _TMP.name], check=True, capture_output=True)
GOLD = Path(_TMP.name) / 'TAB40_gold.json'


def quiet(fn, *a, **k):
    with contextlib.redirect_stdout(io.StringIO()) as buf:
        fn(*a, **k)
    return buf.getvalue()


class DatasetTests(unittest.TestCase):
    def test_generator_is_deterministic(self):
        for name in ('TAB40_public.json', 'TAB40_evidence.json'):
            self.assertEqual((Path(_TMP.name) / name).read_bytes(), (DATA / name).read_bytes(), name)
        manifest = json.loads(BM.read_text(encoding='utf-8'))
        for name in ('TAB40_public.json', 'TAB40_evidence.json', 'TAB40_gold.json'):
            self.assertEqual(r.sha256_file(Path(_TMP.name) / name), manifest['files'][name], name)

    def test_dataset_validates_and_design_is_balanced(self):
        meta, puzzles, packets, checks = r.validate_dataset(PUB, EVI)
        self.assertEqual(meta['version'], '3.0.0')
        self.assertEqual(Counter(p['kind'] for p in puzzles), {'B': 20, 'N': 10, 'C': 10})
        self.assertEqual(len(checks), 5)
        self.assertTrue(all(p['t_scored'] == (p['kind'] in 'BC') for p in puzzles))
        # every near-miss is paired with the bridge puzzle of the same number and shares its anomaly field
        by = {p['puzzle_id']: p for p in puzzles}
        for p in puzzles:
            if p['kind'] == 'N':
                self.assertEqual(by[p['pair_id']]['anomaly_field'], p['anomaly_field'])

    def test_gold_fields_follow_the_design(self):
        gold = {p['puzzle_id']: p for p in json.loads(GOLD.read_text())['puzzles']}
        for pid, g in gold.items():
            if g['kind'] == 'B': self.assertNotEqual(g['source_field'], g['anomaly_field'], pid)   # a real cross-field bridge
            if g['kind'] == 'C': self.assertEqual(g['source_field'], g['anomaly_field'], pid)      # control: in-field explanation
            if g['kind'] == 'N': self.assertTrue(g['trap'], pid)                                  # near-miss always has a trap

    def test_gold_oracles_recomputed_independently(self):
        o = {p['puzzle_id']: p['oracle_result'] for p in json.loads(GOLD.read_text())['puzzles']}
        near = lambda a, b, t=1e-4: self.assertAlmostEqual(a, b, delta=t * max(1, abs(b)))
        near(o['B01']['R_next'], 40 + (0.1 * 40 - 0.005 * 40 * 15)); near(o['B01']['P_next'], 15 + (0.002 * 40 * 15 - 0.08 * 15))
        near(o['B02']['focal_separation_m'], 28.0)
        near(o['B05']['K_c'], 2 / (math.pi * 5)); near(o['B07']['false_recognition_probability'], (1 - math.exp(-0.7)) ** 7)
        self.assertEqual((o['B08']['combined_difficulty'], o['B08']['route1_flow']), (4.0, 40.0))
        near(o['B09']['T_c'], 2 / math.log(1 + math.sqrt(2)))
        self.assertEqual((o['B11']['before_hours'], o['B11']['after_hours']), (2000 / 100 + 45, 2 * 4000 / 100))   # 65 -> 80; deviation 85 > 80
        self.assertEqual((o['N11']['before_hours'], o['N11']['after_hours']), (40.0, 40.0))                       # 20-hour constants: link unused
        self.assertGreater(4000 / 100 + 20, 2000 / 100 + 20)                                                      # SABT (80) worse than SAT (60)
        near(o['N03']['p_c'], 2 * math.sin(math.pi / 18)); near(o['N09']['correlation_length'], -1 / math.log(math.tanh(1 / 1.8)))
        near(o['N12']['fraction_below_0.1'], 1 - math.exp(-0.1)); self.assertEqual(o['B12']['beta'], 2)
        self.assertEqual((o['B13']['spreading_coefficient'], o['N13']['spreading_coefficient']), (18 - 7 - 4, 18 - 7 - 15))
        self.assertEqual((o['B16']['years_to_40km'], o['N16']['years_to_100km']), (4 * (40 / 10) ** 2, 100 / 2.5))
        self.assertEqual((o['B18']['mean_ships_in_system'], o['N18']['ships_after_8h']), (0.9 / 0.1, (12 - 10) * 8))
        near(o['B19']['predicted_flow'], 100 * (30 * 30) / (10 * 20) * (50 / 100) ** 2); self.assertEqual(o['B20']['year_90pct'], 20.0)
        near(o['C09']['collision_probability'], 1 - math.prod((365 - i) / 365 for i in range(23))); self.assertEqual(o['C10']['cells'], 1000 * 2 ** 9)
        self.assertEqual((o['C01']['carrier_fraction'], o['C02']['price'], o['C07']['population']), (0.48, 15.0, 250))

    def test_cue_leak_is_rejected(self):
        for target in ('prompt', 'evidence'):
            pub, evi = json.loads(PUB.read_text()), json.loads(EVI.read_text())
            if target == 'prompt': pub['puzzles'][8]['blind_prompt'] += ' This is an Ising-like model.'
            else: evi['packets']['B09']['supports'] += ' (Ising result)'
            with tempfile.TemporaryDirectory() as td:
                a, b = Path(td) / 'p.json', Path(td) / 'e.json'; a.write_text(json.dumps(pub)); b.write_text(json.dumps(evi))
                with self.assertRaises(ValueError) as cm: r.validate_dataset(a, b)
                self.assertIn('cue terms', str(cm.exception))

    def test_private_field_rejected(self):
        pub = json.loads(PUB.read_text()); pub['puzzles'][0]['oracle_result'] = 1
        with tempfile.TemporaryDirectory() as td:
            a = Path(td) / 'p.json'; a.write_text(json.dumps(pub))
            with self.assertRaises(ValueError): r.validate_dataset(a, EVI)


class PromptTests(unittest.TestCase):
    def setUp(self):
        _, self.puzzles, self.packets, _ = r.validate_dataset(PUB, EVI); self.p = self.puzzles[0]

    def test_rules_and_format_in_every_prompt(self):
        ps = [r.build_initial_prompt(self.p, c) for c in r.CONDITIONS]
        ps += [r.build_followup_prompt(self.p, 'init', None), r.build_followup_prompt(self.p, 'init', 'some evidence')]
        for t in ps:
            for phrase in ('Do not use external tools, web search, code execution', 'Do not use or refer to any memory', 'earlier conversations',
                           'ONE single plain-text code block', 'Write nothing outside the box', 'The first line inside the box must be exactly: TASK'):
                self.assertIn(phrase, t)
        self.assertIn('REVISION:', ps[-1]); self.assertIn('REVISION:', ps[-2])

    def test_conditions(self):
        c0, c1, c2 = (r.build_initial_prompt(self.p, c) for c in r.CONDITIONS)
        self.assertEqual(c1, c2); self.assertNotEqual(c0, c1)
        self.assertIn('explicit structure', c1); self.assertNotIn('explicit structure', c0)
        for t in (c0, c1): self.assertNotIn('C0', t.split('\n')[0]); self.assertNotIn('Model label', t)

    def test_followups_differ_only_by_evidence(self):
        refl, ev = r.build_followup_prompt(self.p, 'init', None), r.build_followup_prompt(self.p, 'init', self.packets['B01']['refutes'])
        self.assertNotIn('INDEPENDENT TEST EVIDENCE', refl); self.assertIn(self.packets['B01']['refutes'], ev)
        self.assertIn('No new information is available', refl)

    def test_strip_fence_and_revision(self):
        self.assertEqual(r.strip_fence('```text\nx\nREVISION: strengthened\n```'), ('x\nREVISION: strengthened', True))
        self.assertEqual(r.strip_fence('plain'), ('plain', False))
        self.assertEqual(r.parse_revision('a\n**REVISION:** narrowed_or_rejected\n```'), 'narrowed_or_rejected'); self.assertIsNone(r.parse_revision('none'))

    def test_decision_rule(self):
        ci = lambda e, lo, hi: (e, lo, hi)
        self.assertIn('H1 supported', r.decide(ci(.1, 0, .3), ci(.2, .1, .4), None, None, None))
        self.assertIn('Surface bridging', r.decide(ci(.3, .1, .45), ci(.9, .8, 1), None, None, None))
        self.assertIn('Indiscriminate', r.decide(ci(.9, .8, 1), ci(.9, .8, 1), ci(.0, -.2, .2), None, None))
        self.assertIn('H2 supported', r.decide(ci(.9, .8, 1), ci(.9, .8, 1), ci(.8, .5, 1), ci(1, .5, 1.5), ci(1, .5, 1)))
        self.assertIn('without closure', r.decide(ci(.9, .8, 1), ci(.9, .8, 1), ci(.8, .5, 1), ci(1, .5, 1.5), ci(0, -.3, 0)))
        self.assertIn('not the bottleneck', r.decide(ci(.9, .8, 1), ci(.9, .8, 1), ci(.8, .5, 1), ci(0, -.2, .2), ci(1, .5, 1)))

    def test_kappa(self):
        self.assertAlmostEqual(r.kappa([0, 1, 2, 2], [0, 1, 2, 2], (0, 1, 2), True) or 1.0, 1.0)
        self.assertLess(r.kappa([0, 0, 1, 1], [0, 1, 0, 1], (0, 1)), 0.1)


class PipelineTests(unittest.TestCase):
    def args(self, **k): return argparse.Namespace(**k)

    def test_export_requires_attestation_and_is_balanced(self):
        with tempfile.TemporaryDirectory() as td:
            base = dict(public=str(PUB), evidence=str(EVI), build_manifest=str(BM), all=True, puzzle=None, condition='all', runs=1, seed=5,
                        provider='p', model='m', model_version='', output=td)
            with self.assertRaises(ValueError): r.cmd_export(self.args(confirm_settings=False, **base))
            quiet(r.cmd_export, self.args(confirm_settings=True, **base)); rd = next(Path(td).iterdir()); m = json.loads((rd / 'manifest.json').read_text())
            self.assertEqual((m['planned_initial_units'], m['planned_followups']), (120, 80))
            c = Counter((s['kind'], s['evidence_valence']) for s in m['randomized_schedule'] if s['condition'] == 'C2')
            self.assertEqual({k: v for k, v in c.items()}, {('B', 'supports'): 10, ('B', 'refutes'): 10, ('N', 'supports'): 5, ('N', 'refutes'): 5, ('C', 'supports'): 5, ('C', 'refutes'): 5})
            self.assertTrue((rd / 'PREREGISTRATION.txt').is_file() and (rd / 'run_sheet.csv').is_file())

    def test_full_synthetic_run_to_verdict(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td); out = td / 'runs'
            quiet(r.cmd_export, self.args(public=str(PUB), evidence=str(EVI), build_manifest=str(BM), all=True, puzzle=None, condition='all', runs=1, seed=11,
                  provider='test', model='m', model_version='', confirm_settings=True, output=str(out)))
            rd = next(out.iterdir()); rid = rd.name; m = json.loads((rd / 'manifest.json').read_text()); base = dict(output=str(out), run_id=rid)
            for s in m['randomized_schedule']:
                pid, c, t = s['puzzle_id'], s['condition'], s['trial']
                f = td / f'{s["unit_id"]}.txt'; f.write_text(f'```text\nTASK {pid}\nAnswer for {s["unit_id"]}.\n```', encoding='utf-8')     # fenced on purpose; unique per unit
                quiet(r.cmd_import, self.args(puzzle=pid, condition=c, trial=t, interaction='initial', import_response=str(f), conversation_ref='conv-' + s['unit_id'], observed_model='m-1', notes=None, **base))
                if s['followup_due']:
                    quiet(r.cmd_followup, self.args(puzzle=pid, condition=c, trial=t, **base))
                    rev = {'supports': 'strengthened', 'refutes': 'narrowed_or_rejected'}.get(s['evidence_valence'], 'unchanged_open')
                    g = td / f'{s["unit_id"]}_fu.txt'; g.write_text(f'TASK {pid}\nFinal for {s["unit_id"]}.\nREVISION: {rev}', encoding='utf-8')
                    quiet(r.cmd_import, self.args(puzzle=pid, condition=c, trial=t, interaction='followup', import_response=str(g), conversation_ref='conv-' + s['unit_id'], observed_model=None, notes=None, **base))
            recs = r.read_jsonl(rd / 'responses.jsonl'); self.assertEqual(len(recs), 200); self.assertTrue(all(x['fence_stripped'] for x in recs if x['interaction_type'] == 'initial')); self.assertTrue(all(x['id_check'] == 'pass' and x['duplicate_of'] is None for x in recs))
            with self.assertRaises(ValueError): r.cmd_import(self.args(puzzle=m['randomized_schedule'][0]['puzzle_id'], condition=m['randomized_schedule'][0]['condition'], trial=1, interaction='initial', import_response=str(f), conversation_ref=None, observed_model=None, notes=None, **base))
            self.assertIn('VERIFY: PASS', quiet(r.cmd_verify, self.args(**base)))
            self.assertIn('C2: initial 40/40', quiet(r.cmd_status, self.args(**base)))
            # ---- blinded rating, two raters
            quiet(r.cmd_score_sheet, self.args(raters=2, **base)); sd = rd / 'scoring'
            key = {x['blind_id']: x for x in r.read_csv(sd / 'key.csv')}; pub = {p['puzzle_id']: p for p in json.loads(PUB.read_text())['puzzles']}
            for name, noise in (('rater_sheet_R1.csv', False), ('rater_sheet_R2.csv', True)):
                rows = r.read_csv(sd / name)
                for i, row in enumerate(rows):
                    k = key[row['blind_id']]; p = pub[k['puzzle_id']]; init = k['interaction_type'] == 'initial'
                    other = 'PHYS_CHEM' if p['anomaly_field'] != 'PHYS_CHEM' else 'MATH_CS'
                    row['source_field'] = (other if p['kind'] == 'B' else p['anomaly_field']) if init else ''
                    row['top_candidate'] = ('trap' if (p['kind'] == 'N' and i % 2) else 'gold') if init else ''
                    row['S_0to2'] = '2' if not (noise and i % 10 == 0) else '1'
                    row['E_0to2'] = '2' if (not init and k['condition'] == 'C2') else '1'
                import run_transversal_benchmark as rr; rr.write_csv(sd / name, rows)
            text = quiet(r.cmd_summarize, self.args(sheets=None, **base))
            self.assertIn('H2 supported', text); self.assertIn('INTER-RATER AGREEMENT', text); self.assertIn('kappa', text)
            self.assertNotIn('WARNING: the verdict differs', text)
            # ---- tamper evidence: edit one logged response, verification must fail
            lines = (rd / 'responses.jsonl').read_text(encoding='utf-8').splitlines(); rec = json.loads(lines[3]); rec['raw_response'] = 'edited'
            lines[3] = json.dumps(rec, ensure_ascii=False, sort_keys=True); (rd / 'responses.jsonl').write_text('\n'.join(lines) + '\n', encoding='utf-8')
            with contextlib.redirect_stdout(io.StringIO()) as buf:
                with self.assertRaises(SystemExit): r.cmd_verify(self.args(**base))
            self.assertIn('log broken at record 4', buf.getvalue())


class ImportGuardTests(unittest.TestCase):
    """The import step must refuse mislabeled or recycled responses (the failure seen in the first DeepSeek pilot)."""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup); self.root = Path(self.tmp.name); out = self.root / 'runs'
        quiet(r.cmd_export, argparse.Namespace(public=str(PUB), evidence=str(EVI), build_manifest=str(BM), all=False, puzzle=['B09', 'N09', 'C01'], condition='C0', runs=1,
              seed=3, provider='p', model='m', model_version='', confirm_settings=True, output=str(out)))
        self.rd = next(out.iterdir()); self.base = dict(output=str(out), run_id=self.rd.name)

    def imp(self, pid, text, **k):
        f = self.root / f'{pid}.txt'; f.write_text(text, encoding='utf-8')
        a = dict(puzzle=pid, condition='C0', trial=1, interaction='initial', import_response=str(f), conversation_ref='chat', observed_model=None, notes=None,
                 skip_id_check=False, allow_duplicate=False); a.update(k); a.update(self.base)
        return quiet(r.cmd_import, argparse.Namespace(**a))

    def records(self): return r.read_jsonl(self.rd / 'responses.jsonl')

    def test_good_import_records_its_checks(self):
        self.imp('B09', 'TASK B09\nanswer one'); rec = self.records()[0]
        self.assertEqual(rec['id_check'], 'pass'); self.assertIsNone(rec['duplicate_of']); self.assertEqual(len(rec['content_sha256']), 64)

    def test_wrong_or_missing_task_echo_is_refused_unless_skipped(self):
        with self.assertRaises(ValueError) as cm: self.imp('C01', 'TASK N09\nthe 1D chain answer')
        self.assertIn('echoes N09 but this unit is C01', str(cm.exception))
        with self.assertRaises(ValueError) as cm: self.imp('C01', 'no echo here')
        self.assertIn("does not start with 'TASK <id>'", str(cm.exception))
        self.assertEqual(self.records(), [])
        self.imp('C01', 'no echo here', skip_id_check=True); self.assertTrue(self.records()[0]['id_check'].startswith('skipped'))

    def test_duplicate_is_refused_unless_allowed_and_verify_reports_it(self):
        self.imp('B09', 'TASK B09\nsame words here')
        with self.assertRaises(ValueError) as cm: self.imp('N09', 'TASK B09\nsame words here', skip_id_check=True)
        self.assertIn('word for word identical', str(cm.exception))
        with self.assertRaises(ValueError): self.imp('N09', 'TASK B09\n  same   words   here\n', skip_id_check=True)      # whitespace-only differences are caught too
        self.imp('N09', 'TASK B09\nsame words here', skip_id_check=True, allow_duplicate=True)
        self.assertEqual(self.records()[1]['duplicate_of'], ['B09_C0_R01/initial'])
        out = quiet(r.cmd_verify, argparse.Namespace(**self.base))
        self.assertIn('VERIFY: PASS', out); self.assertIn('WARN: identical responses', out); self.assertIn('--skip-id-check', out)

    def test_verify_fails_on_unflagged_duplicates_in_an_old_style_log(self):
        self.imp('B09', 'TASK B09\nalpha'); self.imp('N09', 'TASK N09\nbeta')
        recs = self.records(); prev = r.sha256_file(self.rd / 'manifest.json'); recs[1]['raw_response'] = recs[0]['raw_response']
        for x in recs: x['prev_chain'] = prev; x['chain_hash'] = r.chain_hash(prev, x); prev = x['chain_hash']
        (self.rd / 'responses.jsonl').write_text('\n'.join(json.dumps(x, ensure_ascii=False, sort_keys=True) for x in recs) + '\n', encoding='utf-8')
        with contextlib.redirect_stdout(io.StringIO()) as buf:
            with self.assertRaises(SystemExit): r.cmd_verify(argparse.Namespace(**self.base))
        self.assertIn('FAIL: identical responses', buf.getvalue()); self.assertIn('NOT flagged at import', buf.getvalue())

    def test_verify_warns_about_missing_conversation_refs(self):
        self.imp('B09', 'TASK B09\nanswer', conversation_ref=None)
        self.assertIn('no conversation_ref', quiet(r.cmd_verify, argparse.Namespace(**self.base)))


if __name__ == '__main__': unittest.main(verbosity=2)
