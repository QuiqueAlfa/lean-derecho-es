import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import codec  # noqa: E402
import lint_proyecto  # noqa: E402


def _article(num):
    return codec.encode_desig("article", num)


def _law(law_id, boe_id, titulo, status, articles):
    blocks = [
        {"desig": _article(num), "active": active, "id": f"a{num}", "titulo": f"Artículo {num}"}
        for num, active in articles
    ]
    return {"law_id": law_id, "boe_id": boe_id, "titulo": titulo, "status": status, "blocks": blocks}


def _ref(source_law, target_law, desig, block_id, text):
    return {
        "category": "valid", "source_law": source_law, "target_law": target_law,
        "desig": _article(desig), "block_id": block_id,
        "block_titulo": f"Artículo {block_id[1:]}", "text": text,
    }


def _action(verb, boe_id, desig=None, new_desig=None, text=None):
    item = {"action": verb, "target_boe_id": boe_id}
    for key, value in (("desig", desig), ("new_desig", new_desig), ("text", text)):
        if value is not None:
            item[key] = value
    return item


# Corpus sintetico: ley activa con un articulo inactivo, ley derogada y ley externa
# con referencias de Capa B y una relacion de Capa A hacia la primera.
CORPUS = {
    "fecha_corte": "20260101",
    "laws": [
        _law(1, "BOE-A-2020-00001", "Ley 1/2020, de 1 de enero, de procedimiento de prueba.",
             "active", [(1, True), (2, True), (3, True), (4, False), (5, True)]),
        _law(2, "BOE-A-2019-00002", "Ley 2/2019, de 2 de febrero, de régimen derogado de prueba.",
             "repealed", [(1, True), (7, True)]),
        _law(3, "BOE-A-2021-00003", "Ley 3/2021, de 3 de marzo, de relaciones externas de prueba.",
             "active", [(1, True), (2, True)]),
    ],
    "layer_a": {"entries": [{
        "category": "valid_law_target", "source_law": 3, "target_law": 1,
        "direction": "outgoing", "relation_code": "DESARROLLA",
        "relation": "desarrolla", "text": "Ley 1/2020, de 1 de enero",
    }]},
    "layer_b": {"entries": [
        _ref(3, 1, 2, "a1", "artículo 2 de la Ley 1/2020"),
        _ref(1, 1, 2, "a2", "artículo 2 de esta Ley"),
        _ref(1, 1, 2, "a3", "artículo 2 de esta Ley"),
        _ref(3, 1, 5, "a2", "artículo 5 de la Ley 1/2020"),
    ]},
}
SUMMARY = {"index_shards": [
    {"module": "Gen.Index.Shard_0000", "laws": [1]},
    {"module": "Gen.Index.Shard_0001", "laws": [2, 3]},
]}
INDEX = lint_proyecto.CorpusIndex(CORPUS, SUMMARY)

ACTIVE = "BOE-A-2020-00001"
REPEALED = "BOE-A-2019-00002"


def _proposal(*actions):
    return {"title": "Propuesta de prueba", "actions": list(actions)}


def _issue_codes(report):
    return [issue["code"] for issue in report["issues"]]


