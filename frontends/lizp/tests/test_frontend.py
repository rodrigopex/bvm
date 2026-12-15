import unittest
from pathlib import Path
import subprocess
import sys
import tempfile
from frontends.lizp.reader import Diagnostic, Fresh, Limits, ListNode, Literal, Symbol, read
from frontends.lizp.macros import Expander


class FrontendTests(unittest.TestCase):
    def parse(self,s): return read(s,"test.lizp")
    def test_spans_and_reference_distinction(self):
        forms=self.parse("(&zbus.chan &rest &body)")
        self.assertEqual(forms[0].items[0].span.line,1)
        out=Expander().expand(forms)
        self.assertEqual(out[0].items[1].name,"&rest")
        self.assertEqual(out[0].items[0].name,"&zbus.chan")
    def test_builtin_and_dotimes_limit(self):
        out=Expander().expand(self.parse("(when t (probe &ns.x)) (dotimes (i 2) (use i))"))
        self.assertEqual(len(out),2)
        with self.assertRaisesRegex(Diagnostic,"dotimes-bound"):
            Expander().expand(self.parse("(dotimes (i 17) i)"))
        self.assertEqual(len(Expander(limits=Limits(ast_nodes=3)).expand(self.parse("(dotimes (i 0))"))[0].items),2)
        with self.assertRaisesRegex(Diagnostic,"AST node"):
            Expander(limits=Limits(ast_nodes=2)).expand(self.parse("(dotimes (i 0))"))
        self.assertEqual(
            Expander(limits=Limits(ast_nodes=9)).expand(self.parse("(dotimes (i 1))"))[0].nodes,
            9,
        )
        with self.assertRaisesRegex(Diagnostic,"AST node"):
            Expander(limits=Limits(ast_nodes=8)).expand(self.parse("(dotimes (i 1))"))
        for variable in (":keyword","&ns.reference"):
            with self.subTest(variable=variable), self.assertRaisesRegex(Diagnostic,"binding-name"):
                Expander().expand(self.parse(f"(dotimes ({variable} 1))"))
        self.assertEqual(Expander().expand(self.parse("(bt &zbus.channel)"))[0].items[0].name,"bt")
    def test_template_splice_and_quote(self):
        forms=self.parse("(defmacro wrap (&body xs) `(progn ,@xs)) (wrap (a) (b))")
        out=Expander("templates").expand(forms)
        self.assertEqual([x.name for x in out[0].items[:1]],["progn"])
        self.assertEqual(len(out[0].items),3)
    def test_empty_template_splice_at_exact_ast_capacity(self):
        empty=self.parse("(defmacro wrap (&rest xs) `(progn ,@xs)) (wrap)")
        (expanded,)=Expander("templates",Limits(ast_nodes=2)).expand(empty)
        self.assertEqual(expanded.nodes,2)
        nonempty=self.parse("(defmacro wrap (&rest xs) `(progn ,@xs)) (wrap x)")
        with self.assertRaisesRegex(Diagnostic,"AST node limit"):
            Expander("templates",Limits(ast_nodes=2)).expand(nonempty)
    def test_programmable_interpreter_is_limited(self):
        out=Expander("programmable").expand(self.parse("(defmacro build (x) `(use ,x)) (build &ns.symbol)"))
        self.assertEqual(out[0].items[1].name,"&ns.symbol")
        repeat=self.parse("""
        (defmacro copies (n &rest body)
          (labels ((copy (left)
                     (if (= left 0) nil
                       (cons `(progn ,@body) (copy (- left 1))))))
            `(progn ,@(copy n))))
        (copies 2 (call &ns.object))
        """)
        repeated=Expander("programmable").expand(repeat)
        self.assertEqual(len(repeated[0].items),3)
        self.assertEqual(repeated[0].items[1].items[1].items[1].name,"&ns.object")
        with self.assertRaisesRegex(Diagnostic,"work limit"):
            Expander("programmable",Limits(evaluator_work=1)).expand(self.parse("(defmacro m (x) (+ x 1)) (m 2)"))
    def test_fresh_identity_and_stable_wire_order(self):
        from frontends.lizp.expand import wire
        span=self.parse("x")[0].span
        a,b=Fresh(span),Fresh(span)
        encoded=wire(ListNode((a,b,a),span))
        self.assertEqual(encoded,[{"fresh":0},{"fresh":1},{"fresh":0}])
    def test_ast_and_quasiquote_limits(self):
        with self.assertRaisesRegex(Diagnostic,"AST node limit"):
            Expander(limits=Limits(ast_nodes=8)).expand(self.parse("(dotimes (i 2) (long a b c))"))
        with self.assertRaisesRegex(Diagnostic,"depth"):
            Expander("templates",Limits(depth=1)).expand(self.parse("(defmacro m (x) `(a (b ,x))) (m c)"))
        with self.assertRaisesRegex(Diagnostic,"depth"):
            Expander(limits=Limits(depth=2)).expand(self.parse("'(a (b c))"))
        with self.assertRaisesRegex(Diagnostic,"depth"):
            Expander("programmable",Limits(depth=2)).expand(
                self.parse("(defmacro m (x) `(a (b ,x))) (m c)")
            )
        with self.assertRaisesRegex(Diagnostic,"depth"):
            read("("*140+"x"+")"*140,limits=Limits(depth=10000))
        recursive=self.parse("""
        (defmacro m (n)
          (labels ((loop (i) (if (= i 0) nil (loop (- i 1)))))
            (loop n)))
        (m 200)
        """)
        with self.assertRaisesRegex(Diagnostic,"recursion limit"):
            Expander("programmable",Limits(evaluator_recursion=10000)).expand(recursive)
    def test_each_macro_rewrite_checks_placement_before_next_rewrite(self):
        source="""
        (defmacro discard (x) `ok)
        (defmacro m (x) `(discard (a (b ,x))))
        (w (w (w (w (m x)))))
        """
        with self.assertRaisesRegex(Diagnostic,"depth"):
            Expander("templates",Limits(depth=6)).expand(self.parse(source))
        source="(defmacro m (x) `(a (b (c ,x)))) (let ((v (m x))) v)"
        with self.assertRaisesRegex(Diagnostic,"depth"):
            Expander("templates",Limits(depth=5)).expand(self.parse(source))
    def test_nested_siblings_share_remaining_ast_allowance(self):
        source="(progn (dotimes (i 1)) (dotimes (j 1) (when t)))"
        with self.assertRaisesRegex(Diagnostic,"AST node"):
            Expander(limits=Limits(ast_nodes=15,rewrites=2)).expand(self.parse(source))
        source="(defmacro m () `(dotimes (i 2))) (progn (m) (m))"
        with self.assertRaisesRegex(Diagnostic,"AST node") as error:
            Expander("templates",Limits(ast_nodes=31)).expand(self.parse(source))
        self.assertEqual(
            [(span.line,span.column) for span in error.exception.trace],
            [(1,45),(1,1),(1,17)],
        )
    def test_defvar_and_let_fixed_slots_are_precharged_before_initializers(self):
        nested="(defvar x (dotimes (i 1) (dotimes (j 0))) :type u32)"
        with self.assertRaisesRegex(Diagnostic,"AST node"):
            Expander(limits=Limits(ast_nodes=17)).expand(self.parse(nested))
        nested_when="(defvar x (dotimes (i 1) (when t)) :type u32)"
        expander=Expander(limits=Limits(ast_nodes=15,rewrites=1))
        with self.assertRaisesRegex(Diagnostic,"AST node") as error:
            expander.expand(self.parse(nested_when))
        self.assertEqual(expander.rewrites,1)
        self.assertEqual(len(error.exception.trace),1)
        let_form="(let ((a (dotimes (i 1))) (b 2)) b)"
        self.assertEqual(
            Expander(limits=Limits(ast_nodes=18)).expand(self.parse(let_form))[0].nodes,
            18,
        )
        with self.assertRaisesRegex(Diagnostic,"AST node"):
            Expander(limits=Limits(ast_nodes=17)).expand(self.parse(let_form))
    def test_bodyless_declarations_keep_binder_slots_and_validate_names(self):
        forms=self.parse("""
        (defmacro m () `expanded)
        (defentry-default (m))
        (on &ns.e (m))
        """)
        result=Expander("templates").expand(forms)
        self.assertEqual(result[0].items[1].items[0].name,"m")
        self.assertEqual(result[1].items[2].items[0].name,"m")
        for text in (
            "(defentry-default (:foo))",
            "(on &ns.e (&ns.x))",
            "(defvar &ns.x 1)",
            "(defun :fn (x) x)",
        ):
            with self.subTest(text=text),self.assertRaises(Diagnostic):
                Expander().expand(self.parse(text))
    def test_nested_macro_depth_trace_has_each_frame_once(self):
        source=(
            "(defmacro inner (x) `(a (b (c ,x))))\n"
            "(defmacro outer (x) `(inner ,x))\n"
            "(outer (1 (2 (3 (4 (5 x))))))"
        )
        with self.assertRaisesRegex(Diagnostic,"depth") as error:
            Expander("templates",Limits(depth=6)).expand(self.parse(source))
        self.assertEqual(
            [(span.line,span.column) for span in error.exception.trace],
            [(3,1),(2,1),(2,22),(1,1)],
        )
    def test_template_quote_uses_remaining_output_ledger_incrementally(self):
        nested="(defmacro m () `(a (b c))) (dotimes (i 5)) (m)"
        expander=Expander("templates",Limits(ast_nodes=36,evaluator_work=4))
        with self.assertRaisesRegex(Diagnostic,"AST node") as error:
            expander.expand(self.parse(nested))
        self.assertEqual(expander.work,3)
        self.assertEqual(error.exception.span.column,21)
        result=Expander("templates",Limits(ast_nodes=38,evaluator_work=20)).expand(
            self.parse(nested)
        )
        self.assertEqual(sum(form.nodes for form in result),38)
        flat="(defmacro m () `(a b c)) (dotimes (i 5)) (m)"
        self.assertEqual(
            sum(form.nodes for form in Expander("templates",Limits(ast_nodes=37)).expand(
                self.parse(flat)
            )),
            37,
        )
        with self.assertRaisesRegex(Diagnostic,"AST node"):
            Expander("templates",Limits(ast_nodes=36,evaluator_work=4)).expand(
                self.parse(flat)
            )
    def test_cumulative_value_limit_includes_discarded_and_shared_values(self):
        discarded=self.parse("(defmacro m () (let ((x '(a b))) 1)) (m)")
        with self.assertRaisesRegex(Diagnostic,"value size"):
            Expander("programmable",Limits(value_nodes=2)).expand(discarded)
        shared=self.parse("(defmacro m () (let ((x '(a b))) (list x x))) (m)")
        with self.assertRaisesRegex(Diagnostic,"value size"):
            Expander("programmable",Limits(value_nodes=6)).expand(shared)
    def test_flat_list_charge_is_linear_and_zero_charge_constructors_fail(self):
        values=" ".join("1" for _ in range(140))
        forms=self.parse(f"(defmacro m () (list {values})) (m)")
        result=Expander("programmable",Limits(value_nodes=141)).expand(forms)
        self.assertEqual(len(result[0].items),140)
        with self.assertRaisesRegex(Diagnostic,"value size"):
            Expander("programmable",Limits(value_nodes=140)).expand(forms)
        for body in (
            "(gensym)", "(null nil)", "(+ 1 2)", "(list)", "'()",
            "(cons 1 nil)", "(cdr '(a))",
        ):
            with self.subTest(body=body):
                source=f"(defmacro m () {body}) (m)"
                with self.assertRaisesRegex(Diagnostic,"value size"):
                    Expander("programmable",Limits(value_nodes=0)).expand(self.parse(source))
        with self.assertRaisesRegex(Diagnostic,"value size"):
            Expander("programmable",Limits(value_nodes=0)).expand(
                self.parse("(defmacro m () `()) (m)")
            )
    def test_template_rest_and_symbolic_parameters(self):
        forms=self.parse("(defmacro collect (&rest xs) `(list ,@xs)) (collect &rest &body &zbus.chan.x)")
        out=Expander("templates").expand(forms)
        self.assertEqual([v.name for v in out[0].items[1:]],["&rest","&body","&zbus.chan.x"])
    def test_template_definition_diagnostics_and_nil(self):
        for text, category in (
            ("(defmacro m (x) `(,missing))", "template-unbound"),
            ("(defmacro m (x) `,@x)", "template-splice"),
            ("(defmacro m (x) `(a `(,x)))", "nested-quasiquote"),
            ("(defmacro when (x) `,x)", "reserved name"),
            ("(defmacro m (x) (+ x 1))", "computed-template"),
        ):
            with self.subTest(category=category):
                with self.assertRaisesRegex(Diagnostic, category):
                    Expander("templates").expand(self.parse(text))
        with self.assertRaisesRegex(Diagnostic,"template-splice"):
            Expander("templates").expand(self.parse("(defmacro m (value) `(x ,@value)) (m nil)"))
        quoted=Expander("templates").expand(
            self.parse("(defmacro m () `(quote (a `(,unbound)))) (m)")
        )
        self.assertEqual(quoted[0].items[0].name,"quote")
    def test_scope_slots_and_nil_list_primitive(self):
        forms=self.parse("""
        (defmacro nil-empty () (null nil))
        (defvar state (nil-empty) :type u32)
        (defentry run (state) (on &zbus.event (ev) (use ev)))
        """)
        out=Expander("programmable").expand(forms)
        self.assertEqual(out[0].items[2].value,True)
        self.assertIs(out[0].items[2].value,True)
        self.assertEqual(out[1].items[3].items[0].name,"on")
    def test_defun_parameters_are_slots_and_core_macro_names_are_reserved(self):
        result=Expander("templates").expand(self.parse(
            "(defmacro user-macro () `(expanded)) (defun f (user-macro) (user-macro))"
        ))
        self.assertEqual(result[0].items[2].items[0].name,"user-macro")
        self.assertEqual(result[0].items[3].items[0].name,"expanded")
        for name in ("defun","defentry","defentry-default","on"):
            with self.subTest(name=name),self.assertRaisesRegex(Diagnostic,"reserved"):
                Expander("templates").expand(self.parse(f"(defmacro {name} () `())"))
    def test_fresh_binder_is_valid_for_generated_dotimes(self):
        source="(defmacro m () (let ((g (gensym))) `(dotimes (,g 1) (use ,g)))) (m)"
        result=Expander("programmable").expand(self.parse(source))
        self.assertIsInstance(result[0].items[1].items[1].items[0].items[0],Fresh)
    def test_labels_capture_definition_environment_and_mutual_recursion(self):
        forms=self.parse("""
        (defmacro captured (x)
          (let ((offset 4))
            (labels ((left (n) (if (= n 0) `(use ,offset) (right (- n 1))))
                     (right (n) (left n)))
              (left x))))
        (captured 3)
        """)
        out=Expander("programmable").expand(forms)
        self.assertEqual(out[0].items[1].value,4)
    def test_cli_fresh_output_is_repeatable_across_processes(self):
        source="(defmacro bind (x) (let ((g (gensym))) `(let ((,g ,x)) (use ,g x)))) (bind input)"
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"fresh.lizp"
            path.write_text(source,encoding="utf-8")
            command=[sys.executable,"-B","-m","frontends.lizp.expand","--tier","programmable",str(path)]
            first=subprocess.run(command,capture_output=True,text=True,check=True)
            second=subprocess.run(command,capture_output=True,text=True,check=True)
        self.assertEqual(first.stdout,second.stdout)
        self.assertIn('"fresh":0',first.stdout)
    def test_nested_expansion_diagnostic_keeps_call_and_definition_trace(self):
        source="(defmacro bad () `(when)) (defmacro outer () `(bad)) (outer)"
        with self.assertRaisesRegex(Diagnostic,"when-arity") as error:
            Expander("templates").expand(self.parse(source))
        self.assertEqual(len(error.exception.trace),5)
    def test_rest_binding_budget_error_has_call_and_definition_spans(self):
        source="(defmacro m (&rest xs) `(list ,@xs)) (m x)"
        with self.assertRaisesRegex(Diagnostic,"value size") as error:
            Expander("templates",Limits(value_nodes=0)).expand(self.parse(source))
        self.assertEqual(len(error.exception.trace),2)
    def test_reader_and_expansion_limits(self):
        with self.assertRaisesRegex(Diagnostic,"unclosed"):
            read("(x")
        with self.assertRaisesRegex(Diagnostic,"depth"):
            read("((((x))))",limits=Limits(depth=2))
        with self.assertRaisesRegex(Diagnostic,"rewrite limit"):
            Expander(limits=Limits(rewrites=0)).expand(self.parse("(when t x)"))
        exactly=Expander(limits=Limits(rewrites=2)).expand(self.parse("(when t x) (when nil y)"))
        self.assertEqual(len(exactly),2)
        with self.assertRaisesRegex(Diagnostic,"rewrite limit"):
            Expander(limits=Limits(rewrites=1)).expand(self.parse("(when t x) (when nil y)"))
        with self.assertRaisesRegex(Diagnostic,"AST node"):
            read("(a b c)",limits=Limits(ast_nodes=3))
        with self.assertRaisesRegex(Diagnostic,"token length"):
            read("a"*257)
        with self.assertRaisesRegex(Diagnostic,"source size"):
            read("éé",limits=Limits(source_bytes=3))
        with self.assertRaisesRegex(Diagnostic,"integer literal"):
            read("256",limits=Limits(integer_bits=7))

    def test_radix_literals_preserve_reader_and_evaluator_budgets(self):
        nodes = self.parse("255 #Xff #b11111111 #o377 #x-ff #O+377")
        self.assertEqual([n.value for n in nodes], [255, 255, 255, 255, -255, 255])
        self.assertEqual((nodes[1].span.start, nodes[1].span.end), (4, 8))
        for text in ("#x", "#b2", "#o8", "#xffff_ffff", "#x--1"):
            with self.subTest(text=text), self.assertRaisesRegex(Diagnostic, "invalid radix"):
                self.parse(text)
        for text in ("0xff", "1_000", "#q1"):
            with self.subTest(text=text), self.assertRaisesRegex(Diagnostic, "invalid token"):
                self.parse(text)
        for text in ("#x100", "#b100000000", "#o400"):
            with self.subTest(text=text), self.assertRaisesRegex(Diagnostic, "integer literal limit"):
                read(text, limits=Limits(integer_bits=8))
        with self.assertRaisesRegex(Diagnostic, "token length"):
            self.parse("#b" + "0" * 255)
        program = self.parse("(defmacro next () (+ #xff 1)) (next)")
        with self.assertRaisesRegex(Diagnostic, "integer value limit"):
            Expander("programmable", Limits(integer_bits=8)).expand(program)

    def test_signature_metadata_is_not_macro_expanded(self):
        source = """
        (defmacro meta () `expanded)
        (defun f ((x (meta))) :returns (meta) (meta))
        """
        (form,) = Expander("templates").expand(self.parse(source))
        self.assertEqual(form.items[2].items[0].items[1].items[0].name, "meta")
        self.assertEqual(form.items[4].items[0].name, "meta")
        self.assertEqual(form.items[5].name, "expanded")
        with self.assertRaisesRegex(Diagnostic, "duplicate identifier"):
            Expander().expand(self.parse("(defun f (x (x u32)) x)"))

    def test_standalone_expander_preserves_legacy_macro_names(self):
        (qualified, bare) = Expander("templates").expand(self.parse(
            "(defmacro k.observe () `1) (defmacro type () `2) (k.observe) (type)"
        ))
        self.assertEqual([qualified.value, bare.value], [1, 2])

    def test_fresh_occurrences_share_identity_not_provenance(self):
        from frontends.lizp.expand import wire

        source = ("(defmacro pass (v) v)\n"
                  "(defmacro outer () (let ((g (gensym))) `(let ((,g 8)) (pair ,g (pass ,g)))))\n"
                  "(outer)")
        (form,) = Expander("programmable").expand(self.parse(source))
        binder = form.items[1].items[0].items[0]
        direct, forwarded = form.items[2].items[1:]
        self.assertIsNot(binder, direct)
        self.assertIsNot(direct, forwarded)
        self.assertIs(binder.identity, direct.identity)
        self.assertIs(binder.identity, forwarded.identity)
        self.assertEqual(wire(form), [
            "let", [[{"fresh": 0}, 8]], ["pair", {"fresh": 0}, {"fresh": 0}],
        ])
        self.assertEqual([(n.span.line, n.span.column) for n in (binder, direct, forwarded)],
                         [(2, 48), (2, 61), (2, 70)])
        self.assertEqual([(s.line, s.column) for s in binder.span.trace], [(3, 1), (2, 1)])
        self.assertEqual([(s.line, s.column) for s in direct.span.trace], [(3, 1), (2, 1)])
        self.assertEqual([(s.line, s.column) for s in forwarded.span.trace],
                         [(3, 1), (2, 1), (2, 64), (1, 1)])

    def test_duplicate_fresh_parameters_use_binding_identity(self):
        for bindings, column in (("(,g i32) (,g i32)", 67), ("(v i32) (v i32)", 66)):
            with self.subTest(bindings=bindings):
                source = ("(defmacro pass (v) v)\n"
                          f"(defmacro outer () (let ((g (gensym))) `(pass (defun f ({bindings}) 0))))\n"
                          "(behavior demo (outer))")
                with self.assertRaisesRegex(Diagnostic, "duplicate identifier") as caught:
                    Expander("programmable").expand(self.parse(source))
                self.assertEqual((caught.exception.span.line, caught.exception.span.column),
                                 (2, column))
                self.assertEqual([(s.line, s.column) for s in caught.exception.trace],
                                 [(3, 16), (2, 1), (2, 41), (1, 1)])

    def test_trace_merging_uses_a_common_prefix_not_global_deduplication(self):
        from frontends.lizp.reader import merge_traces

        a, b, c = (node.span for node in self.parse("a b c"))
        prefix = (a, a)
        left = (*prefix, b)
        right = (*prefix, c, a)
        self.assertEqual(merge_traces(prefix, right), right)
        self.assertEqual(merge_traces(right, prefix), right)
        self.assertEqual(merge_traces(left, right), (a, a, b, c, a))


if __name__=="__main__": unittest.main()
