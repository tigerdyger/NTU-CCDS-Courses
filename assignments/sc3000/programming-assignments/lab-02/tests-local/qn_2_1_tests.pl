:- begin_tests(dependencies).
:- consult('../work/qn_2_1.pl').

test(direct_dependency) :- once(requires(visionapp, pytorch)).
test(two_step_dependency) :- once(requires(visionapp, cuda)).
test(three_step_dependency) :- once(requires(visionapp, driver)).
test(other_branch) :- once(requires(visionapp, numpy)).

test(all_solutions_in_order,
     true(Packages == [pytorch, opencv, cuda, driver, numpy])) :-
    findall(P, requires(visionapp, P), Packages).

test(unique_dependencies,
     true(Packages == [cuda, driver, numpy, opencv, pytorch])) :-
    setof(P, requires(visionapp, P), Packages).

test(no_reverse_dependency, fail) :- requires(pytorch, visionapp).
test(no_self_dependency_in_this_graph, fail) :- requires(visionapp, visionapp).
test(leaf_has_no_dependencies, fail) :- requires(driver, _).

:- end_tests(dependencies).