class ProposalValidationTest(unittest.TestCase):
    def test_validate_proposal_accepts_canonical_actions_and_spanish_aliases(self):
        fields = {
            "modify": ("Artículo 2", None),
            "repeal": ("Artículo 2", None),
            "add": ("Artículo 2", None),
            "renumber": ("Artículo 2", "Artículo 6"),
        }
        aliases = {"modificar": "modify", "derogar": "repeal", "añadir": "add", "renumerar": "renumber"}
        for verb, expected in [(verb, verb) for verb in fields] + list(aliases.items()):
            desig, new_desig = fields[expected]
            action = _action(verb, ACTIVE, desig, new_desig)
            normalized = lint_proyecto.validate_proposal(_proposal(action))
            self.assertEqual(normalized["actions"][0]["action"], expected)

        examples = os.path.join(ROOT, "examples")
        for name in sorted(name for name in os.listdir(examples) if name.endswith(".json")):
            with open(os.path.join(examples, name), encoding="utf-8") as handle:
                raw = json.load(handle)
            normalized = lint_proyecto.validate_proposal(raw)
            self.assertEqual(len(normalized["actions"]), len(raw["actions"]))

    def test_validate_proposal_rejects_invalid_input(self):
        invalid = [
            _action("invalidar", ACTIVE, "Artículo 1"),
            _action("renumber", ACTIVE, "Artículo 1"),
            _action("modify", ACTIVE, "Artículo 1 bis bis"),
            _action("modify", ACTIVE, "Artículo 1", new_desig="Artículo 2"),
        ]
        for action in invalid:
            with self.assertRaises(lint_proyecto.ProposalError):
                lint_proyecto.validate_proposal(_proposal(action))


class ProposalAnalysisTest(unittest.TestCase):
    def test_analyze_proposal_reports_target_defects(self):
        analysis = lint_proyecto.analyze_proposal(
            _proposal(
                _action("modify", "BOE-A-2099-99999", "Artículo 1"),
                _action("modify", REPEALED, "Artículo 1"),
                _action("modify", ACTIVE, "Artículo 999"),
                _action("modify", ACTIVE, "Artículo 4"),
                _action("add", ACTIVE, "Artículo 1"),
            ),
            INDEX,
        )
        self.assertEqual(
            [_issue_codes(item) for item in analysis["actions"]],
            [
                ["target_law_missing"],
                ["target_law_inactive"],
                ["target_precept_missing"],
                ["target_precept_inactive"],
                ["target_precept_already_exists"],
            ],
        )
        self.assertEqual(analysis["exit_code"], 1)

    def test_analyze_proposal_reports_renumber_defects(self):
        analysis = lint_proyecto.analyze_proposal(
            _proposal(
                _action("renumber", ACTIVE, "Artículo 2", "Artículo 3"),
                _action("renumber", ACTIVE, "Artículo 5", "Artículo 5"),
            ),
            INDEX,
        )
        self.assertEqual(_issue_codes(analysis["actions"][0]), ["new_desig_collision"])
        self.assertEqual(_issue_codes(analysis["actions"][1]), ["renumber_same_desig"])

    def test_analyze_proposal_warns_on_reuse_of_inactive_precept(self):
        add_analysis = lint_proyecto.analyze_proposal(
            _proposal(_action("add", ACTIVE, "Artículo 4")),
            INDEX,
        )
        renum_analysis = lint_proyecto.analyze_proposal(
            _proposal(_action("renumber", ACTIVE, "Artículo 2", "Artículo 4")),
            INDEX,
        )
        self.assertEqual(_issue_codes(add_analysis["actions"][0]), ["target_precept_previously_inactive"])
        self.assertEqual(_issue_codes(renum_analysis["actions"][0]), ["new_desig_previously_inactive"])
        self.assertEqual(add_analysis["actions"][0]["issues"][0]["severity"], "warning")
        self.assertEqual(renum_analysis["actions"][0]["issues"][0]["severity"], "warning")

    def test_sequential_destination_collisions_fail(self):
        double_add = lint_proyecto.analyze_proposal(
            _proposal(_action("add", ACTIVE, "Artículo 6"), _action("add", ACTIVE, "Artículo 6")),
            INDEX,
        )
        self.assertEqual(double_add["actions"][0]["issues"], [])
        self.assertEqual(_issue_codes(double_add["actions"][1]), ["target_precept_already_exists"])
        self.assertEqual(double_add["exit_code"], 1)

        add_then_renum = lint_proyecto.analyze_proposal(
            _proposal(
                _action("add", ACTIVE, "Artículo 6"),
                _action("renumber", ACTIVE, "Artículo 2", "Artículo 6"),
            ),
            INDEX,
        )
        self.assertEqual(_issue_codes(add_then_renum["actions"][1]), ["new_desig_collision"])
        self.assertEqual(add_then_renum["exit_code"], 1)

        renum_then_add = lint_proyecto.analyze_proposal(
            _proposal(
                _action("renumber", ACTIVE, "Artículo 2", "Artículo 6"),
                _action("add", ACTIVE, "Artículo 6"),
            ),
            INDEX,
        )
        self.assertEqual(_issue_codes(renum_then_add["actions"][1]), ["target_precept_already_exists"])
        self.assertEqual(renum_then_add["exit_code"], 1)

        double_renum = lint_proyecto.analyze_proposal(
            _proposal(
                _action("renumber", ACTIVE, "Artículo 2", "Artículo 6"),
                _action("renumber", ACTIVE, "Artículo 3", "Artículo 6"),
            ),
            INDEX,
        )
        self.assertEqual(_issue_codes(double_renum["actions"][1]), ["new_desig_collision"])
        self.assertEqual(double_renum["exit_code"], 1)

    def test_sequential_chained_renumber_succeeds(self):
        analysis = lint_proyecto.analyze_proposal(
            _proposal(
                _action("renumber", ACTIVE, "Artículo 3", "Artículo 6"),
                _action("renumber", ACTIVE, "Artículo 2", "Artículo 3"),
            ),
            INDEX,
        )
        self.assertEqual(analysis["actions"][0]["issues"], [])
        self.assertEqual(analysis["actions"][1]["issues"], [])
        self.assertEqual(analysis["summary"]["action_errors_total"], 0)
        obligations = lint_proyecto.collect_lean_obligations(analysis, INDEX)
        post_obs = obligations["post_obligations"]
        self.assertIn((1, _article(6)), post_obs["post_valid"])
        self.assertIn((1, _article(3)), post_obs["post_valid"])
        self.assertIn((1, _article(2)), post_obs["post_dangling"])

    def test_sequential_actions_after_repeal_or_moved_source_fail(self):
        after_precept_repeal = lint_proyecto.analyze_proposal(
            _proposal(
                _action("repeal", ACTIVE, "Artículo 3"),
                _action("modify", ACTIVE, "Artículo 3"),
                _action("repeal", ACTIVE, "Artículo 3"),
                _action("renumber", ACTIVE, "Artículo 3", "Artículo 6"),
            ),
            INDEX,
        )
        self.assertEqual(after_precept_repeal["actions"][0]["issues"], [])
        self.assertEqual(
            [_issue_codes(item) for item in after_precept_repeal["actions"][1:]],
            [["target_precept_inactive"], ["target_precept_inactive"], ["target_precept_inactive"]],
        )
        self.assertEqual(after_precept_repeal["exit_code"], 1)

        after_law_repeal = lint_proyecto.analyze_proposal(
            _proposal(
                _action("repeal", ACTIVE),
                _action("modify", ACTIVE, "Artículo 1"),
                _action("repeal", ACTIVE, "Artículo 2"),
                _action("add", ACTIVE, "Artículo 6"),
                _action("renumber", ACTIVE, "Artículo 3", "Artículo 7"),
            ),
            INDEX,
        )
        self.assertEqual(after_law_repeal["actions"][0]["issues"], [])
        self.assertEqual(
            [_issue_codes(item) for item in after_law_repeal["actions"][1:]],
            [["target_law_inactive"]] * 4,
        )
        self.assertEqual(after_law_repeal["exit_code"], 1)

        after_renumber = lint_proyecto.analyze_proposal(
            _proposal(
                _action("renumber", ACTIVE, "Artículo 3", "Artículo 6"),
                _action("modify", ACTIVE, "Artículo 3"),
            ),
            INDEX,
        )
        self.assertEqual(_issue_codes(after_renumber["actions"][1]), ["target_precept_missing"])
        self.assertEqual(after_renumber["exit_code"], 1)

    def test_failed_action_does_not_contaminate_subsequent_state(self):
        analysis = lint_proyecto.analyze_proposal(
            _proposal(
                _action("renumber", ACTIVE, "Artículo 999", "Artículo 6"),
                _action("renumber", ACTIVE, "Artículo 2", "Artículo 3"),
                _action("add", ACTIVE, "Artículo 6"),
                _action("modify", ACTIVE, "Artículo 2"),
            ),
            INDEX,
        )
        self.assertEqual(_issue_codes(analysis["actions"][0]), ["target_precept_missing"])
        self.assertEqual(_issue_codes(analysis["actions"][1]), ["new_desig_collision"])
        self.assertEqual(analysis["actions"][2]["issues"], [])
        self.assertEqual(analysis["actions"][3]["issues"], [])
        self.assertEqual(len(analysis["_modified_law_states"][1].transforms), 1)
        self.assertEqual(analysis["_modified_law_states"][1].transforms[0]["kind"], "add_precept")

    def test_reverse_impact_of_repeal_precept(self):
        analysis = lint_proyecto.analyze_proposal(
            _proposal(_action("repeal", ACTIVE, "Artículo 2")), INDEX
        )
        impact = analysis["actions"][0]["reverse_impact"]
        self.assertEqual(
            (impact["total_affected_refs"], impact["external_refs_count"], impact["self_refs_count"]),
            (2, 1, 1),
        )
        self.assertEqual(impact["external_laws_count"], 1)
        urls = {ref["boe_url"] for ref in impact["refs"]}
        self.assertIn("https://www.boe.es/buscar/act.php?id=BOE-A-2021-00003#a1", urls)
        self.assertIn("https://www.boe.es/buscar/act.php?id=BOE-A-2020-00001#a3", urls)
        self.assertNotIn("https://www.boe.es/buscar/act.php?id=BOE-A-2020-00001#a2", urls)

    def test_reverse_impact_of_repeal_law_includes_layer_a(self):
        analysis = lint_proyecto.analyze_proposal(_proposal(_action("repeal", ACTIVE)), INDEX)
        impact = analysis["actions"][0]["reverse_impact"]
        self.assertEqual(
            (impact["total_affected_refs"], impact["external_refs_count"], impact["self_refs_count"]),
            (2, 2, 0),
        )
        self.assertEqual(impact["layer_a_total_affected"], 1)
        self.assertEqual(impact["layer_a_refs"][0]["relation"], "desarrolla")

    def test_reverse_impact_deduplicates_and_excludes_repealed_sources(self):
        # Derogar Art 2 y luego la ley completa no debe duplicar la cita externa a Art 2
        # y debe excluir todas las citas salientes originadas en la propia norma derogada.
        combo = lint_proyecto.analyze_proposal(
            _proposal(
                _action("repeal", ACTIVE, "Artículo 2"),
                _action("repeal", ACTIVE),
            ),
            INDEX,
        )
        self.assertEqual(combo["summary"]["reverse_impact_refs_total"], 2)
        self.assertEqual(combo["reverse_impact"]["total_affected_refs"], 2)
        self.assertEqual(combo["reverse_impact"]["self_refs_count"], 0)
        act0_refs = combo["actions"][0]["reverse_impact"]["refs"]
        act1_refs = combo["actions"][1]["reverse_impact"]["refs"]
        self.assertEqual(len(act0_refs), 1)
        self.assertEqual(act0_refs[0]["affected_by_actions"], [0, 1])
        self.assertEqual(len(act1_refs), 1)
        self.assertEqual(act1_refs[0]["affected_by_actions"], [1])

        # Si tambien se deroga el bloque origen en la ley externa (Art 1 de Ley 3/2021),
        # su cita saliente hacia Art 2 de Ley 1/2020 no se cuenta como impacto roto.
        cross_repeal = lint_proyecto.analyze_proposal(
            _proposal(
                _action("repeal", ACTIVE, "Artículo 2"),
                _action("repeal", "BOE-A-2021-00003", "Artículo 1"),
            ),
            INDEX,
        )
        self.assertEqual(cross_repeal["summary"]["reverse_impact_refs_total"], 1)
        self.assertEqual(
            cross_repeal["reverse_impact"]["refs"][0]["boe_url"],
            "https://www.boe.es/buscar/act.php?id=BOE-A-2020-00001#a3",
        )

    def test_reverse_impact_of_renumber_keeps_post_reform_spec(self):
        analysis = lint_proyecto.analyze_proposal(
            _proposal(_action("renumber", ACTIVE, "Artículo 2", "Artículo 6")), INDEX
        )
        self.assertEqual(analysis["actions"][0]["reverse_impact"]["total_affected_refs"], 3)
        spec = analysis["_post_reform_specs"][0]
        self.assertEqual((spec["kind"], spec["new_desig"]), ("renumber_precept", _article(6)))


class ProposedTextTest(unittest.TestCase):
    def test_text_citations_classify_corpus_state(self):
        analysis = lint_proyecto.analyze_proposal(
            _proposal(
                _action(
                    "add", ACTIVE, "Artículo 6",
                    text=(
                        "Será de aplicación el artículo 3 de la Ley 1/2020, sin perjuicio del "
                        "artículo 4 de la Ley 1/2020, del artículo 7 de la Ley 2/2019 y del "
                        "artículo 9 de la Ley 1/2020."
                    ),
                )
            ),
            INDEX,
        )
        categories = sorted(cit["category"] for cit in analysis["actions"][0]["text_citations"])
        self.assertEqual(categories, ["dangling", "inactive_block", "inactive_law_block", "valid"])

    def test_text_citations_resolve_added_precept_and_error_on_proposal_removal(self):
        analysis = lint_proyecto.analyze_proposal(
            _proposal(
                _action(
                    "add", ACTIVE, "Artículo 6",
                    text="Conforme al artículo 6 de la Ley 1/2020 y al artículo 2 de la Ley 1/2020.",
                ),
                _action("repeal", ACTIVE, "Artículo 2"),
            ),
            INDEX,
        )
        citations = {cit["desig"]: cit for cit in analysis["actions"][0]["text_citations"]}
        self.assertEqual(citations[_article(6)]["category"], "valid")
        self.assertTrue(citations[_article(6)]["resolved_via_proposal"])
        self.assertEqual(citations[_article(6)]["severity"], "ok")

        self.assertEqual(citations[_article(2)]["category"], "inactive_block")
        self.assertTrue(citations[_article(2)]["affected_by_proposal_removal"])
        self.assertEqual(citations[_article(2)]["invalidated_by_action_index"], 1)
        self.assertEqual(citations[_article(2)]["severity"], "error")
        self.assertEqual(analysis["exit_code"], 1)

        obligations = lint_proyecto.collect_lean_obligations(analysis, INDEX)
        self.assertIn((1, _article(2)), obligations["post_obligations"]["post_inactive_block"])
        self.assertIn((1, _article(6)), obligations["post_obligations"]["post_valid"])

    def test_text_citation_to_repealed_law_emits_post_inactive_law_not_base_valid(self):
        analysis = lint_proyecto.analyze_proposal(
            _proposal(
                _action("repeal", ACTIVE),
                _action(
                    "modify", "BOE-A-2021-00003", "Artículo 1",
                    text="Conforme al artículo 3 de la Ley 1/2020.",
                ),
            ),
            INDEX,
        )
        cit = analysis["actions"][1]["text_citations"][0]
        self.assertEqual(cit["category"], "inactive_law_block")
        self.assertEqual(cit["severity"], "error")
        self.assertTrue(cit["affected_by_proposal_removal"])
        self.assertEqual(cit["invalidated_by_action_index"], 0)
        self.assertEqual(analysis["exit_code"], 1)

        obligations = lint_proyecto.collect_lean_obligations(analysis, INDEX)
        self.assertNotIn((1, _article(3)), obligations["base"]["valid"])
        self.assertIn((1,), obligations["post_obligations"]["post_inactive_law"])
        self.assertIn((1, _article(3)), obligations["post_obligations"]["post_inactive_law_block"])


class LeanGenerationTest(unittest.TestCase):
    def test_build_lean_module_emits_base_and_post_batches(self):
        analysis = lint_proyecto.analyze_proposal(
            _proposal(
                _action("repeal", ACTIVE, "Artículo 2"),
                _action("renumber", ACTIVE, "Artículo 5", "Artículo 6"),
            ),
            INDEX,
        )
        obligations = lint_proyecto.collect_lean_obligations(analysis, INDEX)
        source, theorems, shards, kinds = lint_proyecto.build_lean_module(obligations, INDEX)
        self.assertEqual(shards, ["Gen.Index.Shard_0000"])
        self.assertEqual(
            [kinds["post_inactive_block"], kinds["post_dangling"], kinds["post_valid"]], [1, 1, 1]
        )
        for marker in (
            "batch_valid_0",
            "applyRepealPrecept",
            "applyRenumberPrecept",
            "batch_post_inactive_block_0",
            "batch_post_dangling_0",
            "batch_post_valid_0",
            "#print axioms LintProyecto.thm_post_valid_0",
        ):
            self.assertIn(marker, source)
        self.assertEqual(theorems[-1]["name"], "LintProyecto.thm_post_valid_0")
        self.assertEqual(lint_proyecto.check_source_shortcuts(source), [])

    @unittest.skipUnless(
        os.path.isfile(os.path.join(ROOT, "src-data", "parsed_corpus.json"))
        and os.path.isfile(os.path.join(ROOT, "src-data", "gen_summary.json"))
        and os.path.isfile(
            os.path.join(ROOT, ".lake", "build", "lib", "lean", "Gen", "Index", "Shard_0568.olean")
        ),
        "Requiere el corpus compilado y los shards Lean de Gen/Index",
    )
    def test_real_lean_verifies_chained_sequential_proposal(self):
        with open(os.path.join(ROOT, "src-data", "parsed_corpus.json"), encoding="utf-8") as handle:
            corpus = json.load(handle)
        with open(os.path.join(ROOT, "src-data", "gen_summary.json"), encoding="utf-8") as handle:
            summary = json.load(handle)
        real_index = lint_proyecto.CorpusIndex(corpus, summary)

        ley39 = "BOE-A-2015-10565"
        proposal = _proposal(
            _action("renumber", ley39, "Artículo 17", "Artículo 18 bis"),
            _action("renumber", ley39, "Artículo 16", "Artículo 17"),
            _action("repeal", ley39, "Artículo 14"),
            _action(
                "add",
                ley39,
                "Artículo 14 bis",
                text=(
                    "Se aplicarán el artículo 17 de la Ley 39/2015, el artículo 18 bis de la "
                    "Ley 39/2015 y el artículo 14 bis de la Ley 39/2015, en relación con el "
                    "artículo 14 de la Ley 39/2015 y el artículo 16 de la Ley 39/2015."
                ),
            ),
        )
        report = lint_proyecto.lint_proposal(proposal, real_index, root=ROOT, skip_lean=False)

        self.assertEqual(report["exit_code"], 1)
        self.assertEqual(report["summary"]["action_errors_total"], 0)
        cits = {cit["desig"]: cit for cit in report["actions"][3]["text_citations"]}
        self.assertEqual(cits[codec.encode_desig("article", 17)]["category"], "valid")
        self.assertEqual(cits[codec.encode_desig("article", 18, 1)]["category"], "valid")
        self.assertEqual(cits[codec.encode_desig("article", 14, 1)]["category"], "valid")
        self.assertEqual(cits[codec.encode_desig("article", 14)]["category"], "inactive_block")
        self.assertEqual(cits[codec.encode_desig("article", 14)]["severity"], "error")
        self.assertEqual(cits[codec.encode_desig("article", 16)]["category"], "dangling")
        self.assertEqual(cits[codec.encode_desig("article", 16)]["severity"], "error")

        lean = report["lean_verification"]
        self.assertTrue(lean["ok"], msg=lean.get("errors"))
        self.assertTrue(lean["shortcuts_ok"])
        self.assertTrue(lean["axioms_ok"])
        self.assertGreaterEqual(lean["obligations_by_kind"]["post_valid"], 3)
        self.assertGreaterEqual(lean["obligations_by_kind"]["post_inactive_block"], 1)
        self.assertGreaterEqual(lean["obligations_by_kind"]["post_dangling"], 1)

    def test_check_source_shortcuts_rejects_forbidden_tactics(self):
        errors = lint_proyecto.check_source_shortcuts(
            "theorem a : True := by\n  sorry\ntheorem b : True := by\n  native_decide\naxiom c : False\n"
        )
        self.assertEqual(len(errors), 3)
        self.assertIn("sorry", errors[0])
        self.assertIn("native_decide", errors[1])
        self.assertIn("axiom", errors[2])

    def test_parse_axioms_output_checks_allowed_axioms(self):
        names = ["LintProyecto.thm_valid_0", "LintProyecto.thm_post_valid_0"]
        accepted = (
            "'LintProyecto.thm_valid_0' depends on axioms: [propext, Classical.choice, Quot.sound]\n"
            "'LintProyecto.thm_post_valid_0' does not depend on any axioms\n"
        )
        errors, axioms = lint_proyecto.parse_axioms_output(accepted, names)
        self.assertEqual(errors, [])
        self.assertEqual(axioms, ["Classical.choice", "Quot.sound", "propext"])

        rejected = "'LintProyecto.thm_valid_0' depends on axioms: [sorryAx, Lean.trustCompiler]\n"
        errors, _ = lint_proyecto.parse_axioms_output(rejected, names)
        self.assertTrue(any("sorryAx" in error for error in errors))
        self.assertTrue(any("Lean.trustCompiler" in error for error in errors))
        self.assertTrue(any("thm_post_valid_0" in error for error in errors))
        self.assertEqual(len(lint_proyecto.parse_axioms_output("", names)[0]), 2)


class CommandLineTest(unittest.TestCase):
    def _run(self, tmp, proposal, *extra):
        paths = {}
        for name, payload in (("parsed_corpus.json", CORPUS), ("gen_summary.json", SUMMARY), ("proposal.json", proposal)):
            paths[name] = os.path.join(tmp, name)
            with open(paths[name], "w", encoding="utf-8", newline="\n") as handle:
                json.dump(payload, handle, ensure_ascii=False)
        buffer = io.StringIO()
        with redirect_stdout(buffer), redirect_stderr(io.StringIO()):
            code = lint_proyecto.main([
                "--proposal", paths["proposal.json"],
                "--parsed", paths["parsed_corpus.json"],
                "--summary", paths["gen_summary.json"],
                "--skip-lean",
                *extra,
            ])
        return code, buffer.getvalue()

    def test_main_exit_codes_and_json_report(self):
        clean = _proposal(
            _action("add", ACTIVE, "Artículo 6", text="Conforme al artículo 3 de la Ley 1/2020.")
        )
        defective = _proposal(_action("modify", ACTIVE, "Artículo 999"))
        invalid = _proposal(_action("invalidar", ACTIVE, "Artículo 1"))

        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(self._run(tmp, clean)[0], 0)
            self.assertEqual(self._run(tmp, defective)[0], 1)
            self.assertEqual(self._run(tmp, invalid)[0], 2)

            code, output = self._run(tmp, clean, "--json")
            report = json.loads(output)
            self.assertEqual((code, report["exit_code"], report["status"]), (0, 0, "ok"))
            self.assertEqual(report["lean_verification"]["status"], "skipped")


if __name__ == "__main__":
    unittest.main()
